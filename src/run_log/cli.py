"""CLI entrypoint for inspecting and updating ``logs/run_logs.db``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

from src.run_log.db import RunLogDB
from src.run_log.schema import DEFAULT_LOG_DB_REL


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect or append TubeProject SQLite run logs (logs/run_logs.db)"
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_LOG_DB_REL),
        help="Path to SQLite log database (default: logs/run_logs.db)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="Create or migrate run_logs.db schema")
    p_runs = sub.add_parser("runs", help="List recent pipeline runs")
    p_runs.add_argument("--limit", type=int, default=20)
    p_logs = sub.add_parser("logs", help="List recent activity log rows")
    p_logs.add_argument("--limit", type=int, default=30)
    p_logs.add_argument("--date", default=None)
    p_logs.add_argument("--action", default=None)
    sub.add_parser("summary", help="Show aggregated timing stats per action")
    p_log = sub.add_parser("log", help="Append an ad-hoc/agent log entry")
    p_log.add_argument("--category", required=True)
    p_log.add_argument("--action", required=True)
    p_log.add_argument("--summary", default="")
    p_log.add_argument(
        "--status",
        choices=("running", "success", "warning", "failed", "skipped"),
        default="success",
    )
    p_log.add_argument("--date", default=None)
    p_log.add_argument("--duration", type=float, default=None)
    p_log.add_argument("--model", default=None)
    p_log.add_argument("--items", type=int, default=None)
    p_log.add_argument("--tokens-in", type=int, default=None)
    p_log.add_argument("--tokens-out", type=int, default=None)
    p_log.add_argument("--output-path", default=None)
    p_log.add_argument("--details", default="{}")
    p_idx = sub.add_parser("index", help="Index an episode directory into media_files")
    p_idx.add_argument("--dir", required=True, help="Episode directory path")
    p_idx.add_argument("--date", default=None)
    p_media = sub.add_parser("media", help="List indexed media_files rows")
    p_media.add_argument("--date", default=None)
    p_media.add_argument("--role", default=None)
    p_media.add_argument("--type", dest="file_type", default=None)
    p_media.add_argument("--limit", type=int, default=50)
    sub.add_parser("episodes", help="Show per-episode video/thumbnail/asset overview")
    p_cred = sub.add_parser("credits", help="Print attribution lines for an episode")
    p_cred.add_argument("--date", required=True)
    p_cred.add_argument("--required-only", action="store_true")
    p_stories = sub.add_parser("stories", help="List recorded published_stories rows")
    p_stories.add_argument("--date", default=None)
    p_stories.add_argument("--days", type=int, default=None)
    p_stories.add_argument("--limit", type=int, default=100)
    p_rec = sub.add_parser(
        "reconcile", help="Mark abandoned stale 'running' rows as failed"
    )
    p_rec.add_argument("--max-age-min", type=int, default=120)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for inspecting, indexing, and reconciling ``run_logs.db``."""
    args = _build_parser().parse_args(argv)
    with RunLogDB(Path(args.db)) as db:
        if args.cmd == "init":
            print(f"[run_log] initialized {db.db_path}")
        elif args.cmd == "runs":
            print(json.dumps(db.recent_runs(args.limit), indent=2))
        elif args.cmd == "logs":
            print(
                json.dumps(
                    db.recent_logs(
                        args.limit, episode_date=args.date, action=args.action
                    ),
                    indent=2,
                )
            )
        elif args.cmd == "summary":
            print(json.dumps(db.stage_summary(), indent=2))
        elif args.cmd == "log":
            row_id = db.log_action(
                category=args.category,
                action=args.action,
                summary=args.summary,
                status=args.status,
                episode_date=args.date,
                duration_sec=args.duration,
                model_name=args.model,
                items_count=args.items,
                tokens_in=args.tokens_in,
                tokens_out=args.tokens_out,
                output_path=args.output_path,
                details=json.loads(args.details),
            )
            print(f"[run_log] logged activity id={row_id} -> {db.db_path}")
        elif args.cmd == "index":
            n = db.register_episode_media(args.dir, episode_date=args.date)
            print(f"[run_log] indexed {n} media files from {args.dir} -> {db.db_path}")
        elif args.cmd == "media":
            print(
                json.dumps(
                    db.list_media_files(
                        episode_date=args.date,
                        role=args.role,
                        file_type=args.file_type,
                        limit=args.limit,
                    ),
                    indent=2,
                )
            )
        elif args.cmd == "episodes":
            print(json.dumps(db.episode_media_overview(), indent=2))
        elif args.cmd == "credits":
            for line in db.attribution_credits(
                args.date, only_required=args.required_only
            ):
                print(line)
        elif args.cmd == "stories":
            print(
                json.dumps(
                    db.list_published_stories(
                        episode_date=args.date,
                        days=args.days,
                        limit=args.limit,
                    ),
                    indent=2,
                )
            )
        elif args.cmd == "reconcile":
            n = db.reconcile_stale_runs(max_age_minutes=args.max_age_min)
            print(f"[run_log] reconciled {n} stale running row(s) -> {db.db_path}")
    return 0
