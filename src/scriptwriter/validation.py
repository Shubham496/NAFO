"""Hinglish/hook validators, script assembly, and YouTube metadata builder."""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Optional

from src.config_loader import AppConfig
from src.schemas import (
    CardSpec,
    EpisodeScript,
    ScriptBeat,
    StoryItem,
    StorySourceRef,
)
from src.scriptwriter.models import (
    _DEVANAGARI_RE,
    _HINGLISH_FUNCTION_WORDS,
    _INTRO_PREVIEW_RE,
    _LlmEpisodeDraft,
    _WORD_TOKEN_RE,
    EpisodeMetadata,
)
from src.scriptwriter.prompts import normalize_pronunciation

logger = logging.getLogger(__name__)


def is_numeric_stat_value(value: Optional[str]) -> bool:
    """Return True only when ``stat_value`` contains a real numeric figure."""
    if not value or not value.strip():
        return False
    return bool(re.search(r"\d", value))


def check_reel_hook_words(text: str, *, max_words: int = 10) -> Optional[str]:
    """Return an error message if a Reel opening hook is empty or too long."""
    words = [w for w in text.strip().split() if w]
    if not words:
        return "Reel hook must not be empty."
    if len(words) > max_words:
        return f"Reel hook has {len(words)} words (max {max_words}): {text!r}"
    return None


def check_hinglish_narration(text: str) -> Optional[str]:
    """Return an error message if ``text`` is not Roman-script Hinglish."""
    cleaned = text.strip()
    if not cleaned:
        return "narration is empty"
    if _DEVANAGARI_RE.search(cleaned):
        return (
            "narration contains Devanagari characters; "
            "use Roman-script Hinglish only"
        )
    tokens = {tok.lower() for tok in _WORD_TOKEN_RE.findall(cleaned)}
    if not tokens & _HINGLISH_FUNCTION_WORDS:
        return (
            "narration appears purely English (missing common Hindi function "
            "words such as hai, ke, ki, ka, ne, par, aur, se, mein)"
        )
    return None


def validate_hinglish_narration(text: str, *, label: str = "narration") -> None:
    """Reject Devanagari or purely English narration in Hinglish mode."""
    err = check_hinglish_narration(text)
    if err is not None:
        raise ValueError(f"{label} failed Hinglish validation: {err}")


def _sanitize_intro_welcome(raw_intro: str, cfg: AppConfig) -> str:
    """Keep intro narration strictly a short welcome without topic previews."""
    cleaned = " ".join(raw_intro.split()).strip()
    channel = cfg.channel.channel
    fallback = (
        f"Namaskar, {channel.brand_badge} mein aapka swagat hai."
        if cfg.channel.audio.language_mode == "hinglish_audio_en_text"
        else f"Welcome to {channel.name}."
    )
    if not cleaned:
        return fallback
    if _INTRO_PREVIEW_RE.search(cleaned) or len(cleaned.split()) > 12:
        # Force welcome-only fallback if Gemini sneaks in a topic preview or long intro.
        return fallback
    return cleaned


def assemble_episode_script(
    draft: _LlmEpisodeDraft,
    stories: list[StoryItem],
    run_date: date,
    cfg: AppConfig,
) -> EpisodeScript:
    """Convert an LLM draft into a validated, source-locked ``EpisodeScript``."""
    story_by_id = {story.id: story for story in stories}
    channel = cfg.channel.channel
    pron = cfg.pronunciation

    used_refs: list[StorySourceRef] = []
    seen_story_ids: set[str] = set()
    beats: list[ScriptBeat] = []

    is_hinglish = cfg.channel.audio.language_mode == "hinglish_audio_en_text"

    def _next_beat_id() -> str:
        return f"beat_{len(beats):02d}"

    if not cfg.channel.video.skip_intro_card:
        intro_spoken = _sanitize_intro_welcome(draft.intro_narration, cfg)
        if is_hinglish:
            validate_hinglish_narration(intro_spoken, label="Intro beat")
        intro_screen = draft.intro_on_screen.strip() or channel.name
        intro_source = f"{channel.name} | Verified Sources"
        beats.append(
            ScriptBeat(
                beat_id=_next_beat_id(),
                section="intro",
                chapter_title=f"Welcome to {channel.brand_badge}",
                category=channel.brand_badge,
                narration=intro_spoken,
                tts_text=normalize_pronunciation(intro_spoken, pron),
                caption_text=intro_spoken,
                on_screen_headline=intro_screen,
                visual_type="chapter_card",
                card=CardSpec(
                    headline=intro_screen,
                    source_label=intro_source,
                ),
                on_screen_source=intro_source,
                motion="static",
            )
        )

    for story_draft in draft.stories:
        story = story_by_id.get(story_draft.story_id)
        if story is None:
            raise ValueError(
                f"LLM draft referenced unknown story_id {story_draft.story_id!r}"
            )
        if story.id not in seen_story_ids:
            seen_story_ids.add(story.id)
            used_refs.append(
                StorySourceRef(
                    story_id=story.id,
                    title=story.title,
                    source_name=story.source_name,
                    url=story.url,
                )
            )

        for idx, beat_draft in enumerate(story_draft.beats):
            section = (
                "context" if beat_draft.section == "context" and idx > 0 else "story"
            )
            beat_visual_type = (
                # First beat of every story opens on a stock photo, never a title card.
                "stock_photo"
                if idx == 0
                and beat_draft.visual_type in {"headline_card", "chapter_card"}
                else beat_draft.visual_type
            )
            beat_narration = beat_draft.narration.strip()
            if is_hinglish:
                validate_hinglish_narration(
                    beat_narration,
                    label=f"Story {story.id!r} beat {idx + 1}",
                )
            beat_screen = beat_draft.on_screen_text.strip()
            beat_source = f"Source: {story.source_name}"
            stat_val = beat_draft.stat_value.strip() if beat_draft.stat_value else None
            stat_lbl = beat_draft.stat_label.strip() if beat_draft.stat_label else None
            stat_nt = beat_draft.stat_note.strip() if beat_draft.stat_note else None
            if beat_visual_type == "stat_card" and not is_numeric_stat_value(stat_val):
                # Downgrade non-numeric stat cards so hero-number layout never misfires.
                beat_visual_type = "headline_card"
                stat_val = None
                stat_lbl = None
            is_photo = beat_visual_type == "stock_photo"
            stock_query: Optional[str] = None
            if is_photo:
                stock_query = beat_draft.visual_query.strip()
                if not stock_query:
                    stock_query = (
                        story_draft.chapter_title.strip() or story.title.strip()
                    )
                    logger.warning(
                        "Story %r beat %d had blank visual_query; "
                        "falling back to %r.",
                        story.id,
                        idx + 1,
                        stock_query,
                    )
            beats.append(
                ScriptBeat(
                    beat_id=_next_beat_id(),
                    story_id=story.id,
                    section=section,
                    chapter_title=story_draft.chapter_title.strip(),
                    category=story_draft.category.strip(),
                    narration=beat_narration,
                    tts_text=normalize_pronunciation(beat_narration, pron),
                    caption_text=beat_narration,
                    english_text=(
                        beat_draft.english_text.strip()
                        if beat_draft.english_text and beat_draft.english_text.strip()
                        else None
                    ),
                    on_screen_headline=beat_screen,
                    visual_type=beat_visual_type,
                    stock_query=stock_query,
                    card=(
                        None
                        if is_photo
                        else CardSpec(
                            headline=beat_screen or story_draft.chapter_title.strip(),
                            stat_value=stat_val,
                            stat_label=stat_lbl,
                            stat_note=stat_nt,
                            source_label=beat_source,
                        )
                    ),
                    stat_value=stat_val if is_photo else None,
                    stat_label=stat_lbl if is_photo else None,
                    stat_note=stat_nt if is_photo else None,
                    on_screen_source=beat_source,
                    source_url=story.url,
                    motion=beat_draft.motion,
                )
            )

    outro_spoken = draft.outro_narration.strip()
    if is_hinglish:
        validate_hinglish_narration(outro_spoken, label="Outro beat")
    outro_screen = draft.outro_on_screen.strip()
    if not outro_screen:
        outro_screen = f"Subscribe to {channel.name}"
        logger.warning(
            "Outro beat had blank outro_on_screen; falling back to %r.",
            outro_screen,
        )
    outro_source = "Verified Sources Listed in Description"
    beats.append(
        ScriptBeat(
            beat_id=_next_beat_id(),
            section="outro",
            chapter_title="Outro & Sources",
            category=channel.brand_badge,
            narration=outro_spoken,
            tts_text=normalize_pronunciation(outro_spoken, pron),
            caption_text=outro_spoken,
            on_screen_headline=outro_screen,
            visual_type="chapter_card",
            card=CardSpec(headline=outro_screen, source_label=outro_source),
            on_screen_source=outro_source,
            motion="static",
        )
    )

    if not used_refs:
        raise ValueError("Generated script did not cover any verified stories")

    return EpisodeScript(
        run_date=run_date,
        approved=False,
        style_preset=cfg.channel.video.style_preset,
        language_mode=cfg.channel.audio.language_mode,
        voice=cfg.channel.audio.active_voice,
        episode_title=draft.episode_title.strip(),
        stories_used=used_refs,
        beats=beats,
    )


def build_episode_metadata(
    draft: _LlmEpisodeDraft,
    script: EpisodeScript,
    cfg: AppConfig,
) -> EpisodeMetadata:
    """Build YouTube ``metadata.json`` with source credits, chapters, and CTA."""
    channel = cfg.channel.channel
    date_label = script.run_date.strftime("%b %d, %Y")
    base_title = draft.episode_title.strip()
    if channel.brand_badge not in base_title:
        full_title = f"{channel.brand_badge}: {base_title} | {date_label}"
    else:
        full_title = f"{base_title} | {date_label}"
    if len(full_title) > 100:
        # Respect YouTube Data API's 100-character title hard limit.
        full_title = full_title[:97].rstrip() + "..."

    cta = (
        f"Subscribe to {channel.name} for daily verified briefings at "
        f"{channel.publish_time} IST."
    )

    chapters: list[dict[str, str]] = [{"time": "00:00:00", "title": "Intro"}]
    seen_chapters: set[str] = set()
    est_sec = 4
    for beat in script.beats:
        if beat.section in {"story", "context"} and beat.chapter_title:
            if beat.chapter_title not in seen_chapters:
                seen_chapters.add(beat.chapter_title)
                hh, rem = divmod(est_sec, 3600)
                mm, ss = divmod(rem, 60)
                chapters.append(
                    {
                        "time": f"{hh:02d}:{mm:02d}:{ss:02d}",
                        "title": beat.chapter_title,
                    }
                )
            est_sec += 5
    hh, rem = divmod(est_sec, 3600)
    mm, ss = divmod(rem, 60)
    chapters.append({"time": f"{hh:02d}:{mm:02d}:{ss:02d}", "title": "Outro & Sources"})

    hashtags = [
        f"#{channel.brand_badge}",
        "#NewsAndFactsOnly",
        "#DailyBriefing",
        "#VerifiedNews",
    ]
    tags = list(dict.fromkeys(t.strip() for t in draft.tags if t.strip()))

    chapters_block = "\n".join(f"{c['time']} {c['title']}" for c in chapters)
    sources_block = "\n".join(
        f"- {ref.title} (Source: {ref.source_name}): {ref.url}"
        for ref in script.stories_used
    )
    description = (
        f"{draft.youtube_description.strip()}\n\n"
        f"{cta}\n\n"
        f"Chapters:\n{chapters_block}\n\n"
        f"Verified Sources:\n{sources_block}\n\n"
        f"{' '.join(hashtags)}"
    )

    return EpisodeMetadata(
        title=full_title,
        description=description,
        chapters=chapters,
        tags=tags,
        hashtags=hashtags,
        cta=cta,
        language_mode=script.language_mode,
        privacy_status="private",
    )
