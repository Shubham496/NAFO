"""Core SQLite ``RunLogDB`` wrapper for pipeline runs and activity logs."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from src.run_log.media import _MediaFilesMixin
from src.run_log.schema import (
    DEFAULT_LOG_DB_REL,
    SCHEMA_SQL,
    _file_size_or_none,
    _utc_now_iso,
)
from src.run_log.stories import _StoriesAndQueriesMixin


class RunLogDB(_MediaFilesMixin, _StoriesAndQueriesMixin):
    """Thin stdlib SQLite wrapper for TubeProject run and activity logs."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = (db_path or DEFAULT_LOG_DB_REL).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        # Enforce foreign keys and WAL so concurrent reads don't block pipeline writes.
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

    def reconcile_stale_runs(self, *, max_age_minutes: int = 120) -> int:
        """Mark abandoned ``running`` rows older than ``max_age_minutes`` as failed."""
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=max_age_minutes)
        now_iso = _utc_now_iso()
        rows = self._conn.execute(
            "SELECT run_id, started_at FROM pipeline_runs WHERE status = 'running'"
        ).fetchall()
        updated = 0
        for row in rows:
            try:
                started = datetime.fromisoformat(row["started_at"])
            except ValueError:
                continue
            if started.tzinfo is None:
                # Guard against naive timestamps written by older manual SQL inserts.
                started = started.replace(tzinfo=timezone.utc)
            if started <= cutoff:
                dur = round(
                    (datetime.fromisoformat(now_iso) - started).total_seconds(), 3
                )
                self._conn.execute(
                    """
                    UPDATE pipeline_runs
                       SET status = 'failed',
                           finished_at = ?,
                           duration_sec = ?,
                           error_message = ?
                     WHERE run_id = ?
                    """,
                    (
                        now_iso,
                        dur,
                        f"Reconciled stale running entry (>{max_age_minutes}m old)",
                        row["run_id"],
                    ),
                )
                updated += 1
        if updated:
            self._conn.commit()
        return updated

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
            # Catch BaseException so KeyboardInterrupt/SystemExit still log failure.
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
        """Return the most recent ``pipeline_runs`` rows, newest first."""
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
        """Return recent ``activity_logs`` rows filtered by date and/or action."""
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
        """Return aggregated timing and failure counts from the summary view."""
        rows = self._conn.execute(
            "SELECT * FROM v_stage_timing_summary ORDER BY category, action"
        ).fetchall()
        return [dict(r) for r in rows]
