"""Stage 6 (Task 6.1): Daily pipeline CLI orchestrator and stage runner.

Coordinates the decoupled stages under ``output/YYYY-MM-DD/``:
  - ``gather``  -> Stage 1: ``stories.json``
  - ``script``  -> Stage 2: ``script.json`` + ``metadata.json`` (+ review gate)
  - ``tts``     -> Stage 3: ``audio/*.wav``, ``audio/timings.json``
  - ``visuals`` -> Stage 4: ``visuals/*``, ``visuals/visuals.json``
  - ``render``  -> Stage 5: ``manifest.json``, ``final.mp4``, ``captions.srt``,
                   ``thumbnail.png``
  - ``all``     -> Full daily pipeline honoring the Stage 2 human approval gate

Supports both ``python -m src.pipeline --stage <stage> --date YYYY-MM-DD`` and
``python -m src.pipeline <stage> --date YYYY-MM-DD`` (defaulting to ``all``).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
import time
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.assembler import assemble_episode
from src.config_loader import AppConfig, load_config
from src.gather import gather_news, resolve_timezone
from src.qa import format_qa_report, run_prepublish_qa
from src.run_log import DEFAULT_LOG_DB_REL, RunLogDB, get_git_short_sha
from src.run_state import (
    CORE_STAGE_ORDER,
    EpisodeRunState,
    cleanup_output_dirs,
    collect_reused_artifacts,
    compute_config_hash,
    ensure_run_state,
    format_failure_next_step,
    is_stage_reusable,
    mark_stage_done,
    mark_stage_failed,
    save_run_state,
    snapshot_stage_inputs,
    sync_config_and_language,
)
from src.schemas import EpisodeScript, StylePreset, VideoEncoder
from src.scriptwriter import approve_script, generate_script_and_metadata
from src.social_export import export_episode_social
from src.thumbnail import ThumbnailLayout, generate_episode_thumbnail
from src.tts import generate_tts_for_episode
from src.uploader import upload_episode_to_youtube
from src.visuals import resolve_visuals_for_episode

StageName = Literal[
    "gather", "script", "tts", "visuals", "render", "social", "qa", "upload"
]
PipelineTarget = Literal[
    "gather",
    "script",
    "tts",
    "visuals",
    "render",
    "social",
    "qa",
    "upload",
    "all",
]
VALID_TARGETS: tuple[str, ...] = (
    "gather",
    "script",
    "tts",
    "visuals",
    "render",
    "social",
    "qa",
    "upload",
    "all",
    "run",
    "cleanup",
)


class PipelineRunResult(BaseModel):
    """Structured summary of executed pipeline stages and produced artifacts."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    target: PipelineTarget
    episode_dir: str
    executed_stages: list[StageName] = Field(default_factory=list)
    halted_for_approval: bool = False
    skipped_stages: list[StageName] = Field(default_factory=list)
    artifacts: dict[str, str] = Field(default_factory=dict)


@dataclass
class PipelineStageRunners:
    """Injectable stage callables for deterministic unit testing."""

    gather_fn: Callable[..., Any] = gather_news
    script_fn: Callable[..., Any] = generate_script_and_metadata
    approve_fn: Callable[..., Any] = approve_script
    tts_fn: Callable[..., Any] = generate_tts_for_episode
    visuals_fn: Callable[..., Any] = resolve_visuals_for_episode
    assemble_fn: Callable[..., Any] = assemble_episode
    thumbnail_fn: Callable[..., Any] = generate_episode_thumbnail
    social_fn: Callable[..., Any] = export_episode_social
    qa_fn: Callable[..., Any] = run_prepublish_qa
    upload_fn: Callable[..., Any] = upload_episode_to_youtube


def resolve_run_date(raw_date: Optional[str], cfg: AppConfig) -> date:
    """Parse ``YYYY-MM-DD`` or return today's date in the configured timezone."""
    if raw_date:
        return date.fromisoformat(raw_date)
    tz = resolve_timezone(cfg.channel.channel.timezone)
    return datetime.now(tz).date()


def _normalize_target(
    positional: Optional[str], flag_stage: Optional[str]
) -> PipelineTarget:
    """Resolve mutually consistent positional or ``--stage`` target."""
    if positional and flag_stage and positional != flag_stage:
        raise ValueError(
            f"Conflicting stages: positional {positional!r} vs "
            f"--stage {flag_stage!r}"
        )
    chosen = flag_stage or positional or "all"
    if chosen == "run":
        # Backward-compatible CLI alias for the full pipeline target.
        return "all"
    if chosen not in {
        "gather",
        "script",
        "tts",
        "visuals",
        "render",
        "social",
        "qa",
        "upload",
        "all",
    }:
        raise ValueError(f"Unsupported pipeline stage: {chosen!r}")
    return chosen  # type: ignore[return-value]


def _run_gather(
    cfg: AppConfig,
    run_date: date,
    episode_dir: Path,
    *,
    fetch_full_text: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 1 news gathering and return its output artifact map."""
    bundle, stories_path = runners.gather_fn(
        cfg, run_date=run_date, fetch_full_text=fetch_full_text
    )
    print(f"[gather] {len(bundle.stories)} stories -> {stories_path}")
    return {"stories": str(stories_path)}


def _run_script(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    stories_fallback_dir: Optional[Path] = None,
    story_count: Optional[int],
    review: bool,
    approve: bool,
    runners: PipelineStageRunners,
) -> tuple[EpisodeScript, dict[str, str]]:
    """Execute Stage 2 script generation and optional interactive/auto approval."""
    stories_path = episode_dir / "stories.json"
    # Preset subdirs (e.g. /instagram) reuse the daily stories.json one level up.
    if not stories_path.is_file() and stories_fallback_dir is not None:
        shared_stories = stories_fallback_dir / "stories.json"
        if shared_stories.is_file():
            stories_path = shared_stories
    script, metadata, script_path, meta_path = runners.script_fn(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=episode_dir,
        story_count=story_count,
    )
    print(
        f"[script] {len(script.beats)} beats across "
        f"{len(script.stories_used)} stories -> {script_path} "
        f"(title={metadata.title!r}, approved={script.approved})"
    )
    if approve or review:
        script = runners.approve_fn(
            script_path,
            approve=True if approve else None,
            stories_path=stories_path if stories_path.is_file() else None,
            pronunciation=cfg.pronunciation,
        )
        print(f"[script] review complete (approved={script.approved})")
    return script, {"script": str(script_path), "metadata": str(meta_path)}


def _run_tts(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    allow_unapproved: bool,
    allow_english: bool,
    force_tts: bool = False,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 3 Hinglish/Hindi TTS synthesis and return timings path."""
    script_path = episode_dir / "script.json"
    tts_kwargs: dict[str, Any] = {
        "script_path": script_path,
        "cfg": cfg,
        "output_dir": episode_dir,
        "allow_unapproved": allow_unapproved,
        "allow_english": allow_english,
    }
    # Only pass force=True when set so fake test runners without that kwarg still work.
    if force_tts:
        tts_kwargs["force"] = True
    report, timings_path = runners.tts_fn(**tts_kwargs)
    print(
        f"[tts] {len(report.beats)} beats ({report.total_duration_sec:.2f}s, "
        f"voice={report.voice_id}) -> {timings_path}"
    )
    return {"timings": str(timings_path)}


def _run_visuals(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    allow_unapproved: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 4 copyright-safe stock/card visual resolution."""
    script_path = episode_dir / "script.json"
    assets, _, visuals_path = runners.visuals_fn(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        allow_unapproved=allow_unapproved,
    )
    print(f"[visuals] resolved {len(assets)} assets -> {visuals_path}")
    return {"visuals": str(visuals_path)}


def _run_render(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    music_path: Optional[Path],
    preferred_encoder: VideoEncoder,
    thumbnail_layout: ThumbnailLayout,
    allow_unapproved: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 5 video assembly, captions export, and thumbnail generation."""
    script_path = episode_dir / "script.json"
    manifest, final_mp4, srt_path = runners.assemble_fn(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        music_path=music_path,
        preferred_encoder=preferred_encoder,
        allow_unapproved=allow_unapproved,
    )
    thumb_path, _ = runners.thumbnail_fn(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        layout=thumbnail_layout,
        allow_unapproved=allow_unapproved,
    )
    print(
        f"[render] {final_mp4} ({manifest.total_duration_sec:.2f}s, "
        f"encoder={manifest.encoder}), {srt_path}, {thumb_path}"
    )
    return {
        "manifest": str(episode_dir / "manifest.json"),
        "video": str(final_mp4),
        "captions": str(srt_path),
        "thumbnail": str(thumb_path),
    }


def _run_qa(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    allow_unapproved: bool,
    allow_english: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 6 pre-publish QA and raise if any check fails."""
    report, report_path = runners.qa_fn(
        episode_dir,
        cfg,
        allow_unapproved=allow_unapproved,
        allow_english=allow_english,
    )
    print(format_qa_report(report))
    print(f"[qa] report -> {report_path}")
    if not report.passed:
        raise RuntimeError(
            f"Pre-publish QA failed ({len(report.errors)} errors); "
            f"see {report_path}"
        )
    return {"qa_report": str(report_path)}


def _run_social(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    music_path: Optional[Path],
    preferred_encoder: VideoEncoder,
    allow_unapproved: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Export per-story Reels/Shorts MP4s and 4:5 Instagram carousels."""
    script_path = episode_dir / "script.json"
    report, report_path = runners.social_fn(
        script_path,
        cfg,
        output_dir=episode_dir,
        music_path=music_path,
        preferred_encoder=preferred_encoder,
        allow_unapproved=allow_unapproved,
    )
    print(
        f"[social] {len(report.shorts)} shorts, "
        f"{len(report.posts)} carousels -> {report_path}"
    )
    return {"social_export": str(report_path)}


def _run_upload(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    schedule_upload: bool,
    publish_at_override: Optional[str],
    dry_run: bool,
    allow_unapproved: bool,
    allow_english: bool,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 6 YouTube upload (private/scheduled only)."""
    result, receipt_path = runners.upload_fn(
        episode_dir,
        cfg,
        schedule=bool(schedule_upload or publish_at_override),
        publish_at_override=publish_at_override,
        allow_unapproved=allow_unapproved,
        allow_english=allow_english,
        dry_run=dry_run,
    )
    print(
        f"[upload] video_id={result.video_id} status={result.privacy_status} "
        f"publish_at={result.publish_at} -> {receipt_path}"
    )
    return {"upload_result": str(receipt_path)}


def _run_stage_pair_concurrent(
    pair: tuple[
        tuple[StageName, Callable[[], dict[str, str]]],
        tuple[StageName, Callable[[], dict[str, str]]],
    ],
    *,
    episode_dir: Path,
    run_log: Optional[RunLogDB],
    run_id: Optional[str],
    ep_date_str: str,
    run_state: Optional[EpisodeRunState] = None,
    run_date: Optional[date] = None,
) -> tuple[list[StageName], dict[str, str]]:
    """Run two disjoint pipeline stages concurrently; log strictly on main thread."""
    (name_a, fn_a), (name_b, fn_b) = pair
    stage_inputs = {
        name: snapshot_stage_inputs(episode_dir, name) for name in (name_a, name_b)
    }

    def _timed(
        fn: Callable[[], dict[str, str]],
    ) -> tuple[str, str, float, Optional[dict[str, str]], Optional[BaseException]]:
        started = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        try:
            arts = fn()
            err: Optional[BaseException] = None
        except BaseException as exc:
            arts = None
            err = exc
        elapsed = round(time.perf_counter() - t0, 3)
        return started, datetime.now(timezone.utc).isoformat(), elapsed, arts, err

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(_timed, fn_a)
        fut_b = pool.submit(_timed, fn_b)
        outcomes = [
            (name_a, name_b, fut_a.result()),
            (name_b, name_a, fut_b.result()),
        ]

    done_stages: list[StageName] = []
    merged_arts: dict[str, str] = {}
    first_error: Optional[tuple[StageName, BaseException, str]] = None
    for stage_name, peer_name, (started, finished, elapsed, arts, err) in outcomes:
        if run_log is not None:
            run_log.log_action(
                run_id=run_id,
                episode_date=ep_date_str,
                category="pipeline_stage",
                action=stage_name,
                status="failed" if err is not None else "success",
                started_at=started,
                finished_at=finished,
                duration_sec=elapsed,
                summary=f"Stage {stage_name}",
                output_path=next(iter(arts.values()), None) if arts else None,
                error_type=type(err).__name__ if err is not None else None,
                error_message=str(err) if err is not None else None,
                details={
                    "artifacts": sorted(arts.keys()) if arts else [],
                    "concurrent_with": peer_name,
                },
            )
        if err is not None:
            kind = (
                mark_stage_failed(
                    run_state,
                    stage_name,
                    started_at=started,
                    finished_at=finished,
                    exc=err,
                )
                if run_state is not None
                else "error"
            )
            if first_error is None:
                first_error = (stage_name, err, kind)
        elif arts is not None:
            if run_state is not None:
                mark_stage_done(
                    run_state,
                    stage_name,
                    started_at=started,
                    finished_at=finished,
                    artifacts=arts,
                    input_hashes=stage_inputs[stage_name],
                )
            done_stages.append(stage_name)
            merged_arts.update(arts)
    if run_state is not None:
        save_run_state(episode_dir, run_state)
    if first_error is not None:
        failed_stage, err, kind = first_error
        if run_date is not None:
            print(
                format_failure_next_step(  # type: ignore[arg-type]
                    failed_stage, kind, run_date, episode_dir
                )
            )
        raise err
    return done_stages, merged_arts


def _run_tts_and_visuals_concurrent(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    allow_unapproved: bool,
    allow_english: bool,
    force_tts: bool,
    runners: PipelineStageRunners,
    run_log: Optional[RunLogDB],
    run_id: Optional[str],
    ep_date_str: str,
    run_state: Optional[EpisodeRunState] = None,
    run_date: Optional[date] = None,
) -> tuple[list[StageName], dict[str, str]]:
    """Run independent ``tts`` and ``visuals`` in parallel; log on main thread."""
    return _run_stage_pair_concurrent(
        (
            (
                "tts",
                lambda: _run_tts(
                    cfg,
                    episode_dir,
                    allow_unapproved=allow_unapproved,
                    allow_english=allow_english,
                    force_tts=force_tts,
                    runners=runners,
                ),
            ),
            (
                "visuals",
                lambda: _run_visuals(
                    cfg,
                    episode_dir,
                    allow_unapproved=allow_unapproved,
                    runners=runners,
                ),
            ),
        ),
        episode_dir=episode_dir,
        run_log=run_log,
        run_id=run_id,
        ep_date_str=ep_date_str,
        run_state=run_state,
        run_date=run_date,
    )


def run_pipeline(
    cfg: AppConfig,
    *,
    target: PipelineTarget = "all",
    run_date: Optional[date] = None,
    style_preset: Optional[StylePreset] = None,
    output_dir: Optional[Path] = None,
    story_count: Optional[int] = None,
    mode: Optional[Literal["production", "test"]] = None,
    fetch_full_text: bool = False,
    review: bool = False,
    approve: bool = False,
    allow_unapproved: bool = False,
    allow_english: bool = False,
    reuse_script: bool = False,
    resume_from: Optional[str] = None,
    force_tts: bool = False,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    thumbnail_layout: ThumbnailLayout = "auto",
    run_social: bool = False,
    run_qa: bool = False,
    schedule_upload: bool = False,
    publish_at: Optional[str] = None,
    dry_run: bool = False,
    runners: Optional[PipelineStageRunners] = None,
    run_log: Optional[RunLogDB] = None,
    triggered_by: str = "cli",
) -> PipelineRunResult:
    """Execute one pipeline stage or a full daily episode run."""
    active_runners = runners or PipelineStageRunners()
    active_cfg = cfg
    if style_preset is not None:
        new_video = active_cfg.channel.video.model_copy(
            update={"style_preset": style_preset}
        )
        new_channel = active_cfg.channel.model_copy(update={"video": new_video})
        active_cfg = active_cfg.model_copy(update={"channel": new_channel})
    if mode is not None:
        new_meta = active_cfg.channel.channel.model_copy(
            update={"default_run_mode": mode}
        )
        new_channel = active_cfg.channel.model_copy(update={"channel": new_meta})
        active_cfg = active_cfg.model_copy(update={"channel": new_channel})

    if target != "upload" and (schedule_upload or publish_at or dry_run):
        upload_flags = [
            flag
            for flag, enabled in (
                ("--schedule-upload", schedule_upload),
                ("--publish-at", bool(publish_at)),
                ("--dry-run", dry_run),
            )
            if enabled
        ]
        raise ValueError(
            f"Upload option(s) {', '.join(upload_flags)} require --stage upload "
            f"(got target={target!r}); refusing to ignore them silently."
        )
    if resume_from is not None:
        valid_resume = ("auto", *CORE_STAGE_ORDER, "social", "qa")
        if resume_from not in valid_resume:
            raise ValueError(
                f"Unsupported --resume-from stage {resume_from!r}; "
                f"expected one of {', '.join(valid_resume)}."
            )
        if target != "all":
            raise ValueError(
                f"--resume-from {resume_from!r} requires target 'all' "
                f"(got target={target!r})."
            )

    resolved_date = run_date or resolve_run_date(None, active_cfg)
    base_dir = active_cfg.project_root / "output" / resolved_date.isoformat()
    if output_dir is not None:
        episode_dir = output_dir
    elif style_preset == "mews_9x16" and cfg.channel.video.style_preset != "mews_9x16":
        # Keep portrait override outputs isolated from the default 16:9 episode dir.
        episode_dir = base_dir / "instagram"
    else:
        episode_dir = base_dir
    episode_dir.mkdir(parents=True, exist_ok=True)

    result = PipelineRunResult(
        run_date=resolved_date,
        target=target,
        episode_dir=str(episode_dir),
    )
    ep_date_str = resolved_date.isoformat()
    run_id = (
        run_log.start_run(
            episode_date=ep_date_str,
            target=target,
            mode=active_cfg.channel.channel.default_run_mode,
            preset=active_cfg.channel.video.style_preset,
            episode_dir=str(episode_dir),
            triggered_by=triggered_by,
            git_commit=get_git_short_sha(active_cfg.project_root),
        )
        if run_log is not None
        else None
    )

    existing_script_path = episode_dir / "script.json"
    run_state = ensure_run_state(episode_dir, resolved_date, active_cfg)
    cfg_hash = compute_config_hash(active_cfg)
    lang_mode = active_cfg.channel.audio.language_mode
    prev_config_mismatch = (
        run_state.config_hash != cfg_hash or run_state.language_mode != lang_mode
    )

    candidate_stages: list[StageName] = (
        list(CORE_STAGE_ORDER)  # type: ignore[list-item]
        if target == "all"
        else [target]
    )
    if run_social and "social" not in candidate_stages:
        candidate_stages.append("social")
    if run_qa and "qa" not in candidate_stages:
        candidate_stages.append("qa")

    stages_to_run: list[StageName] = list(candidate_stages)
    if target == "all" and resume_from == "auto":
        if prev_config_mismatch:
            print(
                "[pipeline] Config or language_mode changed since run.json; "
                "re-running all stages."
            )
        else:
            stages_to_run = []
            for st in candidate_stages:
                if is_stage_reusable(
                    run_state,
                    st,
                    episode_dir=episode_dir,
                    config_hash=cfg_hash,
                    language_mode=lang_mode,
                ):
                    result.skipped_stages.append(st)
                else:
                    stages_to_run.append(st)
            # If an earlier stage must re-run, keep downstream stages in the plan.
            if stages_to_run:
                earliest = candidate_stages.index(stages_to_run[0])
                for st in candidate_stages[earliest:]:
                    if st not in stages_to_run and st in ("render", "social", "qa"):
                        if st in result.skipped_stages:
                            result.skipped_stages.remove(st)
                        stages_to_run.append(st)
            result.artifacts.update(
                collect_reused_artifacts(
                    run_state, [str(s) for s in result.skipped_stages]
                )
            )
            if result.skipped_stages:
                print(
                    "[pipeline] Resuming from run.json; skipping completed: "
                    + ", ".join(result.skipped_stages)
                )
    elif target == "all" and resume_from is not None:
        if resume_from in candidate_stages:
            start_idx = candidate_stages.index(resume_from)  # type: ignore[arg-type]
            result.skipped_stages.extend(candidate_stages[:start_idx])
            stages_to_run = candidate_stages[start_idx:]
            result.artifacts.update(
                collect_reused_artifacts(
                    run_state, [str(s) for s in result.skipped_stages]
                )
            )
        else:
            stages_to_run = [resume_from]  # type: ignore[list-item]
    elif target == "all" and reuse_script and existing_script_path.is_file():
        result.skipped_stages.extend(["gather", "script"])
        stages_to_run = [s for s in candidate_stages if s not in ("gather", "script")]
        result.artifacts["script"] = str(existing_script_path)
        meta_path = episode_dir / "metadata.json"
        if meta_path.is_file():
            result.artifacts["metadata"] = str(meta_path)

    needs_approval = "script" not in stages_to_run and any(
        s in stages_to_run
        for s in ("tts", "visuals", "render", "social", "qa", "upload")
    )
    if target == "all" and needs_approval and existing_script_path.is_file():
        existing_script = EpisodeScript.model_validate_json(
            existing_script_path.read_text(encoding="utf-8")
        )
        result.artifacts.setdefault("script", str(existing_script_path))
        if not existing_script.approved and not allow_unapproved:
            result.halted_for_approval = True
            if run_log is not None and run_id is not None:
                run_log.finish_run(
                    run_id, status="halted_for_approval", halted_for_approval=True
                )
            print(
                "[pipeline] Halted at Stage 2 human review gate "
                "(approved=False). Review with:\n"
                f"  python -m src.scriptwriter --review "
                f"--date {ep_date_str}"
            )
            return result

    sync_config_and_language(run_state, active_cfg)
    if prev_config_mismatch and target == "all":
        for st in candidate_stages:
            run_state.stages[st] = run_state.stages[st].model_copy(
                update={"status": "pending", "artifacts": {}, "input_hashes": {}}
            )
    save_run_state(episode_dir, run_state)

    try:
        idx = 0
        while idx < len(stages_to_run):
            stage = stages_to_run[idx]
            if (
                stage == "tts"
                and idx + 1 < len(stages_to_run)
                and stages_to_run[idx + 1] == "visuals"
            ):
                done_pair, pair_arts = _run_tts_and_visuals_concurrent(
                    active_cfg,
                    episode_dir,
                    allow_unapproved=allow_unapproved,
                    allow_english=allow_english,
                    force_tts=force_tts,
                    runners=active_runners,
                    run_log=run_log,
                    run_id=run_id,
                    ep_date_str=ep_date_str,
                    run_state=run_state,
                    run_date=resolved_date,
                )
                result.executed_stages.extend(done_pair)
                result.artifacts.update(pair_arts)
                idx += 2
                continue
            if (
                stage == "social"
                and idx + 1 < len(stages_to_run)
                and stages_to_run[idx + 1] == "qa"
            ):
                done_pair, pair_arts = _run_stage_pair_concurrent(
                    (
                        (
                            "social",
                            lambda: _run_social(
                                active_cfg,
                                episode_dir,
                                music_path=music_path,
                                preferred_encoder=preferred_encoder,
                                allow_unapproved=allow_unapproved,
                                runners=active_runners,
                            ),
                        ),
                        (
                            "qa",
                            lambda: _run_qa(
                                active_cfg,
                                episode_dir,
                                allow_unapproved=allow_unapproved,
                                allow_english=allow_english,
                                runners=active_runners,
                            ),
                        ),
                    ),
                    episode_dir=episode_dir,
                    run_log=run_log,
                    run_id=run_id,
                    ep_date_str=ep_date_str,
                    run_state=run_state,
                    run_date=resolved_date,
                )
                result.executed_stages.extend(done_pair)
                result.artifacts.update(pair_arts)
                idx += 2
                continue
            idx += 1
            stage_started_at = datetime.now(timezone.utc).isoformat()
            stage_inputs = snapshot_stage_inputs(episode_dir, stage)
            log_cm = (
                run_log.track_action(
                    category="pipeline_stage",
                    action=stage,
                    run_id=run_id,
                    episode_date=ep_date_str,
                    summary=f"Stage {stage}",
                )
                if run_log is not None
                else None
            )
            if log_cm is not None:
                log_ctx = log_cm.__enter__()
            else:
                log_ctx = None
            try:
                if stage == "gather":
                    arts = _run_gather(
                        active_cfg,
                        resolved_date,
                        episode_dir,
                        fetch_full_text=fetch_full_text,
                        runners=active_runners,
                    )
                elif stage == "script":
                    script, arts = _run_script(
                        active_cfg,
                        episode_dir,
                        stories_fallback_dir=base_dir,
                        story_count=story_count,
                        review=review,
                        approve=approve,
                        runners=active_runners,
                    )
                    if log_ctx is not None:
                        log_ctx["items_count"] = len(script.beats)
                        log_ctx["output_path"] = arts.get("script")
                        log_ctx["details"] = {
                            "stories_used": len(script.stories_used),
                            "approved": script.approved,
                        }
                    mark_stage_done(
                        run_state,
                        stage,
                        started_at=stage_started_at,
                        finished_at=datetime.now(timezone.utc).isoformat(),
                        artifacts=arts,
                        input_hashes=stage_inputs,
                    )
                    save_run_state(episode_dir, run_state)
                    result.executed_stages.append(stage)
                    result.artifacts.update(arts)
                    if target == "all" and not script.approved and not allow_unapproved:
                        result.halted_for_approval = True
                        # Close stage log before recording halted run status (and avoid
                        # double __exit__ inside the finally block below).
                        if log_cm is not None:
                            log_cm.__exit__(None, None, None)
                            log_cm = None
                        if run_log is not None and run_id is not None:
                            run_log.finish_run(
                                run_id,
                                status="halted_for_approval",
                                halted_for_approval=True,
                            )
                        print(
                            "[pipeline] Halted at Stage 2 human review gate "
                            "(approved=False). Review with:\n"
                            f"  python -m src.scriptwriter --review "
                            f"--date {ep_date_str}"
                        )
                        return result
                    continue
                elif stage == "tts":
                    arts = _run_tts(
                        active_cfg,
                        episode_dir,
                        allow_unapproved=allow_unapproved,
                        allow_english=allow_english,
                        force_tts=force_tts,
                        runners=active_runners,
                    )
                elif stage == "visuals":
                    arts = _run_visuals(
                        active_cfg,
                        episode_dir,
                        allow_unapproved=allow_unapproved,
                        runners=active_runners,
                    )
                elif stage == "render":
                    arts = _run_render(
                        active_cfg,
                        episode_dir,
                        music_path=music_path,
                        preferred_encoder=preferred_encoder,
                        thumbnail_layout=thumbnail_layout,
                        allow_unapproved=allow_unapproved,
                        runners=active_runners,
                    )
                elif stage == "social":
                    arts = _run_social(
                        active_cfg,
                        episode_dir,
                        music_path=music_path,
                        preferred_encoder=preferred_encoder,
                        allow_unapproved=allow_unapproved,
                        runners=active_runners,
                    )
                elif stage == "qa":
                    arts = _run_qa(
                        active_cfg,
                        episode_dir,
                        allow_unapproved=allow_unapproved,
                        allow_english=allow_english,
                        runners=active_runners,
                    )
                elif stage == "upload":
                    arts = _run_upload(
                        active_cfg,
                        episode_dir,
                        schedule_upload=schedule_upload,
                        publish_at_override=publish_at,
                        dry_run=dry_run,
                        allow_unapproved=allow_unapproved,
                        allow_english=allow_english,
                        runners=active_runners,
                    )
                else:  # pragma: no cover - guarded by Literal
                    raise ValueError(f"Unknown stage: {stage!r}")
                if log_ctx is not None:
                    primary = arts.get("video") or next(iter(arts.values()), None)
                    log_ctx["output_path"] = primary
                    log_ctx["details"] = {"artifacts": sorted(arts.keys())}
                mark_stage_done(
                    run_state,
                    stage,
                    started_at=stage_started_at,
                    finished_at=datetime.now(timezone.utc).isoformat(),
                    artifacts=arts,
                    input_hashes=stage_inputs,
                )
                save_run_state(episode_dir, run_state)
                result.executed_stages.append(stage)
                result.artifacts.update(arts)
            except BaseException as exc:
                failure_kind = mark_stage_failed(
                    run_state,
                    stage,
                    started_at=stage_started_at,
                    finished_at=datetime.now(timezone.utc).isoformat(),
                    exc=exc,
                )
                save_run_state(episode_dir, run_state)
                print(
                    format_failure_next_step(
                        stage, failure_kind, resolved_date, episode_dir
                    )
                )
                if log_cm is not None:
                    log_cm.__exit__(type(exc), exc, exc.__traceback__)
                    log_cm = None
                raise
            finally:
                if log_cm is not None:
                    log_cm.__exit__(None, None, None)
    except BaseException as exc:
        if run_log is not None and run_id is not None:
            run_log.finish_run(run_id, status="failed", error_message=str(exc))
        raise

    if run_log is not None and run_id is not None:
        # Index generated media after stages that write visuals/renders/QA reports.
        if any(s in result.executed_stages for s in ("visuals", "render", "qa")):
            run_log.register_episode_media(
                episode_dir, episode_date=ep_date_str, run_id=run_id
            )
        run_log.finish_run(run_id, status="success")
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI parser supporting single-stage and full daily runs."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 6: Daily news video pipeline CLI"
    )
    parser.add_argument(
        "stage_pos",
        nargs="?",
        choices=VALID_TARGETS,
        help="Optional stage or 'all'/'run' (defaults to full daily run)",
    )
    parser.add_argument(
        "--stage",
        dest="stage_flag",
        choices=VALID_TARGETS,
        default=None,
        help=(
            "Single stage to run (gather, script, tts, visuals, render, qa, "
            "upload) or all"
        ),
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--stories",
        type=int,
        default=None,
        help="Override story count during Stage 2 script generation",
    )
    parser.add_argument(
        "--full-text",
        action="store_true",
        help="Fetch plain article paragraphs in Stage 1 when RSS summary is short",
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Run interactive Stage 2 human script review after script generation",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Mark generated script approved=True after grounding verification",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Allow downstream stages on unapproved script.json (dev testing only)",
    )
    parser.add_argument(
        "--allow-english",
        action="store_true",
        help="Explicitly allow non-Hindi audio if configured (owner override)",
    )
    parser.add_argument(
        "--reuse-script",
        action="store_true",
        help="Skip gather/script if script.json exists and reuse cached TTS audio",
    )
    parser.add_argument(
        "--resume-from",
        choices=("auto", *CORE_STAGE_ORDER, "social", "qa"),
        default=None,
        help=(
            "Resume a full run from 'auto' (using output/YYYY-MM-DD/run.json) "
            "or from an explicit stage"
        ),
    )
    parser.add_argument(
        "--force-tts",
        action="store_true",
        help="Force fresh TTS synthesis even if cached beat WAVs match script.json",
    )
    parser.add_argument(
        "--encoder",
        choices=("h264_amf", "libx264", "h264_nvenc", "h264_qsv"),
        default="h264_amf",
        help="Preferred video encoder for Stage 5 render",
    )
    parser.add_argument(
        "--music",
        default=None,
        help="Optional explicit background music track path for Stage 5 render",
    )
    parser.add_argument(
        "--thumbnail-layout",
        choices=("auto", "collage", "hero"),
        default="auto",
        help="Thumbnail layout for Stage 5/6 render",
    )
    parser.add_argument(
        "--preset",
        choices=("briefing_16x9", "mews_9x16"),
        default=None,
        help="Override video preset (briefing_16x9 YouTube or mews_9x16 Instagram)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional explicit episode output directory",
    )
    parser.add_argument(
        "--social",
        action="store_true",
        help="Export per-story Reels/Shorts MP4s and 4:5 Instagram carousels",
    )
    parser.add_argument(
        "--qa",
        action="store_true",
        help="Run pre-publish QA checks after render/all completes",
    )
    parser.add_argument(
        "--schedule-upload",
        action="store_true",
        help="Schedule private YouTube upload for channel publish_time (19:00)",
    )
    parser.add_argument(
        "--publish-at",
        default=None,
        help="Explicit ISO-8601 timezone-aware publishAt timestamp for upload",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry-run upload stage without calling YouTube Data API",
    )
    parser.add_argument(
        "--mode",
        choices=("production", "test"),
        default=None,
        help="Duration mode: production (8-10 min) or test (1.2-1.5 min)",
    )
    parser.add_argument(
        "--keep-days",
        type=int,
        default=14,
        help="For 'cleanup': keep dated output/YYYY-MM-DD/ dirs from last N days",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="For 'cleanup': actually delete old output dirs (dry-run by default)",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for single-stage and daily TubeProject runs."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.stage_pos == "cleanup" or args.stage_flag == "cleanup":
        cfg = load_config()
        today = resolve_run_date(args.date, cfg)
        targets = cleanup_output_dirs(
            cfg.project_root / "output",
            keep_days=args.keep_days,
            today=today,
            apply=args.yes,
        )
        mode_label = "Deleted" if args.yes else "Dry-run (pass --yes to delete)"
        if not targets:
            print(
                f"[cleanup] {mode_label}: no output folders older than "
                f"{args.keep_days} days."
            )
        else:
            print(f"[cleanup] {mode_label}: {len(targets)} folder(s):")
            for path in targets:
                print(f"  {path}")
        return 0
    if args.review and args.approve:
        parser.error("Cannot specify both --review and --approve")

    target = _normalize_target(args.stage_pos, args.stage_flag)
    cfg = load_config()
    run_date = resolve_run_date(args.date, cfg)
    music = Path(args.music) if args.music else None
    out_dir = Path(args.output_dir) if args.output_dir else None

    active_mode = args.mode or cfg.channel.channel.default_run_mode
    # Production episodes always fetch full article text for richer fact-grounding.
    use_full_text = bool(args.full_text or active_mode == "production")

    with RunLogDB(cfg.project_root / DEFAULT_LOG_DB_REL) as run_log:
        result = run_pipeline(
            cfg,
            target=target,
            run_date=run_date,
            style_preset=args.preset,  # type: ignore[arg-type]
            output_dir=out_dir,
            story_count=args.stories,
            mode=args.mode,
            fetch_full_text=use_full_text,
            review=args.review,
            approve=args.approve,
            allow_unapproved=args.allow_unapproved,
            allow_english=args.allow_english,
            reuse_script=args.reuse_script,
            resume_from=args.resume_from,
            force_tts=args.force_tts,
            music_path=music,
            preferred_encoder=args.encoder,  # type: ignore[arg-type]
            thumbnail_layout=args.thumbnail_layout,  # type: ignore[arg-type]
            run_social=args.social,
            run_qa=args.qa,
            schedule_upload=args.schedule_upload,
            publish_at=args.publish_at,
            dry_run=args.dry_run,
            run_log=run_log,
        )
    # Exit code 2 lets automation distinguish human-QA halt from hard failures (1).
    return 2 if result.halted_for_approval else 0


if __name__ == "__main__":
    raise SystemExit(main())
