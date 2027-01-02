"""CLI entrypoint for ``python -m src.meta_uploader``."""

from __future__ import annotations

import argparse
from typing import Optional

from src.config_loader import load_config

from .models import (
    DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
    DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
    DEFAULT_QUEUE_KEY,
    _load_meta_config_from_env,
    _load_r2_config_from_env,
    _parse_local_start,
)
from .queue import (
    DEFAULT_STEP_MINUTES,
    build_social_queue,
    publish_due_items,
    schedule_social_items,
)
from .r2 import R2Client


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Meta Graph API scheduler (Facebook native + Instagram R2 queue)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sched = sub.add_parser(
        "schedule",
        help="Schedule FB natively and queue IG posts on Cloudflare R2.",
    )
    sched.add_argument("--date", required=True, help="Episode run date (YYYY-MM-DD).")
    sched.add_argument(
        "--start",
        required=True,
        help="First post local timestamp, e.g. '2026-12-24 03:00'.",
    )
    sched.add_argument(
        "--step-minutes",
        type=int,
        default=DEFAULT_STEP_MINUTES,
        help="Gap between scheduled posts in minutes (default: 120).",
    )
    sched.add_argument("--start-index", type=int, default=1)
    sched.add_argument("--end-index", type=int, default=None)
    sched.add_argument("--timezone", default="Asia/Kolkata")
    sched.add_argument("--reels-only", action="store_true")
    sched.add_argument("--posts-only", action="store_true")
    sched.add_argument("--fb-only", action="store_true")
    sched.add_argument("--ig-only", action="store_true")
    sched.add_argument("--dry-run", action="store_true")
    sched.add_argument(
        "--allow-unreviewed",
        action="store_true",
        help="Skip qa_report.json and video_review.json gate (dev testing only).",
    )

    pub = sub.add_parser(
        "publish-due",
        help="Publish queued Instagram items whose scheduled time has arrived.",
    )
    pub.add_argument("--queue-key", default=DEFAULT_QUEUE_KEY)
    pub.add_argument(
        "--max-per-run",
        type=int,
        default=None,
        help="Optional cap on due items processed per run (e.g. 1).",
    )
    pub.add_argument("--no-cleanup", action="store_true")
    pub.add_argument(
        "--failed-retention-days",
        type=int,
        default=DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
        help="Days to retain failed IG media on R2 before cleanup (default: 7).",
    )
    pub.add_argument(
        "--history-retention-days",
        type=int,
        default=DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
        help="Days to keep terminal IG entries in queue JSON (default: 30).",
    )
    pub.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for ``schedule`` and ``publish-due`` social commands."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "publish-due":
        meta = _load_meta_config_from_env()
        r2 = R2Client(_load_r2_config_from_env())
        _, published, failed = publish_due_items(
            meta,
            r2,
            queue_key=args.queue_key,
            cleanup_r2=not args.no_cleanup,
            dry_run=args.dry_run,
            max_per_run=args.max_per_run,
            failed_retention_days=args.failed_retention_days,
            history_retention_days=args.history_retention_days,
        )
        print(f"Instagram publish-due finished: published={published}, failed={failed}")
        return 1 if failed else 0

    cfg = load_config()
    episode_dir = cfg.project_root / "output" / args.date
    if not args.allow_unreviewed:
        from src.video_review import require_video_review_signoff

        require_video_review_signoff(episode_dir, require_qa_report=True)
    export_path = episode_dir / "social" / "social_export.json"
    from src.social_export import SocialExportReport

    export = SocialExportReport.model_validate_json(
        export_path.read_text(encoding="utf-8")
    )
    if args.reels_only and args.posts_only:
        parser.error("Cannot combine --reels-only and --posts-only")
    media_filter = (
        "reel" if args.reels_only else ("carousel" if args.posts_only else "all")
    )
    if args.step_minutes < DEFAULT_STEP_MINUTES:
        print(
            f"[WARN] step_minutes={args.step_minutes} is below recommended "
            f"{DEFAULT_STEP_MINUTES}m IG cadence."
        )
    if media_filter == "all":
        overlap = sorted(
            {s.story_id for s in export.shorts} & {p.story_id for p in export.posts}
        )
        if overlap:
            print(
                f"[WARN] {len(overlap)} story_id(s) appear in both Reels and Posts; "
                "rotating carousels to avoid back-to-back duplicates."
            )
    start_local = _parse_local_start(args.start, args.timezone)
    queue = build_social_queue(
        export,
        start_local=start_local,
        step_minutes=args.step_minutes,
        start_index=args.start_index,
        end_index=args.end_index,
        timezone_name=args.timezone,
        media_filter=media_filter,  # type: ignore[arg-type]
    )
    local_queue_path = export_path.parent / "social_queue.json"

    if args.dry_run:
        if not local_queue_path.is_file():
            local_queue_path.write_text(
                queue.model_dump_json(indent=2), encoding="utf-8"
            )
        print(f"[DRY-RUN] Built {len(queue.items)} queue items -> {local_queue_path}")
        for item in queue.items:
            print(
                f"  - {item.scheduled_at_local} | {item.media_type:8s} | {item.title}"
            )
        return 0

    do_fb = not args.ig_only
    do_ig = not args.fb_only
    meta = _load_meta_config_from_env()
    r2 = R2Client(_load_r2_config_from_env()) if do_ig else None
    schedule_social_items(
        queue,
        meta=meta,
        r2=r2,
        local_queue_path=local_queue_path,
        do_fb=do_fb,
        do_ig=do_ig,
    )
    fb_failed = sum(1 for it in queue.items if it.fb_status == "failed")
    ig_failed = sum(1 for it in queue.items if it.ig_status == "failed")
    print(
        f"Processed {len(queue.items)} items "
        f"(fb_failed={fb_failed}, ig_failed={ig_failed}). "
        f"Saved queue to {local_queue_path}"
    )
    return 1 if (fb_failed or ig_failed) else 0
