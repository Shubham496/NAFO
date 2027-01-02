"""Shared zero-video social export schemas, story-ID parsing, and IG captions.

Kept intentionally free of ``tts``, ``assembler``, ``scriptwriter``, ``reels``,
and ``carousels`` imports so standalone video Reels and 4:5 carousel pipelines
can evolve independently after ``stories.json``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import ScriptBeat, StorySourceRef

_POST_W = 1080
_POST_H = 1350
# Leave 1s safety margin under the 60s YouTube Shorts limit for AAC padding.
_SHORTS_MAX_SEC = 59.0
_SHORTS_LEAD_DELAY_SEC = 0.5
_SHORTS_OUTRO_SEC = 1.8
DEFAULT_SOCIAL_EXPORT_WORKERS = 2


class StoryShortExport(BaseModel):
    """Exported 9:16 Reels/Shorts bundle for a single news story."""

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
    """Legacy combined manifest written to ``social/social_export.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    social_dir: str
    shorts: list[StoryShortExport] = Field(default_factory=list)
    posts: list[StoryPostExport] = Field(default_factory=list)


class ReelsExportReport(BaseModel):
    """Standalone Reels export manifest written to ``social/reels_export.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    reels_dir: str
    source_stories_path: Optional[str] = None
    shorts: list[StoryShortExport] = Field(default_factory=list)


class CarouselsExportReport(BaseModel):
    """Standalone carousels manifest written to ``social/carousels_export.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    posts_dir: str
    source_stories_path: Optional[str] = None
    posts: list[StoryPostExport] = Field(default_factory=list)


_CAPTION_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "also",
        "amid",
        "attaches",
        "been",
        "bill",
        "case",
        "cases",
        "check",
        "could",
        "days",
        "does",
        "forms",
        "from",
        "gets",
        "govt",
        "government",
        "have",
        "hits",
        "india",
        "indian",
        "indianews",
        "instagrampost",
        "into",
        "issues",
        "just",
        "latest",
        "makes",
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
        "sets",
        "short",
        "shorts",
        "state",
        "takes",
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
_CAT_SPLIT_RE = re.compile(r"[/&|,]+")
_GENERIC_CATEGORIES = frozenset({"general", "news", "other"})
_IGNORED_FORMAT_TAGS = frozenset(
    {"shorts", "short", "instagrampost", "newscarousel", "news", "reels", "carousel"}
)


def _ensure_sentence(text: str) -> str:
    """Trim whitespace, strip raw URLs, and ensure readable end punctuation."""
    cleaned = _URL_RE.sub("", text).strip()
    if not cleaned:
        return ""
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def build_plain_hashtags(
    title: str,
    category: Optional[str] = None,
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

    for match in _TAG_TOKEN_RE.findall(title):
        low = match.lower()
        if low in _CAPTION_STOPWORDS:
            continue
        _add(low)
        if len(tags) >= max(0, max_tags - 2):
            break

    if category and len(tags) < max(0, max_tags - 1):
        for piece in _CAT_SPLIT_RE.split(category):
            cand = piece.strip().lower()
            if not cand or cand in _GENERIC_CATEGORIES or cand in _CAPTION_STOPWORDS:
                continue
            _add(cand)
            if len(tags) >= max(0, max_tags - 1):
                break

    # Drop generic format/YouTube tags such as #Shorts, #InstagramPost, #NewsCarousel.
    for part in format_label.replace("#", " ").split():
        low = re.sub(r"[^a-z0-9]", "", part.lower())
        if low and low not in _IGNORED_FORMAT_TAGS:
            _add(low)

    for anchor in ("nafo", "indianews"):
        if len(tags) < max_tags:
            _add(anchor)
    return tags[:max_tags]


def _build_story_hashtags(
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str = "",
    max_tags: int = 5,
) -> list[str]:
    """Build IG hashtags from a ``StorySourceRef`` and its associated beats."""
    category = next((b.category for b in beats if b.category), None)
    return build_plain_hashtags(
        ref.title,
        category,
        format_label=format_label,
        max_tags=max_tags,
    )


def write_plain_story_caption(
    path: Path,
    *,
    title: str,
    summary_lines: Iterable[str],
    source_name: str,
    category: Optional[str] = None,
    format_label: str = "",
    max_sentences: int = 3,
    max_hashtags: int = 5,
) -> Path:
    """Write a clean IG caption: hook, short narrative, source name, topic hashtags.

    Excludes raw URLs, bullet spam, and YouTube-only tags such as ``#Shorts``.
    """
    sentences: list[str] = []
    seen_norm: set[str] = set()
    title_norm = re.sub(r"\W+", " ", title.lower()).strip()

    for raw in summary_lines:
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
    clean_source = source_name.strip() or "Verified Reports"
    hashtags = " ".join(
        build_plain_hashtags(
            title,
            category,
            format_label=format_label,
            max_tags=max_hashtags,
        )
    )

    blocks = [title.strip()]
    if summary:
        blocks.append(summary)
    blocks.append(f"Source: {clean_source}")
    if hashtags:
        blocks.append(hashtags)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(blocks).strip() + "\n", encoding="utf-8")
    return path


def _write_story_caption(
    path: Path,
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str = "",
    max_sentences: int = 3,
    max_hashtags: int = 5,
) -> Path:
    """Write a clean IG caption from a ``StorySourceRef`` and its ``ScriptBeat``s."""
    summary_lines = ((b.english_text or b.on_screen_text or "").strip() for b in beats)
    category = next((b.category for b in beats if b.category), None)
    return write_plain_story_caption(
        path,
        title=ref.title,
        summary_lines=summary_lines,
        source_name=ref.source_name,
        category=category,
        format_label=format_label,
        max_sentences=max_sentences,
        max_hashtags=max_hashtags,
    )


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


def merge_post_exports(
    report_path: Path,
    run_date: date,
    order_by_id: dict[str, int],
    new_posts: list[StoryPostExport],
) -> list[StoryPostExport]:
    """Merge partial carousel exports into an existing ``carousels_export.json``."""
    posts_by_id: dict[str, StoryPostExport] = {}
    if report_path.is_file():
        existing = CarouselsExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        if existing.run_date == run_date:
            posts_by_id = {p.story_id: p for p in existing.posts}
    for post in new_posts:
        posts_by_id[post.story_id] = post
    return sorted(
        posts_by_id.values(), key=lambda item: order_by_id.get(item.story_id, 10_000)
    )


def merge_short_exports(
    report_path: Path,
    run_date: date,
    order_by_id: dict[str, int],
    new_shorts: list[StoryShortExport],
) -> list[StoryShortExport]:
    """Merge partial Reel exports into an existing ``reels_export.json``."""
    shorts_by_id: dict[str, StoryShortExport] = {}
    if report_path.is_file():
        existing = ReelsExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        if existing.run_date == run_date:
            shorts_by_id = {s.story_id: s for s in existing.shorts}
    for short in new_shorts:
        shorts_by_id[short.story_id] = short
    return sorted(
        shorts_by_id.values(), key=lambda item: order_by_id.get(item.story_id, 10_000)
    )
