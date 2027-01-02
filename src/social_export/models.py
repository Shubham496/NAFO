"""Models, grouping, caption writing, and partial-export helpers for social exports."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import (
    BeatTiming,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)

_POST_W = 1080
_POST_H = 1350
# Leave 1s safety margin under the 60s YouTube Shorts limit for AAC padding.
_SHORTS_MAX_SEC = 59.0
_SHORTS_LEAD_DELAY_SEC = 0.5
_SHORTS_OUTRO_SEC = 1.8
DEFAULT_SOCIAL_EXPORT_WORKERS = 2


class StoryShortExport(BaseModel):
    """Exported 9:16 Reels/Shorts bundle for a single episode story."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    output_dir: str
    video_path: str
    captions_path: str
    caption_text_path: str
    duration_sec: float = Field(gt=0.0)


class StoryPostExport(BaseModel):
    """Exported 1080x1350 (4:5) Instagram carousel slides for a single story."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    output_dir: str
    slide_paths: list[str] = Field(min_length=1)
    caption_text_path: str


class SocialExportReport(BaseModel):
    """Aggregated social export manifest written to ``social/social_export.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    social_dir: str
    shorts: list[StoryShortExport] = Field(default_factory=list)
    posts: list[StoryPostExport] = Field(default_factory=list)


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


_CAPTION_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "also",
        "amid",
        "been",
        "bill",
        "case",
        "cases",
        "check",
        "could",
        "days",
        "from",
        "govt",
        "government",
        "have",
        "india",
        "indian",
        "indianews",
        "instagrampost",
        "into",
        "just",
        "latest",
        "more",
        "nafo",
        "news",
        "newsandfactsonly",
        "newscarousel",
        "over",
        "plan",
        "reels",
        "report",
        "reports",
        "says",
        "short",
        "shorts",
        "state",
        "that",
        "their",
        "this",
        "today",
        "under",
        "update",
        "updates",
        "week",
        "what",
        "when",
        "will",
        "with",
        "would",
        "year",
        "your",
    }
)
_TAG_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{3,}")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _ensure_sentence(text: str) -> str:
    """Trim whitespace and ensure a readable sentence-ending punctuation mark."""
    cleaned = _URL_RE.sub("", text).strip()
    if not cleaned:
        return ""
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def _build_story_hashtags(
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str = "",
    max_tags: int = 5,
) -> list[str]:
    """Build up to ``max_tags`` lowercase, topic-specific IG hashtags (no #Shorts)."""
    tags: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        token = re.sub(r"[^a-z0-9]", "", raw.lower())
        if not token or token in seen or token in {"shorts", "short"}:
            return
        seen.add(token)
        tags.append(f"#{token}")

    for match in _TAG_TOKEN_RE.findall(ref.title):
        low = match.lower()
        if low in _CAPTION_STOPWORDS:
            continue
        _add(low)
        if len(tags) >= max(0, max_tags - 2):
            break

    category = next((b.category for b in beats if b.category), None)
    if (
        category
        and category.strip().lower() not in {"general", "news", "other"}
        and len(tags) < max(0, max_tags - 1)
    ):
        _add(category)

    # Drop generic format/YouTube tags such as #Shorts, #InstagramPost, #NewsCarousel.
    ignored_fmt = {"shorts", "short", "instagrampost", "newscarousel", "news"}
    for part in format_label.replace("#", " ").split():
        low = re.sub(r"[^a-z0-9]", "", part.lower())
        if low and low not in ignored_fmt and low not in {"reels", "carousel"}:
            _add(low)

    for anchor in ("nafo", "indianews"):
        if len(tags) < max_tags:
            _add(anchor)
    return tags[:max_tags]


def _write_story_caption(
    path: Path,
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str = "",
    max_sentences: int = 3,
    max_hashtags: int = 5,
) -> Path:
    """Write a clean IG caption: hook, short narrative, source name, topic hashtags.

    Excludes raw URLs, bullet spam, and YouTube-only tags such as ``#Shorts``.
    """
    sentences: list[str] = []
    seen_norm: set[str] = set()
    title_norm = re.sub(r"\W+", " ", ref.title.lower()).strip()

    for beat in beats:
        raw = (beat.english_text or beat.on_screen_text or "").strip()
        sentence = _ensure_sentence(raw)
        if not sentence:
            continue
        norm = re.sub(r"\W+", " ", sentence.lower()).strip()
        if not norm or norm == title_norm or norm in seen_norm:
            continue
        seen_norm.add(norm)
        sentences.append(sentence)
        if len(sentences) >= max_sentences:
            break

    summary = " ".join(sentences)
    source_name = ref.source_name.strip() or "Verified Reports"
    hashtags = " ".join(
        _build_story_hashtags(
            ref, beats, format_label=format_label, max_tags=max_hashtags
        )
    )

    blocks = [ref.title.strip()]
    if summary:
        blocks.append(summary)
    blocks.append(f"Source: {source_name}")
    if hashtags:
        blocks.append(hashtags)

    path.write_text("\n\n".join(blocks).strip() + "\n", encoding="utf-8")
    return path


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


def _parse_story_ids(raw_values: Optional[Iterable[str]]) -> Optional[list[str]]:
    """Flatten repeatable/comma-separated ``--story-ids`` values preserving order."""
    if raw_values is None:
        return None
    ids: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        for part in str(raw).split(","):
            sid = part.strip()
            if sid and sid not in seen:
                seen.add(sid)
                ids.append(sid)
    if not ids:
        raise ValueError("story_ids must contain at least one non-empty story ID")
    return ids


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
