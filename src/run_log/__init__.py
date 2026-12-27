"""SQLite execution, media & published-story log package (``logs/run_logs.db``)."""

from __future__ import annotations

from src.run_log.cli import _build_parser, main
from src.run_log.db import RunLogDB
from src.run_log.schema import (
    DEFAULT_LOG_DB_REL,
    SCHEMA_SQL,
    _build_attribution,
    _file_size_or_none,
    _image_dimensions,
    _infer_file_type_and_mime,
    _license_requires_credit,
    _probe_video_meta,
    _utc_now_iso,
    _wav_duration_and_rate,
    get_git_short_sha,
)

__all__ = [
    "DEFAULT_LOG_DB_REL",
    "SCHEMA_SQL",
    "RunLogDB",
    "_build_attribution",
    "_build_parser",
    "_file_size_or_none",
    "_image_dimensions",
    "_infer_file_type_and_mime",
    "_license_requires_credit",
    "_probe_video_meta",
    "_utc_now_iso",
    "_wav_duration_and_rate",
    "get_git_short_sha",
    "main",
]
