"""Stage runners, dataclasses, and concurrent pair execution for the pipeline."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.assembler import assemble_episode
from src.config_loader import AppConfig
from src.gather import gather_news, resolve_timezone
from src.qa import check_image_gaps, format_qa_report, run_prepublish_qa
from src.run_log import RunLogDB
from src.run_state import (
    EpisodeRunState,
    format_failure_next_step,
    mark_stage_done,
    mark_stage_failed,
    save_run_state,
    snapshot_stage_inputs,
)
from src.schemas import EpisodeScript, VideoEncoder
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
    "doctor",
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
    # F43: fail closed before rendering when visual gaps exceed configured limits.
    if visuals_path.is_file() and script_path.is_file():
        gap_res = check_image_gaps(episode_dir, cfg, assets=assets)
        for warn in gap_res.warnings:
            print(f"[visuals] WARN: {warn}")
        if not gap_res.passed:
            raise RuntimeError(
                "Post-visuals image-gap gate failed: " + "; ".join(gap_res.errors)
            )
    return {"visuals": str(visuals_path)}


def _run_render(
    cfg: AppConfig,
    episode_dir: Path,
    *,
    music_path: Optional[Path],
    preferred_encoder: VideoEncoder,
    thumbnail_layout: ThumbnailLayout,
    allow_unapproved: bool,
    reuse_chapters: bool = False,
    only_chapters: Optional[set[str]] = None,
    runners: PipelineStageRunners,
) -> dict[str, str]:
    """Execute Stage 5 video assembly, captions export, and thumbnail generation."""
    script_path = episode_dir / "script.json"
    assemble_kwargs: dict[str, Any] = {
        "script_path": script_path,
        "cfg": cfg,
        "output_dir": episode_dir,
        "music_path": music_path,
        "preferred_encoder": preferred_encoder,
        "allow_unapproved": allow_unapproved,
    }
    # Only pass cache flags when set so fake test runners without them still work.
    if reuse_chapters:
        assemble_kwargs["reuse_chapters"] = True
    if only_chapters is not None:
        assemble_kwargs["only_chapters"] = only_chapters
    manifest, final_mp4, srt_path = runners.assemble_fn(**assemble_kwargs)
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
