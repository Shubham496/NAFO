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

import mimetypes
import re
import subprocess
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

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
