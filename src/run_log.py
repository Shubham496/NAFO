"""SQLite execution and timing log for TubeProject runs and agent actions.

Stores structured history in ``logs/run_logs.db`` (git-ignored) using two
normalized tables plus a timing summary view:
  - ``pipeline_runs``: one row per episode/CLI pipeline invocation
  - ``activity_logs``: one row per stage, API/review step, git/agent action
  - ``v_stage_timing_summary``: aggregated duration and failure stats per action
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

DEFAULT_LOG_DB_REL = Path("logs") / "run_logs.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    episode_date TEXT NOT NULL,
    target TEXT NOT NULL,
    mode TEXT,
    preset TEXT,
    episode_dir TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'success', 'halted_for_approval', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_sec REAL,
    git_commit TEXT,
    triggered_by TEXT NOT NULL DEFAULT 'cli',
    halted_for_approval INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT REFERENCES pipeline_runs(run_id) ON DELETE SET NULL,
    episode_date TEXT,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'success'
        CHECK (status IN ('running', 'success', 'warning', 'failed', 'skipped')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_sec REAL,
    summary TEXT NOT NULL DEFAULT '',
    model_name TEXT,
    api_calls INTEGER,
    tokens_in INTEGER,
    tokens_out INTEGER,
    items_count INTEGER,
    output_path TEXT,
    output_bytes INTEGER,
    error_type TEXT,
    error_message TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_date
    ON pipeline_runs(episode_date);
CREATE INDEX IF NOT EXISTS idx_pipeline_runs_status
    ON pipeline_runs(status);
CREATE INDEX IF NOT EXISTS idx_activity_logs_run_id
    ON activity_logs(run_id);
CREATE INDEX IF NOT EXISTS idx_activity_logs_date
    ON activity_logs(episode_date);
CREATE INDEX IF NOT EXISTS idx_activity_logs_action_status
    ON activity_logs(action, status);
CREATE INDEX IF NOT EXISTS idx_activity_logs_started_at
    ON activity_logs(started_at);

CREATE VIEW IF NOT EXISTS v_stage_timing_summary AS
SELECT
    category,
    action,
    COUNT(*) AS total_runs,
    SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS ok_runs,
    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_runs,
    ROUND(AVG(duration_sec), 2) AS avg_sec,
    ROUND(MIN(duration_sec), 2) AS min_sec,
    ROUND(MAX(duration_sec), 2) AS max_sec,
    ROUND(SUM(COALESCE(duration_sec, 0.0)), 2) AS total_sec,
    MAX(started_at) AS last_started_at
FROM activity_logs
GROUP BY category, action;
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def get_git_short_sha(cwd: Optional[Path] = None) -> Optional[str]:
    """Return short HEAD SHA for traceability, or ``None`` if unavailable."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    sha = proc.stdout.strip()
    return sha if proc.returncode == 0 and sha else None


def _file_size_or_none(raw_path: Optional[str]) -> Optional[int]:
    if not raw_path:
        return None
    p = Path(raw_path)
    return p.stat().st_size if p.is_file() else None


class RunLogDB:
    """Thin stdlib SQLite wrapper for TubeProject run and activity logs."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = (db_path or DEFAULT_LOG_DB_REL).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> RunLogDB:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def start_run(
        self,
        *,
        episode_date: str,
        target: str,
        episode_dir: str,
        mode: Optional[str] = None,
        preset: Optional[str] = None,
        triggered_by: str = "cli",
        git_commit: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        run_id: Optional[str] = None,
    ) -> str:
        """Insert a ``running`` row into ``pipeline_runs`` and return ``run_id``."""
        rid = run_id or f"{episode_date}_{uuid.uuid4().hex[:8]}"
        self._conn.execute(
            """
            INSERT INTO pipeline_runs (
                run_id, episode_date, target, mode, preset, episode_dir,
                status, started_at, git_commit, triggered_by, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?)
            """,
            (
                rid,
                episode_date,
                target,
                mode,
                preset,
                episode_dir,
                _utc_now_iso(),
                git_commit,
                triggered_by,
                json.dumps(metadata or {}, ensure_ascii=False),
            ),
        )
        self._conn.commit()
        return rid

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        duration_sec: Optional[float] = None,
        halted_for_approval: bool = False,
        error_message: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Mark a ``pipeline_runs`` row completed with timing and status."""
        row = self._conn.execute(
            "SELECT started_at, metadata_json FROM pipeline_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        finished_at = _utc_now_iso()
        dur = duration_sec
        merged_meta: dict[str, Any] = {}
        if row is not None:
            if dur is None:
                start_dt = datetime.fromisoformat(row["started_at"])
                end_dt = datetime.fromisoformat(finished_at)
                dur = round((end_dt - start_dt).total_seconds(), 3)
            try:
                merged_meta = json.loads(row["metadata_json"] or "{}")
            except json.JSONDecodeError:
                merged_meta = {}
        if metadata:
            merged_meta.update(metadata)
        self._conn.execute(
            """
            UPDATE pipeline_runs
               SET status = ?,
                   finished_at = ?,
                   duration_sec = ?,
                   halted_for_approval = ?,
                   error_message = ?,
                   metadata_json = ?
             WHERE run_id = ?
            """,
            (
                status,
                finished_at,
                dur,
                1 if halted_for_approval else 0,
                error_message,
                json.dumps(merged_meta, ensure_ascii=False),
                run_id,
            ),
        )
        self._conn.commit()

    def log_action(
        self,
        *,
        category: str,
        action: str,
        summary: str = "",
        status: str = "success",
        run_id: Optional[str] = None,
        episode_date: Optional[str] = None,
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
        duration_sec: Optional[float] = None,
        model_name: Optional[str] = None,
        api_calls: Optional[int] = None,
        tokens_in: Optional[int] = None,
        tokens_out: Optional[int] = None,
        items_count: Optional[int] = None,
        output_path: Optional[str] = None,
        output_bytes: Optional[int] = None,
        error_type: Optional[str] = None,
        error_message: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> int:
        """Insert a completed or point-in-time record into ``activity_logs``."""
        now = _utc_now_iso()
        out_bytes = (
            output_bytes
            if output_bytes is not None
            else _file_size_or_none(output_path)
        )
        cur = self._conn.execute(
            """
            INSERT INTO activity_logs (
                run_id, episode_date, category, action, status,
                started_at, finished_at, duration_sec, summary,
                model_name, api_calls, tokens_in, tokens_out,
                items_count, output_path, output_bytes,
                error_type, error_message, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                episode_date,
                category,
                action,
                status,
                started_at or now,
                finished_at or now,
                round(duration_sec, 3) if duration_sec is not None else None,
                summary,
                model_name,
                api_calls,
                tokens_in,
                tokens_out,
                items_count,
                output_path,
                out_bytes,
                error_type,
                error_message,
                json.dumps(details or {}, ensure_ascii=False),
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    @contextmanager
    def track_action(
        self,
        *,
        category: str,
        action: str,
        run_id: Optional[str] = None,
        episode_date: Optional[str] = None,
        summary: str = "",
    ) -> Iterator[dict[str, Any]]:
        """Time a block and write an ``activity_logs`` row on exit or error."""
        started_at = _utc_now_iso()
        t0 = time.perf_counter()
        ctx: dict[str, Any] = {
            "summary": summary,
            "status": "success",
            "details": {},
        }
        error_type: Optional[str] = None
        error_message: Optional[str] = None
        try:
            yield ctx
        except BaseException as exc:
            ctx["status"] = "failed"
            error_type = type(exc).__name__
            error_message = str(exc)
            raise
        finally:
            elapsed = round(time.perf_counter() - t0, 3)
            self.log_action(
                run_id=run_id,
                episode_date=episode_date,
                category=category,
                action=action,
                status=ctx.get("status", "success"),
                started_at=started_at,
                finished_at=_utc_now_iso(),
                duration_sec=elapsed,
                summary=ctx.get("summary", summary),
                model_name=ctx.get("model_name"),
                api_calls=ctx.get("api_calls"),
                tokens_in=ctx.get("tokens_in"),
                tokens_out=ctx.get("tokens_out"),
                items_count=ctx.get("items_count"),
                output_path=ctx.get("output_path"),
                output_bytes=ctx.get("output_bytes"),
                error_type=error_type,
                error_message=error_message,
                details=ctx.get("details"),
            )

    def recent_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM pipeline_runs
             ORDER BY started_at DESC
             LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def recent_logs(
        self,
        limit: int = 50,
        *,
        episode_date: Optional[str] = None,
        action: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if episode_date:
            clauses.append("episode_date = ?")
            params.append(episode_date)
        if action:
            clauses.append("action = ?")
            params.append(action)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"""
            SELECT * FROM activity_logs
            {where_sql}
             ORDER BY id DESC
             LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    def stage_summary(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM v_stage_timing_summary ORDER BY category, action"
        ).fetchall()
        return [dict(r) for r in rows]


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
    return parser


def main(argv: Optional[list[str]] = None) -> int:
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
