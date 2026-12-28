"""Per-episode run-state persistence (``run.json``) and resume policy helpers.

Tracks stage status (``pending|done|failed``), timestamps, artifact paths,
input file hashes, ``language_mode``, and ``config_hash`` in
``output/YYYY-MM-DD/run.json`` so ``src/pipeline.py`` can stop cleanly on
quota exhaustion or errors and resume safely via ``--resume-from``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig

logger = logging.getLogger(__name__)

RUN_STATE_FILENAME = "run.json"
RUN_STATE_VERSION = 1

StageStatus = Literal["pending", "done", "failed"]
FailureKind = Literal["quota_exhausted", "error"]

CORE_STAGE_ORDER: tuple[str, ...] = ("gather", "script", "tts", "visuals", "render")
ALL_STAGE_ORDER: tuple[str, ...] = (
    "gather",
    "script",
    "tts",
    "visuals",
    "render",
    "social",
    "qa",
    "upload",
)

DOWNSTREAM_INVALIDATION: dict[str, tuple[str, ...]] = {
    "gather": ("script", "tts", "visuals", "render", "social", "qa", "upload"),
    "script": ("tts", "visuals", "render", "social", "qa", "upload"),
    "tts": ("render", "social", "qa", "upload"),
    "visuals": ("render", "social", "qa", "upload"),
    "render": ("social", "qa", "upload"),
    "social": (),
    "qa": ("upload",),
    "upload": (),
}

STAGE_PRIMARY_INPUTS: dict[str, tuple[str, ...]] = {
    "gather": (),
    "script": ("stories.json",),
    "tts": ("script.json",),
    "visuals": ("script.json",),
    "render": ("script.json", "audio/timings.json", "visuals/visuals.json"),
    "social": ("script.json", "audio/timings.json", "visuals/visuals.json"),
    "qa": ("script.json", "manifest.json", "final.mp4"),
    "upload": ("final.mp4", "qa_report.json", "metadata.json"),
}


class StageState(BaseModel):
    """Durable execution state for a single pipeline stage."""

    model_config = ConfigDict(extra="forbid")

    status: StageStatus = "pending"
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    artifacts: dict[str, str] = Field(default_factory=dict)
    input_hashes: dict[str, str] = Field(default_factory=dict)
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    failure_kind: Optional[FailureKind] = None


class EpisodeRunState(BaseModel):
    """Persisted ``output/YYYY-MM-DD/run.json`` state document."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = RUN_STATE_VERSION
    run_date: date
    language_mode: str
    config_hash: str
    updated_at: str
    stages: dict[str, StageState] = Field(default_factory=dict)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_stage_inputs(episode_dir: Path, stage: str) -> dict[str, str]:
    """Hash primary on-disk input files for ``stage`` if present."""
    hashes: dict[str, str] = {}
    for rel in STAGE_PRIMARY_INPUTS.get(stage, ()):
        digest = _sha256_file(episode_dir / rel)
        if digest is not None:
            hashes[rel] = digest
    return hashes


def compute_config_hash(cfg: AppConfig) -> str:
    """Compute a deterministic SHA-256 digest of non-secret pipeline config."""
    payload = {
        "channel": cfg.channel.model_dump(mode="json"),
        "sources": cfg.sources.model_dump(mode="json"),
        "pronunciation": cfg.pronunciation.model_dump(mode="json"),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_run_state(episode_dir: Path) -> Optional[EpisodeRunState]:
    """Load ``run.json`` if present and valid; return ``None`` otherwise."""
    path = episode_dir / RUN_STATE_FILENAME
    if not path.is_file():
        return None
    try:
        return EpisodeRunState.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Ignoring invalid run state at %s: %s", path, exc)
        return None


def save_run_state(episode_dir: Path, state: EpisodeRunState) -> Path:
    """Atomically write ``output/YYYY-MM-DD/run.json``."""
    episode_dir.mkdir(parents=True, exist_ok=True)
    state.updated_at = _utc_now_iso()
    target = episode_dir / RUN_STATE_FILENAME
    tmp = episode_dir / f".{RUN_STATE_FILENAME}.tmp"
    tmp.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return target


def ensure_run_state(
    episode_dir: Path, run_date: date, cfg: AppConfig
) -> EpisodeRunState:
    """Load existing ``run.json`` or initialize a fresh state with all stages."""
    existing = load_run_state(episode_dir)
    if existing is not None and existing.run_date == run_date:
        for stage in ALL_STAGE_ORDER:
            existing.stages.setdefault(stage, StageState())
        return existing
    return EpisodeRunState(
        run_date=run_date,
        language_mode=cfg.channel.audio.language_mode,
        config_hash=compute_config_hash(cfg),
        updated_at=_utc_now_iso(),
        stages={stage: StageState() for stage in ALL_STAGE_ORDER},
    )


def invalidate_downstream(state: EpisodeRunState, stage: str) -> None:
    """Reset stages downstream of ``stage`` to ``pending``."""
    for downstream in DOWNSTREAM_INVALIDATION.get(stage, ()):
        state.stages[downstream] = StageState()


def sync_config_and_language(state: EpisodeRunState, cfg: AppConfig) -> bool:
    """Update state hash/language; return ``True`` if previous runs invalidated."""
    new_hash = compute_config_hash(cfg)
    new_lang = cfg.channel.audio.language_mode
    changed = state.config_hash != new_hash or state.language_mode != new_lang
    state.config_hash = new_hash
    state.language_mode = new_lang
    return changed


def mark_stage_done(
    state: EpisodeRunState,
    stage: str,
    *,
    started_at: str,
    finished_at: str,
    artifacts: dict[str, str],
    input_hashes: dict[str, str],
) -> None:
    """Mark ``stage`` completed and invalidate stale downstream stages."""
    state.stages[stage] = StageState(
        status="done",
        started_at=started_at,
        finished_at=finished_at,
        artifacts=dict(artifacts),
        input_hashes=dict(input_hashes),
    )
    invalidate_downstream(state, stage)


def mark_stage_failed(
    state: EpisodeRunState,
    stage: str,
    *,
    started_at: str,
    finished_at: str,
    exc: BaseException,
) -> FailureKind:
    """Record failure details for ``stage`` and return classified ``failure_kind``."""
    kind = classify_failure_kind(exc)
    state.stages[stage] = StageState(
        status="failed",
        started_at=started_at,
        finished_at=finished_at,
        error_type=type(exc).__name__,
        error_message=str(exc),
        failure_kind=kind,
    )
    return kind


def is_stage_reusable(
    state: Optional[EpisodeRunState],
    stage: str,
    *,
    episode_dir: Path,
    config_hash: str,
    language_mode: str,
) -> bool:
    """Return ``True`` when a completed stage matches config, lang, and inputs."""
    if state is None:
        return False
    if state.config_hash != config_hash or state.language_mode != language_mode:
        return False
    entry = state.stages.get(stage)
    if entry is None or entry.status != "done" or not entry.artifacts:
        return False
    if any(not Path(path).exists() for path in entry.artifacts.values()):
        return False
    current_inputs = snapshot_stage_inputs(episode_dir, stage)
    if entry.input_hashes != current_inputs:
        return False
    return True


def collect_reused_artifacts(
    state: Optional[EpisodeRunState], stages: list[str]
) -> dict[str, str]:
    """Gather recorded artifact paths for skipped stages."""
    merged: dict[str, str] = {}
    if state is None:
        return merged
    for stage in stages:
        entry = state.stages.get(stage)
        if entry is not None and entry.status == "done":
            merged.update(entry.artifacts)
    return merged


def classify_failure_kind(exc: BaseException) -> FailureKind:
    """Classify quota/rate-limit (429/RESOURCE_EXHAUSTED) errors separately."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return "quota_exhausted"
    msg = str(exc).upper()
    if any(
        token in msg
        for token in ("429", "RESOURCE_EXHAUSTED", "QUOTA", "RATE LIMIT", "RATE_LIMIT")
    ):
        return "quota_exhausted"
    return "error"


def format_failure_next_step(
    stage: str,
    failure_kind: FailureKind,
    run_date: date,
    episode_dir: Path,
) -> str:
    """Build an operator-facing recovery hint after a clean stage stop."""
    date_str = run_date.isoformat()
    state_path = episode_dir / RUN_STATE_FILENAME
    resume_cmd = f"python -m src.pipeline --resume-from {stage} --date {date_str}"
    if stage == "tts" and failure_kind == "quota_exhausted":
        return (
            f"[pipeline] Stopped cleanly at stage 'tts' due to TTS quota exhaustion "
            f"(429/RESOURCE_EXHAUSTED). No English audio fallback was used.\n"
            f"  State saved: {state_path}\n"
            f"  Next step: wait for Gemini TTS quota reset (or owner decision), "
            f"then resume with cached beat WAVs via:\n    {resume_cmd}"
        )
    if failure_kind == "quota_exhausted":
        return (
            f"[pipeline] Stopped cleanly at stage '{stage}' due to API quota "
            f"exhaustion (429/RESOURCE_EXHAUSTED).\n"
            f"  State saved: {state_path}\n"
            f"  Next step: retry after quota reset via:\n    {resume_cmd}"
        )
    return (
        f"[pipeline] Stopped cleanly at stage '{stage}'.\n"
        f"  State saved: {state_path}\n"
        f"  Next step: fix the error above and resume via:\n    {resume_cmd}"
    )


_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROTECTED_OUTPUT_DIRS: frozenset[str] = frozenset({"samples", "design_kit"})


def cleanup_output_dirs(
    output_root: Path,
    *,
    keep_days: int = 14,
    today: Optional[date] = None,
    apply: bool = False,
) -> list[Path]:
    """Find (and optionally delete) dated ``output/YYYY-MM-DD/`` dirs older than cutoff.

    Dry-run by default (``apply=False``). Never touches ``output/samples/``,
    ``output/design_kit/``, or any non-date folder.
    """
    if keep_days < 0:
        raise ValueError(f"keep_days must be >= 0 (got {keep_days})")
    if not output_root.is_dir():
        return []
    ref_date = today or date.today()
    cutoff = ref_date - timedelta(days=keep_days)
    targets: list[Path] = []
    for entry in sorted(output_root.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name in PROTECTED_OUTPUT_DIRS or not _DATE_DIR_RE.match(entry.name):
            continue
        try:
            folder_date = date.fromisoformat(entry.name)
        except ValueError:
            continue
        if folder_date < cutoff:
            targets.append(entry)
    if apply:
        for path in targets:
            shutil.rmtree(path)
    return targets
