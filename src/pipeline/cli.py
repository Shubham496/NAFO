"""CLI argument parser and entrypoint for the TubeProject daily pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from src.assembler.chapter_cache import parse_only_chapters
from src.pipeline.stages import VALID_TARGETS, _normalize_target, resolve_run_date
from src.run_log import DEFAULT_LOG_DB_REL, RunLogDB
from src.run_state import CORE_STAGE_ORDER, cleanup_output_dirs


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
        "--reuse-chapters",
        action="store_true",
        help="Reuse unchanged cached chapter MP4s during Stage 5 render",
    )
    parser.add_argument(
        "--only-chapters",
        default=None,
        help="Comma-separated chapter IDs to re-render in Stage 5 (e.g. ch_00,ch_03)",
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
    parser.add_argument(
        "--offline",
        action="store_true",
        help="For 'doctor': skip live HTTP provider and Meta token probes",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="For 'doctor': emit JSON report instead of plain text",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for single-stage and daily TubeProject runs."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.stage_pos == "doctor" or args.stage_flag == "doctor":
        import src.pipeline as _pipeline_pkg
        from src.doctor import (
            doctor_report_json,
            format_doctor_report,
            run_doctor,
        )

        cfg = _pipeline_pkg.load_config()
        today = resolve_run_date(args.date, cfg)
        report = run_doctor(cfg, run_date=today, offline=args.offline)
        print(doctor_report_json(report) if args.json else format_doctor_report(report))
        return 0 if report.ok else 1
    if args.stage_pos == "cleanup" or args.stage_flag == "cleanup":
        import src.pipeline as _pipeline_pkg

        cfg = _pipeline_pkg.load_config()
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

    import src.pipeline as _pipeline_pkg

    target = _normalize_target(args.stage_pos, args.stage_flag)
    cfg = _pipeline_pkg.load_config()
    run_date = resolve_run_date(args.date, cfg)
    music = Path(args.music) if args.music else None
    out_dir = Path(args.output_dir) if args.output_dir else None

    active_mode = args.mode or cfg.channel.channel.default_run_mode
    # Production episodes always fetch full article text for richer fact-grounding.
    use_full_text = bool(args.full_text or active_mode == "production")

    from src.pipeline import run_pipeline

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
            reuse_chapters=args.reuse_chapters,
            only_chapters=parse_only_chapters(args.only_chapters),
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
