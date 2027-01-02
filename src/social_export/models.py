"""Models, grouping, caption writing, and partial-export helpers for social exports."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

from src.schemas import (
    BeatTiming,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)
from src.social_common import (
    DEFAULT_SOCIAL_EXPORT_WORKERS,
    SocialExportReport,
    StoryPostExport,
    StoryShortExport,
    _CAPTION_STOPWORDS,
    _POST_H,
    _POST_W,
    _SHORTS_LEAD_DELAY_SEC,
    _SHORTS_MAX_SEC,
    _SHORTS_OUTRO_SEC,
    _TAG_TOKEN_RE,
    _URL_RE,
    _build_story_hashtags,
    _ensure_sentence,
    _parse_story_ids,
    _write_story_caption,
)

__all__ = [
    "DEFAULT_SOCIAL_EXPORT_WORKERS",
    "SocialExportReport",
    "StoryPostExport",
    "StoryShortExport",
    "_CAPTION_STOPWORDS",
    "_POST_H",
    "_POST_W",
    "_SHORTS_LEAD_DELAY_SEC",
    "_SHORTS_MAX_SEC",
    "_SHORTS_OUTRO_SEC",
    "_TAG_TOKEN_RE",
    "_URL_RE",
    "_build_story_hashtags",
    "_cover_photo_key",
    "_ensure_sentence",
    "_merge_social_report",
    "_parse_story_ids",
    "_select_reel_cover_beat",
    "_write_story_caption",
    "extract_story_groups",
]


def extract_story_groups(
    script: EpisodeScript,
) -> list[tuple[StorySourceRef, list[ScriptBeat]]]:
    """Group non-intro/outro beats by ``story_id`` preserving episode order."""
    refs = {ref.story_id: ref for ref in script.stories_used}
    grouped: dict[str, list[ScriptBeat]] = {}
    order: list[str] = []

    for beat in script.beats:
        if not beat.story_id or beat.section in {"intro", "outro"}:
            continue
        if beat.story_id not in grouped:
            grouped[beat.story_id] = []
            order.append(beat.story_id)
        grouped[beat.story_id].append(beat)

    pairs: list[tuple[StorySourceRef, list[ScriptBeat]]] = []
    for sid in order:
        beats = grouped[sid]
        ref = refs.get(sid)
        if ref is None:
            first = beats[0]
            url_val = first.source_url or "https://example.com"
            ref = StorySourceRef(
                story_id=sid,
                title=first.chapter_title or first.on_screen_text,
                source_name=first.on_screen_source.replace("Source:", "").strip()
                or "NAFO",
                url=url_val,  # type: ignore[arg-type]
            )
        pairs.append((ref, beats))
    return pairs


def _cover_photo_key(asset: Optional[VisualAsset]) -> Optional[str]:
    """Return a canonical dedup key for a real cover photo, else ``None``."""
    if (
        asset is None
        or asset.provider == "local_card"
        or not (asset.local_path or "").strip()
    ):
        return None
    p = Path(asset.local_path)
    if not p.is_file():
        return None
    if asset.catalog_asset_id is not None:
        return f"cat:{asset.catalog_asset_id}"
    return f"path:{p.resolve().as_posix().lower()}"


def _select_reel_cover_beat(
    beats: list[ScriptBeat],
    timing_by_id: dict[str, BeatTiming],
    reserved_cover_keys: set[str],
) -> tuple[Optional[ScriptBeat], Optional[str], bool, Optional[str]]:
    """Select a unique non-card cover photo for an IG Reel.

    Returns ``(cover_beat, cover_key, promoted, skip_reason)``.
    ``promoted`` is True when a later beat supplies the unique photo because the
    opening beat was a text-only fallback card or duplicated another Reel cover.
    """
    if not beats:
        return None, None, False, "no_beats"
    first_bt = timing_by_id.get(beats[0].beat_id)
    first_key = _cover_photo_key(first_bt.visual_asset if first_bt else None)
    if first_key is not None and first_key not in reserved_cover_keys:
        return beats[0], first_key, False, None

    for beat in beats[1:]:
        bt = timing_by_id.get(beat.beat_id)
        cand_key = _cover_photo_key(bt.visual_asset if bt else None)
        if cand_key is not None and cand_key not in reserved_cover_keys:
            return beat, cand_key, True, None

    reason = (
        "duplicate_photo_cover"
        if first_key is not None and first_key in reserved_cover_keys
        else "missing_photo_cover"
    )
    return None, first_key, False, reason


def _merge_social_report(
    report_path: Path,
    run_date: date,
    order_by_id: dict[str, int],
    new_shorts: list[StoryShortExport],
    new_posts: list[StoryPostExport],
) -> tuple[list[StoryShortExport], list[StoryPostExport]]:
    """Merge partial story exports into an existing ``social_export.json`` report."""
    shorts_by_id: dict[str, StoryShortExport] = {}
    posts_by_id: dict[str, StoryPostExport] = {}
    if report_path.is_file():
        existing = SocialExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        if existing.run_date == run_date:
            shorts_by_id = {s.story_id: s for s in existing.shorts}
            posts_by_id = {p.story_id: p for p in existing.posts}
    for s in new_shorts:
        shorts_by_id[s.story_id] = s
    for p in new_posts:
        posts_by_id[p.story_id] = p

    def _rank(sid: str) -> int:
        return order_by_id.get(sid, 10_000)

    merged_shorts = sorted(shorts_by_id.values(), key=lambda x: _rank(x.story_id))
    merged_posts = sorted(posts_by_id.values(), key=lambda x: _rank(x.story_id))
    return merged_shorts, merged_posts
