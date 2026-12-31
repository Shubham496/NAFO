"""Cross-day published-story deduplication and follow-up update detection."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, timedelta
from typing import Any, Optional

from src.config_loader import AppConfig
from src.schemas import StoryItem

from .fetching import title_similarity

_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_UPDATE_MARKER_RE = re.compile(
    r"\b(?:day\s+\d+|updated?|arrest(?:ed|s)?|resigns?|dies|died|verdict|"
    r"suspend(?:ed|s)?|enters?|lift(?:ed|s)?|approv(?:ed|es)?|reject(?:ed|s)?|"
    r"launch(?:ed|es)?|returns?|reach(?:ed|es)?|confirms?|confirmed)\b",
    re.IGNORECASE,
)


def _extract_numbers(text: str) -> set[str]:
    return set(_NUMBER_RE.findall(text))


def _summary_hash(summary_text: str) -> Optional[str]:
    cleaned = summary_text.strip()
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def load_recent_published_stories(
    cfg: AppConfig, target_date: date, lookback_days: int
) -> list[dict[str, Any]]:
    """Load prior-day ``published_stories`` rows without creating a new DB."""
    if lookback_days <= 0:
        return []
    db_path = cfg.project_root / "logs" / "run_logs.db"
    if not db_path.is_file():
        return []
    min_date = (target_date - timedelta(days=lookback_days)).isoformat()
    max_date = target_date.isoformat()
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """
                SELECT episode_date, url, title, summary_hash,
                       key_numbers_json, status
                  FROM published_stories
                 WHERE episode_date >= ? AND episode_date < ?
                   AND status = 'published'
                 ORDER BY episode_date DESC
                """,
                (min_date, max_date),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def apply_cross_day_dedup(
    items: list[StoryItem],
    recent_rows: list[dict[str, Any]],
    similarity_threshold: float,
) -> list[StoryItem]:
    """Drop unchanged repeats from prior days and flag follow-ups ``is_update``."""
    if not recent_rows:
        return items
    kept: list[StoryItem] = []
    for item in items:
        item_url = str(item.url).strip()
        matched: Optional[dict[str, Any]] = None
        same_url = False
        for row in recent_rows:
            row_url = str(row.get("url") or "").strip()
            if row_url and item_url == row_url:
                matched = row
                same_url = True
                break
            row_title = str(row.get("title") or "")
            if row_title and title_similarity(item.title, row_title) >= (
                similarity_threshold
            ):
                matched = row
                break
        if matched is None:
            kept.append(item)
            continue

        try:
            old_nums = set(json.loads(matched.get("key_numbers_json") or "[]"))
        except (TypeError, json.JSONDecodeError):
            old_nums = set()
        new_nums = _extract_numbers(f"{item.title} {item.summary_text}")
        has_new_numbers = bool(new_nums - old_nums)

        old_markers = {
            m.lower()
            for m in _UPDATE_MARKER_RE.findall(str(matched.get("title") or ""))
        }
        new_markers = {m.lower() for m in _UPDATE_MARKER_RE.findall(item.title)}
        has_new_markers = bool(new_markers - old_markers)

        if same_url:
            old_hash = matched.get("summary_hash")
            new_hash = _summary_hash(item.summary_text)
            summary_changed = bool(old_hash and new_hash and new_hash != old_hash)
            is_genuine_update = (summary_changed and has_new_numbers) or has_new_markers
        else:
            is_genuine_update = has_new_numbers or has_new_markers

        if is_genuine_update:
            updated = item.model_copy(update={"is_update": True})
            kept.append(updated)
    return kept
