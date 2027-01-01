"""Models, grouping, caption writing, and partial-export helpers for social exports."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import EpisodeScript, ScriptBeat, StorySourceRef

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


def _write_story_caption(
    path: Path,
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str,
) -> Path:
    """Write a source-attributed social caption file with up to 4 key bullets."""
    points = []
    for beat in beats:
        txt = (beat.on_screen_text or "").strip()
        if txt and txt not in points:
            points.append(txt)
    bullets = "\n".join(f"• {pt}" for pt in points[:4])
    lines = [
        f"{ref.title}",
        "",
        bullets,
        "",
        f"Source ({ref.source_name}): {ref.url}",
        "",
        f"#NAFO #NewsAndFactsOnly #IndiaNews #{format_label}",
    ]
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    return path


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
