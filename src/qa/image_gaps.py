"""Zero-AI image-gap QA gate covering all photo-eligible beats (F42, F43)."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional

from src.config_loader import AppConfig
from src.qa.models import QaCheckResult
from src.schemas import (
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    VisualAsset,
    VisualsManifest,
)

# Measured Puck Hinglish speaking rate matches scriptwriter._beat_pacing_guide.
_ESTIMATED_WORDS_PER_SEC = 3.25
_MIN_ESTIMATED_BEAT_SEC = 1.0


def _is_photo_eligible(beat: ScriptBeat) -> bool:
    """Return True for story/context beats that are expected to carry a photo."""
    return beat.section in {"story", "context"} and beat.visual_type != "stat_card"


def _is_exempt_card(beat: ScriptBeat) -> bool:
    """Exempt intentional ``stat_card`` and ``intro``/``outro`` from gap/share caps."""
    return beat.visual_type == "stat_card" or beat.section in {"intro", "outro"}


def estimate_beat_durations(
    script: EpisodeScript,
    *,
    words_per_sec: float = _ESTIMATED_WORDS_PER_SEC,
) -> dict[str, float]:
    """Estimate spoken beat durations deterministically when TTS timings are absent."""
    wps = max(0.5, words_per_sec)
    estimates: dict[str, float] = {}
    for beat in script.beats:
        words = len(beat.narration.split())
        estimates[beat.beat_id] = max(_MIN_ESTIMATED_BEAT_SEC, round(words / wps, 2))
    return estimates


def evaluate_image_gaps(
    script: EpisodeScript,
    assets_by_beat: Mapping[str, VisualAsset],
    durations_by_beat: Mapping[str, float],
    *,
    max_opening_card_sec: float = 5.0,
    max_consecutive_card_sec: float = 6.0,
    max_non_photo_share_pct: float = 10.0,
    timing_source: str = "manifest",
) -> QaCheckResult:
    """Evaluate opening, consecutive, and share limits with zero AI calls."""
    errors: list[str] = []
    warnings: list[str] = []
    fallback_beat_ids: list[str] = []
    exempt_card_beat_ids: list[str] = []
    opening_card_beat_ids: list[str] = []

    elapsed = 0.0
    total_sec = 0.0
    non_exempt_card_sec = 0.0
    current_run_sec = 0.0
    max_run_sec = 0.0

    for beat in script.beats:
        dur = float(durations_by_beat.get(beat.beat_id, 0.0))
        if dur <= 0.0:
            dur = _MIN_ESTIMATED_BEAT_SEC
        start = elapsed
        elapsed += dur
        total_sec += dur

        asset = assets_by_beat.get(beat.beat_id)
        if asset is None:
            errors.append(f"Beat {beat.beat_id!r} missing visual asset record")
            continue

        is_card = asset.provider == "local_card"
        if not is_card:
            current_run_sec = 0.0
            continue

        if _is_photo_eligible(beat):
            fallback_beat_ids.append(beat.beat_id)
            warnings.append(
                f"Beat {beat.beat_id!r} ({beat.visual_type}) used local_card "
                "fallback instead of photo"
            )

        # Opening window has NO exemptions (even stat_card or intro fails).
        if max_opening_card_sec > 0.0 and start < max_opening_card_sec:
            opening_card_beat_ids.append(beat.beat_id)
            errors.append(
                f"Opening image gap: beat {beat.beat_id!r} "
                f"({beat.section}/{beat.visual_type}) shows local_card at "
                f"{start:.2f}s within opening {max_opening_card_sec:g}s window"
            )

        if _is_exempt_card(beat):
            exempt_card_beat_ids.append(beat.beat_id)
            continue

        non_exempt_card_sec += dur
        current_run_sec += dur
        if current_run_sec > max_run_sec:
            max_run_sec = current_run_sec

    if max_run_sec > max_consecutive_card_sec + 1e-6:
        errors.append(
            f"Consecutive non-photo gap {max_run_sec:.2f}s exceeds "
            f"limit {max_consecutive_card_sec:g}s ({timing_source} timings)"
        )

    share_pct = (non_exempt_card_sec / total_sec * 100.0) if total_sec > 0.0 else 0.0
    if share_pct > max_non_photo_share_pct + 1e-6:
        errors.append(
            f"Non-photo share {share_pct:.1f}% ({non_exempt_card_sec:.2f}s/"
            f"{total_sec:.2f}s) exceeds limit {max_non_photo_share_pct:g}% "
            f"({timing_source} timings)"
        )

    details: dict[str, object] = {
        "timing_source": timing_source,
        "total_duration_sec": round(total_sec, 2),
        "non_exempt_card_sec": round(non_exempt_card_sec, 2),
        "max_consecutive_card_sec": round(max_run_sec, 2),
        "non_photo_share_pct": round(share_pct, 2),
        "fallback_beat_ids": fallback_beat_ids,
        "exempt_card_beat_ids": exempt_card_beat_ids,
        "opening_card_beat_ids": opening_card_beat_ids,
        "limits": {
            "max_opening_card_sec": max_opening_card_sec,
            "max_consecutive_card_sec": max_consecutive_card_sec,
            "max_non_photo_share_pct": max_non_photo_share_pct,
        },
    }
    return QaCheckResult(
        name="image_gaps",
        passed=not errors,
        errors=errors,
        warnings=warnings,
        details=details,
    )


def _load_durations(
    episode_dir: Path,
    script: EpisodeScript,
    manifest: Optional[EpisodeManifest],
) -> tuple[dict[str, float], str]:
    """Load exact manifest or TTS timings, falling back to deterministic estimates."""
    if manifest is not None and manifest.beats:
        return {t.beat_id: t.duration_sec for t in manifest.beats}, "manifest"
    timings_path = episode_dir / "audio" / "timings.json"
    if timings_path.is_file():
        try:
            from src.tts import TtsTimingsReport

            report = TtsTimingsReport.model_validate_json(
                timings_path.read_text(encoding="utf-8")
            )
            if report.beats:
                return {b.beat_id: b.duration_sec for b in report.beats}, "timings"
        except Exception:
            pass
    return estimate_beat_durations(script), "estimated"


def check_image_gaps(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    script: Optional[EpisodeScript] = None,
    assets: Optional[list[VisualAsset]] = None,
) -> QaCheckResult:
    """Run F43/F42 image-gap checks from episode artifacts or in-memory assets."""
    if script is None:
        script_path = episode_dir / "script.json"
        if not script_path.is_file():
            return QaCheckResult(
                name="image_gaps",
                passed=False,
                errors=[f"Missing script.json at {script_path}"],
            )
        try:
            script = EpisodeScript.model_validate_json(
                script_path.read_text(encoding="utf-8")
            )
        except Exception as exc:
            return QaCheckResult(
                name="image_gaps",
                passed=False,
                errors=[f"Invalid script.json: {exc}"],
            )

    manifest: Optional[EpisodeManifest] = None
    manifest_path = episode_dir / "manifest.json"
    if assets is None and manifest_path.is_file():
        try:
            manifest = EpisodeManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
        except Exception as exc:
            return QaCheckResult(
                name="image_gaps",
                passed=False,
                errors=[f"Invalid manifest.json during image-gap check: {exc}"],
            )

    assets_by_beat: dict[str, VisualAsset] = {}
    if assets is not None:
        assets_by_beat = {a.beat_id: a for a in assets}
    elif manifest is not None:
        assets_by_beat = {t.beat_id: t.visual_asset for t in manifest.beats}
    else:
        visuals_path = episode_dir / "visuals" / "visuals.json"
        if not visuals_path.is_file():
            return QaCheckResult(
                name="image_gaps",
                passed=False,
                errors=[
                    f"Missing visuals/visuals.json and manifest.json in {episode_dir}"
                ],
            )
        try:
            vm = VisualsManifest.model_validate_json(
                visuals_path.read_text(encoding="utf-8")
            )
            assets_by_beat = {a.beat_id: a for a in vm.assets}
        except Exception as exc:
            return QaCheckResult(
                name="image_gaps",
                passed=False,
                errors=[f"Invalid visuals/visuals.json: {exc}"],
            )

    durations, timing_source = _load_durations(episode_dir, script, manifest)
    vis = cfg.channel.visuals
    return evaluate_image_gaps(
        script,
        assets_by_beat,
        durations,
        max_opening_card_sec=vis.max_opening_card_sec,
        max_consecutive_card_sec=vis.max_consecutive_card_sec,
        max_non_photo_share_pct=vis.max_non_photo_share_pct,
        timing_source=timing_source,
    )
