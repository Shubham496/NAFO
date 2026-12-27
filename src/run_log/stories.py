"""Published-story dedup tracking and attribution queries for ``RunLogDB``."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from src.run_log.schema import _utc_now_iso


class _StoriesAndQueriesMixin:
    """Mixin adding ``published_stories`` and media/credit queries."""

    _conn: sqlite3.Connection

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
