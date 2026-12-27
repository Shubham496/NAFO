"""SQLite execution and timing log for TubeProject runs and agent actions.

Stores structured history in ``logs/run_logs.db`` (git-ignored) using four
normalized tables plus summary views:
  - ``pipeline_runs``: one row per episode/CLI pipeline invocation
  - ``activity_logs``: one row per stage, API/review step, git/agent action
  - ``media_files``: one row per output/asset file (path, type, duration,
    dimensions, thumbnail link, provider, license, and attribution credit)
  - ``published_stories``: one row per episode story (URL, title, summary hash,
    key numbers, status, and YouTube video ID) for cross-day dedup/updates
  - ``v_stage_timing_summary``: aggregated duration and failure stats per action
  - ``v_episode_media_overview``: per-episode master video, thumbnail & counts
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
import sqlite3
import subprocess
import time
import uuid
import wave
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

_VID_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VID_STREAM_RE = re.compile(
    r"Stream\s+#\d+:\d+[^:]*:\s*Video:\s*([A-Za-z0-9_]+).*?(\d{3,5})x(\d{3,5})\b"
)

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

CREATE TABLE IF NOT EXISTS media_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT REFERENCES pipeline_runs(run_id) ON DELETE SET NULL,
    episode_date TEXT,
    role TEXT NOT NULL,
    beat_id TEXT,
    story_id TEXT,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL UNIQUE,
    file_type TEXT NOT NULL
        CHECK (file_type IN ('video', 'audio', 'image', 'subtitle', 'data', 'other')),
    mime_type TEXT,
    extension TEXT,
    size_bytes INTEGER,
    duration_sec REAL,
    width INTEGER,
    height INTEGER,
    codec TEXT,
    sample_rate INTEGER,
    thumbnail_path TEXT,
    provider TEXT,
    license TEXT,
    source_url TEXT,
    attribution_text TEXT,
    credit_required INTEGER NOT NULL DEFAULT 0,
    approved INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_media_files_date
    ON media_files(episode_date);
CREATE INDEX IF NOT EXISTS idx_media_files_role
    ON media_files(role);
CREATE INDEX IF NOT EXISTS idx_media_files_type
    ON media_files(file_type);
CREATE INDEX IF NOT EXISTS idx_media_files_credit
    ON media_files(credit_required);

CREATE TABLE IF NOT EXISTS published_stories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_date TEXT NOT NULL,
    story_id TEXT,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    source_name TEXT,
    category TEXT,
    published_at TEXT,
    summary_hash TEXT,
    key_numbers_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'selected'
        CHECK (status IN ('selected', 'approved', 'published')),
    is_update INTEGER NOT NULL DEFAULT 0,
    youtube_video_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(episode_date, url)
);

CREATE INDEX IF NOT EXISTS idx_published_stories_date
    ON published_stories(episode_date);
CREATE INDEX IF NOT EXISTS idx_published_stories_url
    ON published_stories(url);
CREATE INDEX IF NOT EXISTS idx_published_stories_status
    ON published_stories(status);

CREATE VIEW IF NOT EXISTS v_episode_media_overview AS
SELECT
    episode_date,
    MAX(CASE WHEN role = 'final_video' THEN file_path END) AS final_video_path,
    MAX(CASE WHEN role = 'final_video' THEN duration_sec END) AS final_duration_sec,
    MAX(CASE WHEN role = 'final_video' THEN size_bytes END) AS final_size_bytes,
    MAX(CASE WHEN role = 'thumbnail' THEN file_path END) AS thumbnail_path,
    MAX(CASE WHEN role = 'captions_srt' THEN file_path END) AS captions_path,
    COUNT(*) AS total_files,
    SUM(CASE WHEN file_type = 'video' THEN 1 ELSE 0 END) AS video_files,
    SUM(CASE WHEN file_type = 'audio' THEN 1 ELSE 0 END) AS audio_files,
    SUM(CASE WHEN file_type = 'image' THEN 1 ELSE 0 END) AS image_files,
    SUM(CASE WHEN credit_required = 1 THEN 1 ELSE 0 END) AS credit_required_count
FROM media_files
WHERE episode_date IS NOT NULL
GROUP BY episode_date;
"""


def _utc_now_iso() -> str:
    """Return current UTC timestamp (millisecond ISO-8601) for log ordering."""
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
    """Return byte size if ``raw_path`` exists as a file, else ``None``."""
    if not raw_path:
        return None
    p = Path(raw_path)
    return p.stat().st_size if p.is_file() else None


def _wav_duration_and_rate(path: Path) -> tuple[Optional[float], Optional[int]]:
    """Read WAV header for duration (seconds) and sample rate without decoding."""
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            if rate > 0:
                return round(frames / float(rate), 3), rate
    except (OSError, wave.Error, EOFError):
        return None, None
    return None, None


def _image_dimensions(path: Path) -> tuple[Optional[int], Optional[int]]:
    """Read image ``(width, height)`` lazily without loading full pixel data."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            return img.size
    except Exception:
        return None, None


def _probe_video_meta(
    path: Path,
) -> tuple[Optional[float], Optional[int], Optional[int], Optional[str]]:
    """Fast header-only video probe via bundled ``ffmpeg`` (no full decode)."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        proc = subprocess.run(
            [exe, "-hide_banner", "-i", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except Exception:
        return None, None, None, None
    # Header-only ffmpeg probe returns non-zero with no output target; parse stderr.
    stderr = proc.stderr or ""
    dur: Optional[float] = None
    m_dur = _VID_DUR_RE.search(stderr)
    if m_dur:
        dur = round(
            int(m_dur.group(1)) * 3600
            + int(m_dur.group(2)) * 60
            + float(m_dur.group(3)),
            3,
        )
    width = height = None
    codec: Optional[str] = None
    for line in stderr.splitlines():
        if "Video:" in line:
            m_vid = _VID_STREAM_RE.search(line)
            if m_vid:
                codec = m_vid.group(1)
                width = int(m_vid.group(2))
                height = int(m_vid.group(3))
                break
    return dur, width, height, codec


def _infer_file_type_and_mime(path: Path) -> tuple[str, Optional[str]]:
    """Map file extension to DB ``file_type`` bucket and MIME type."""
    ext = path.suffix.lower()
    mime, _ = mimetypes.guess_type(str(path))
    if ext in {".mp4", ".mov", ".mkv", ".webm"}:
        return "video", mime or "video/mp4"
    if ext in {".wav", ".mp3", ".m4a", ".aac", ".ogg"}:
        return "audio", mime or "audio/wav"
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return "image", mime or "image/png"
    if ext in {".srt", ".vtt"}:
        return "subtitle", mime or "application/x-subrip"
    if ext in {".json", ".yaml", ".yml", ".csv", ".txt"}:
        return "data", mime or "application/json"
    return "other", mime


def _license_requires_credit(
    license_name: Optional[str], provider: Optional[str]
) -> bool:
    """Return True when asset license/provider requires description attribution."""
    lic = (license_name or "").strip().lower()
    prov = (provider or "").strip().lower()
    if prov in {"local", "local_card", "gemini_tts"} or lic in {
        "",
        "original",
        "original branded card",
        "cc0",
        "public domain",
    }:
        return False
    if "cc-by" in lic or "cc by" in lic or "wikimedia" in prov or "attribution" in lic:
        return True
    # Unsplash API guidelines ask for attribution even though commercial use is free.
    return prov == "unsplash"


def _build_attribution(
    provider: Optional[str],
    license_name: Optional[str],
    source_url: Optional[str],
) -> Optional[str]:
    """Format a single attribution credit line, skipping local-only assets."""
    if not source_url or source_url == "local":
        return None
    prov = (provider or "source").strip()
    lic = (license_name or "unknown license").strip()
    return f"{prov} ({lic}): {source_url}"


class RunLogDB:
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

    def upsert_media_file(
        self,
        *,
        file_path: str | Path,
        role: str,
        episode_date: Optional[str] = None,
        run_id: Optional[str] = None,
        beat_id: Optional[str] = None,
        story_id: Optional[str] = None,
        file_type: Optional[str] = None,
        mime_type: Optional[str] = None,
        size_bytes: Optional[int] = None,
        duration_sec: Optional[float] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        codec: Optional[str] = None,
        sample_rate: Optional[int] = None,
        thumbnail_path: Optional[str] = None,
        provider: Optional[str] = None,
        license_name: Optional[str] = None,
        source_url: Optional[str] = None,
        attribution_text: Optional[str] = None,
        credit_required: Optional[bool] = None,
        approved: bool = False,
        details: Optional[dict[str, Any]] = None,
    ) -> int:
        """Insert or update a file record keyed by absolute normalized ``file_path``."""
        p = Path(file_path).resolve()
        norm_path = str(p)
        inferred_type, inferred_mime = _infer_file_type_and_mime(p)
        ftype = file_type or inferred_type
        mtype = mime_type or inferred_mime
        fsize = size_bytes if size_bytes is not None else _file_size_or_none(norm_path)
        dur = duration_sec
        srate = sample_rate
        w, h = width, height
        vcodec = codec
        if p.is_file():
            if ftype == "audio" and p.suffix.lower() == ".wav" and dur is None:
                dur, wav_rate = _wav_duration_and_rate(p)
                if srate is None:
                    srate = wav_rate
            if ftype == "image" and (w is None or h is None):
                iw, ih = _image_dimensions(p)
                w = w if w is not None else iw
                h = h if h is not None else ih
            if ftype == "video" and (dur is None or w is None or h is None):
                # Fill metadata for clips and Reels lacking QA JSON stats.
                vdur, vw, vh, vc = _probe_video_meta(p)
                dur = dur if dur is not None else vdur
                w = w if w is not None else vw
                h = h if h is not None else vh
                vcodec = vcodec or vc
        needs_credit = (
            credit_required
            if credit_required is not None
            else _license_requires_credit(license_name, provider)
        )
        attr = (
            attribution_text
            if attribution_text is not None
            else _build_attribution(provider, license_name, source_url)
        )
        now = _utc_now_iso()
        cur = self._conn.execute(
            """
            INSERT INTO media_files (
                run_id, episode_date, role, beat_id, story_id,
                file_name, file_path, file_type, mime_type, extension,
                size_bytes, duration_sec, width, height, codec, sample_rate,
                thumbnail_path, provider, license, source_url, attribution_text,
                credit_required, approved, details_json, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT(file_path) DO UPDATE SET
                -- Preserve previously probed/enriched fields when a caller omits them.
                run_id = COALESCE(excluded.run_id, media_files.run_id),
                episode_date = COALESCE(
                    excluded.episode_date, media_files.episode_date
                ),
                role = excluded.role,
                beat_id = COALESCE(excluded.beat_id, media_files.beat_id),
                story_id = COALESCE(excluded.story_id, media_files.story_id),
                file_name = excluded.file_name,
                file_type = excluded.file_type,
                mime_type = excluded.mime_type,
                extension = excluded.extension,
                size_bytes = excluded.size_bytes,
                duration_sec = COALESCE(
                    excluded.duration_sec, media_files.duration_sec
                ),
                width = COALESCE(excluded.width, media_files.width),
                height = COALESCE(excluded.height, media_files.height),
                codec = COALESCE(excluded.codec, media_files.codec),
                sample_rate = COALESCE(excluded.sample_rate, media_files.sample_rate),
                thumbnail_path = COALESCE(
                    excluded.thumbnail_path, media_files.thumbnail_path
                ),
                provider = COALESCE(excluded.provider, media_files.provider),
                license = COALESCE(excluded.license, media_files.license),
                source_url = COALESCE(excluded.source_url, media_files.source_url),
                attribution_text = COALESCE(
                    excluded.attribution_text, media_files.attribution_text
                ),
                credit_required = excluded.credit_required,
                approved = excluded.approved,
                details_json = excluded.details_json,
                updated_at = excluded.updated_at
            """,
            (
                run_id,
                episode_date,
                role,
                beat_id,
                story_id,
                p.name,
                norm_path,
                ftype,
                mtype,
                p.suffix.lower(),
                fsize,
                round(dur, 3) if dur is not None else None,
                w,
                h,
                vcodec,
                srate,
                thumbnail_path,
                provider,
                license_name,
                source_url,
                attr,
                1 if needs_credit else 0,
                1 if approved else 0,
                json.dumps(details or {}, ensure_ascii=False),
                now,
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def register_episode_media(
        self,
        episode_dir: str | Path,
        *,
        episode_date: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> int:
        """Scan an episode folder and upsert key media, assets & metadata rows."""
        ep = Path(episode_dir).resolve()
        if not ep.is_dir():
            return 0
        ep_date = episode_date or ep.name
        thumb = ep / "thumbnail.png"
        thumb_str = str(thumb) if thumb.is_file() else None

        qa_data: dict[str, Any] = {}
        qa_path = ep / "qa_report.json"
        if qa_path.is_file():
            try:
                qa_data = json.loads(qa_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                qa_data = {}
        stream = qa_data.get("stream_info") or {}
        approved = bool(qa_data.get("strict_approved", False))
        script_path = ep / "script.json"
        beat_story_map: dict[str, str] = {}
        if script_path.is_file():
            try:
                sc = json.loads(script_path.read_text(encoding="utf-8"))
                approved = bool(sc.get("approved", approved))
                for b in sc.get("beats", []):
                    if b.get("beat_id") and b.get("story_id"):
                        beat_story_map[b["beat_id"]] = b["story_id"]
            except json.JSONDecodeError:
                pass

        count = 0
        top_files = [
            ("final.mp4", "final_video", "local", "Original"),
            ("thumbnail.png", "thumbnail", "local", "Original"),
            ("captions.srt", "captions_srt", "local", "Original"),
            ("stories.json", "stories_json", "local", "Original"),
            ("script.json", "script_json", "local", "Original"),
            ("metadata.json", "metadata_json", "local", "Original"),
            ("manifest.json", "manifest_json", "local", "Original"),
            ("qa_report.json", "qa_report", "local", "Original"),
        ]
        for fname, role, prov, lic in top_files:
            fpath = ep / fname
            if not fpath.is_file():
                continue
            extra: dict[str, Any] = {}
            dur = width = height = srate = None
            codec = None
            if role == "final_video":
                dur = stream.get("duration_sec")
                width = stream.get("width")
                height = stream.get("height")
                codec = stream.get("video_codec")
                srate = stream.get("sample_rate")
                if qa_data.get("loudness"):
                    extra["loudness"] = qa_data["loudness"]
            self.upsert_media_file(
                file_path=fpath,
                role=role,
                episode_date=ep_date,
                run_id=run_id,
                duration_sec=dur,
                width=width,
                height=height,
                codec=codec,
                sample_rate=srate,
                thumbnail_path=thumb_str,
                provider=prov,
                license_name=lic,
                approved=approved,
                details=extra,
            )
            count += 1

        visuals_path = ep / "visuals" / "visuals.json"
        if visuals_path.is_file():
            try:
                vis = json.loads(visuals_path.read_text(encoding="utf-8"))
                for asset in vis.get("assets", []):
                    lpath = asset.get("local_path")
                    if not lpath:
                        continue
                    prov = asset.get("provider") or "unknown"
                    bid = asset.get("beat_id")
                    role = "local_card" if prov == "local_card" else "stock_photo"
                    self.upsert_media_file(
                        file_path=lpath,
                        role=role,
                        episode_date=ep_date,
                        run_id=run_id,
                        beat_id=bid,
                        story_id=beat_story_map.get(bid or ""),
                        width=asset.get("width"),
                        height=asset.get("height"),
                        thumbnail_path=thumb_str,
                        provider=prov,
                        license_name=asset.get("license"),
                        source_url=asset.get("source_url"),
                        approved=approved,
                        details={
                            "catalog_asset_id": asset.get("catalog_asset_id"),
                            "story_source_url": asset.get("story_source_url"),
                        },
                    )
                    count += 1
            except json.JSONDecodeError:
                pass

        for wav_path in sorted((ep / "audio").glob("beat_*.wav")):
            bid = wav_path.stem
            self.upsert_media_file(
                file_path=wav_path,
                role="beat_audio",
                episode_date=ep_date,
                run_id=run_id,
                beat_id=bid,
                story_id=beat_story_map.get(bid),
                codec="pcm_s16le",
                thumbnail_path=thumb_str,
                provider="gemini_tts",
                license_name="Original",
                approved=approved,
            )
            count += 1

        full_wav = ep / "audio" / "narration_full.wav"
        if full_wav.is_file():
            self.upsert_media_file(
                file_path=full_wav,
                role="narration_full",
                episode_date=ep_date,
                run_id=run_id,
                codec="pcm_s16le",
                thumbnail_path=thumb_str,
                provider="gemini_tts",
                license_name="Original",
                approved=approved,
            )
            count += 1

        for ch_mp4 in sorted((ep / "render").glob("chapter_*.mp4")):
            self.upsert_media_file(
                file_path=ch_mp4,
                role="chapter_video",
                episode_date=ep_date,
                run_id=run_id,
                thumbnail_path=thumb_str,
                provider="local",
                license_name="Original",
                approved=approved,
            )
            count += 1

        social_dir = ep / "social"
        if social_dir.is_dir():
            # Social export writes Reels to shorts/<story>/final.mp4 and carousel
            # slides to posts/<story>/slide_*.png (not carousels/).
            for reel_mp4 in sorted(social_dir.glob("shorts/*/final.mp4")):
                self.upsert_media_file(
                    file_path=reel_mp4,
                    role="social_reel",
                    episode_date=ep_date,
                    run_id=run_id,
                    story_id=reel_mp4.parent.name,
                    thumbnail_path=thumb_str,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1
            for slide_png in sorted(social_dir.glob("posts/*/slide_*.png")):
                self.upsert_media_file(
                    file_path=slide_png,
                    role="social_carousel",
                    episode_date=ep_date,
                    run_id=run_id,
                    story_id=slide_png.parent.name,
                    thumbnail_path=thumb_str,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1
            q_file = social_dir / "social_queue.json"
            if q_file.is_file():
                self.upsert_media_file(
                    file_path=q_file,
                    role="social_queue",
                    episode_date=ep_date,
                    run_id=run_id,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1

        if (ep / "script.json").is_file():
            self.register_episode_stories(ep, episode_date=ep_date)

        return count

    def upsert_published_story(
        self,
        *,
        episode_date: str,
        url: str,
        title: str,
        story_id: Optional[str] = None,
        source_name: Optional[str] = None,
        category: Optional[str] = None,
        published_at: Optional[str] = None,
        summary_text: Optional[str] = None,
        status: str = "selected",
        is_update: bool = False,
        youtube_video_id: Optional[str] = None,
    ) -> int:
        """Insert or update a story record in ``published_stories``."""
        now = _utc_now_iso()
        summary_hash = (
            hashlib.sha256(summary_text.strip().encode("utf-8")).hexdigest()[:16]
            if summary_text and summary_text.strip()
            else None
        )
        nums = sorted(
            set(re.findall(r"\b\d+(?:[.,]\d+)?%?\b", f"{title} {summary_text or ''}"))
        )[:25]
        cur = self._conn.execute(
            """
            INSERT INTO published_stories (
                episode_date, story_id, url, title, source_name, category,
                published_at, summary_hash, key_numbers_json, status,
                is_update, youtube_video_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(episode_date, url) DO UPDATE SET
                story_id = COALESCE(excluded.story_id, published_stories.story_id),
                title = excluded.title,
                source_name = COALESCE(
                    excluded.source_name, published_stories.source_name
                ),
                category = COALESCE(excluded.category, published_stories.category),
                published_at = COALESCE(
                    excluded.published_at, published_stories.published_at
                ),
                summary_hash = COALESCE(
                    excluded.summary_hash, published_stories.summary_hash
                ),
                key_numbers_json = CASE
                    WHEN excluded.key_numbers_json != '[]'
                    THEN excluded.key_numbers_json
                    ELSE published_stories.key_numbers_json
                END,
                status = CASE
                    WHEN published_stories.status = 'published' THEN 'published'
                    ELSE excluded.status
                END,
                is_update = MAX(published_stories.is_update, excluded.is_update),
                youtube_video_id = COALESCE(
                    excluded.youtube_video_id, published_stories.youtube_video_id
                ),
                updated_at = excluded.updated_at
            """,
            (
                episode_date,
                story_id,
                url.strip(),
                title.strip(),
                source_name,
                category,
                published_at,
                summary_hash,
                json.dumps(nums),
                status,
                1 if is_update else 0,
                youtube_video_id,
                now,
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    def register_episode_stories(
        self,
        episode_dir: str | Path,
        *,
        episode_date: Optional[str] = None,
        status: Optional[str] = None,
        youtube_video_id: Optional[str] = None,
    ) -> int:
        """Load ``script.json`` (+ ``stories.json``) and persist used stories."""
        ep = Path(episode_dir)
        ep_date = episode_date or ep.name
        script_path = ep / "script.json"
        if not script_path.is_file():
            return 0
        try:
            script_data = json.loads(script_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return 0

        raw_by_url: dict[str, dict[str, Any]] = {}
        stories_path = ep / "stories.json"
        if stories_path.is_file():
            try:
                bundle = json.loads(stories_path.read_text(encoding="utf-8"))
                for item in bundle.get("stories", []):
                    if item.get("url"):
                        raw_by_url[item["url"].strip()] = item
            except json.JSONDecodeError:
                pass

        eff_status = status or (
            "approved" if script_data.get("approved") else "selected"
        )
        saved = 0
        for ref in script_data.get("stories_used", []):
            url = (ref.get("url") or "").strip()
            title = (ref.get("title") or "").strip()
            if not url or not title:
                continue
            raw = raw_by_url.get(url, {})
            self.upsert_published_story(
                episode_date=ep_date,
                story_id=ref.get("story_id") or raw.get("id"),
                url=url,
                title=title,
                source_name=ref.get("source_name") or raw.get("source_name"),
                category=raw.get("category"),
                published_at=raw.get("published_at"),
                summary_text=raw.get("summary_text"),
                status=eff_status,
                youtube_video_id=youtube_video_id,
            )
            saved += 1
        return saved

    def list_published_stories(
        self,
        *,
        episode_date: Optional[str] = None,
        days: Optional[int] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Query ``published_stories`` with optional exact date or day lookback."""
        clauses: list[str] = []
        params: list[Any] = []
        if episode_date:
            clauses.append("episode_date = ?")
            params.append(episode_date)
        elif days is not None:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
                "%Y-%m-%d"
            )
            clauses.append("episode_date >= ?")
            params.append(cutoff)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"""
            SELECT * FROM published_stories
            {where_sql}
             ORDER BY episode_date DESC, id DESC
             LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    def list_media_files(
        self,
        *,
        episode_date: Optional[str] = None,
        role: Optional[str] = None,
        file_type: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Query indexed ``media_files`` rows with optional date/role/type filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if episode_date:
            clauses.append("episode_date = ?")
            params.append(episode_date)
        if role:
            clauses.append("role = ?")
            params.append(role)
        if file_type:
            clauses.append("file_type = ?")
            params.append(file_type)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"""
            SELECT * FROM media_files
            {where_sql}
             ORDER BY id DESC
             LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    def episode_media_overview(self) -> list[dict[str, Any]]:
        """Return per-episode media rollups from ``v_episode_media_overview``."""
        rows = self._conn.execute(
            "SELECT * FROM v_episode_media_overview ORDER BY episode_date DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def attribution_credits(
        self, episode_date: str, *, only_required: bool = False
    ) -> list[str]:
        """Return deduplicated attribution lines for an episode description."""
        clause = "AND credit_required = 1" if only_required else ""
        rows = self._conn.execute(
            f"""
            SELECT DISTINCT attribution_text
              FROM media_files
             WHERE episode_date = ?
               AND attribution_text IS NOT NULL
               {clause}
             ORDER BY attribution_text
            """,
            (episode_date,),
        ).fetchall()
        return [r["attribution_text"] for r in rows]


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


if __name__ == "__main__":
    raise SystemExit(main())
