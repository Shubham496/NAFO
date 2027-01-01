"""Stage 6: Daily pipeline CLI orchestrator and stage runner package."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from src.config_loader import AppConfig, load_config
from src.pipeline.cli import build_arg_parser, main
from src.pipeline.stages import (
    VALID_TARGETS,
    PipelineRunResult,
    PipelineStageRunners,
    PipelineTarget,
    StageName,
    _normalize_target,
    _run_gather,
    _run_qa,
    _run_render,
    _run_script,
    _run_social,
    _run_stage_pair_concurrent,
    _run_tts,
    _run_tts_and_visuals_concurrent,
    _run_upload,
    _run_visuals,
    resolve_run_date,
)
from src.run_log import RunLogDB, get_git_short_sha
from src.run_state import (
    CORE_STAGE_ORDER,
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
from src.thumbnail import ThumbnailLayout

__all__ = [
    "PipelineRunResult",
    "PipelineStageRunners",
    "PipelineTarget",
    "StageName",
    "VALID_TARGETS",
    "_normalize_target",
    "_run_gather",
    "_run_qa",
    "_run_render",
    "_run_script",
    "_run_social",
    "_run_stage_pair_concurrent",
    "_run_tts",
    "_run_tts_and_visuals_concurrent",
    "_run_upload",
    "_run_visuals",
    "build_arg_parser",
    "load_config",
    "main",
    "resolve_run_date",
    "run_pipeline",
]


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
    reuse_chapters: bool = False,
    only_chapters: Optional[set[str]] = None,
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
                        reuse_chapters=reuse_chapters,
                        only_chapters=only_chapters,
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
