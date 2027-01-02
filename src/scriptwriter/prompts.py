"""Pronunciation normalization, story selection, and prompt builders."""

from __future__ import annotations

import json
import re
from typing import Literal, Optional

from src.config_loader import AppConfig, PronunciationConfig
from src.schemas import (
    StoriesBundle,
    StoryItem,
)
from src.scriptwriter.models import _CARD_BLOCK_RE


def normalize_pronunciation(
    text: str,
    pronunciation: PronunciationConfig,
) -> str:
    """Replace acronyms and proper nouns using ``config/pronunciation.json``.

    Uses boundary-aware matching so acronyms like ``AI`` or ``Cr`` are expanded
    without altering substrings inside unrelated words.
    """
    normalized = " ".join(text.split())
    if not normalized or not pronunciation.exact_replacements:
        return normalized

    # Sort longest terms first to prevent partial prefix collisions.
    items = sorted(
        pronunciation.exact_replacements.items(),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
    for term, spoken in items:
        escaped = re.escape(term.strip())
        # Use ASCII alphanumeric lookarounds instead of \b so acronyms with punctuation
        # (e.g. "U.S.", "Rs.") still replace cleanly without hitting mid-word chars.
        pattern = re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])")
        normalized = pattern.sub(spoken.strip(), normalized)
    return _CARD_BLOCK_RE.sub(" ", normalized).strip()


def select_stories_for_episode(
    bundle: StoriesBundle,
    count: int,
) -> list[StoryItem]:
    """Select top ``count`` stories, balancing categories before filling."""
    if count <= 0 or not bundle.stories:
        return []
    if len(bundle.stories) <= count:
        return list(bundle.stories)

    selected: list[StoryItem] = []
    seen_ids: set[str] = set()
    seen_categories: set[str] = set()

    # First pass: take highest-ranked representative per category.
    for story in bundle.stories:
        cat = story.category.lower()
        if cat not in seen_categories:
            selected.append(story)
            seen_ids.add(story.id)
            seen_categories.add(cat)
            if len(selected) == count:
                return selected

    # Second pass: fill remaining slots in rank order.
    for story in bundle.stories:
        if story.id not in seen_ids:
            selected.append(story)
            seen_ids.add(story.id)
            if len(selected) == count:
                break
    return selected


def _beat_pacing_guide(cfg: AppConfig) -> tuple[int, int, str]:
    """Derive per-beat word bounds and prompt guidance from ``config/channel.yaml``."""
    video = cfg.channel.video
    # Measured Puck Hinglish speaking rate is ~195-198 wpm (~3.25 words/sec).
    wps = 3.25
    min_words = max(6, int(round(video.beat_min_sec * wps)))
    max_words = max(min_words + 2, int(round(video.beat_max_sec * wps)))
    guide = (
        f"{min_words}-{max_words} words "
        f"(~{video.beat_min_sec:g}-{video.beat_max_sec:g}s spoken)"
    )
    return min_words, max_words, guide


def build_scriptwriter_prompt(
    stories: list[StoryItem],
    cfg: AppConfig,
    *,
    mode: Optional[Literal["production", "test"]] = None,
) -> str:
    """Build a strict fact-grounding prompt from selected ``stories.json`` items."""
    channel = cfg.channel.channel
    scripting = cfg.channel.scripting
    active_mode = mode or channel.default_run_mode
    _min_words, _max_words, words_guide = _beat_pacing_guide(cfg)
    if active_mode == "test":
        min_beats = scripting.test_min_beats_per_story
        max_beats = scripting.test_max_beats_per_story
        target_mins = scripting.test_target_duration_minutes
        dur_note = "short test run (~1.2-1.5 min total)"
    else:
        min_beats = scripting.min_beats_per_story
        max_beats = scripting.max_beats_per_story
        target_mins = scripting.target_duration_minutes
        target_words_min = int(round(target_mins * 180))
        target_words_max = int(round(target_mins * 210))
        dur_note = (
            f"full production briefing (~{target_mins:.1f} min, "
            f"8-10 min target; ~{target_words_min}-{target_words_max} total words "
            "at ~195 wpm)"
        )

    language_mode = cfg.channel.audio.language_mode
    if language_mode == "hinglish_audio_en_text":
        narration_rule = (
            "MANDATORY LANGUAGE MODE (hinglish_audio_en_text): Write "
            "`intro_narration`, every beat's `narration`, and `outro_narration` "
            "in natural everyday spoken Hinglish using ROMAN (Latin) script "
            "ONLY — NEVER use Devanagari script and NEVER write purely English "
            "sentences. Use conversational Hindi grammar and sentence flow, "
            "while keeping numbers, names, organizations, and technical terms "
            f"in English (no formal Sanskritized shuddh Hindi). Keep each beat "
            f"tight ({words_guide}). Keep "
            "`on_screen_text`, `english_text`, `chapter_title`, `category`, "
            "`stat_value`, `stat_label`, `visual_query`, `episode_title`, "
            "`youtube_description`, and `tags` in crisp English. Populate "
            "`english_text` on every beat as a complete-sentence English "
            "translation of that beat's spoken Hinglish `narration`.\n"
            "FEW-SHOT HINGLISH EXAMPLES:\n"
            '- "Aaj RBI ne repo rate ko 6.5 percent par unchanged rakha hai, '
            'aur market ne positive react kiya."\n'
            '- "ISRO ne naye satellite launch ki tayyari poori kar li hai, '
            'jisse rural internet boost hoga."\n'
            '- "India aur EU ke beech naye trade deal par sign ho gaya hai, '
            'jo 25% global GDP cover karta hai."\n'
            "Use short, conversational sentences and vary transitions across "
            "stories (never repeat the same opening bridge)."
        )
        intro_example = f"'Namaskar, {channel.brand_badge} mein aapka swagat hai.'"
    else:
        narration_rule = (
            "LANGUAGE MODE (en_audio_en_text): Write spoken narration and all "
            "on-screen text in crisp broadcast English."
        )
        intro_example = f"'Welcome to {channel.name}.'"

    stories_payload = [
        {
            "story_id": story.id,
            "title": story.title,
            "source_name": story.source_name,
            "category": story.category,
            "published_at": story.published_at.isoformat(),
            "summary_text": story.summary_text,
        }
        for story in stories
    ]

    serialized = json.dumps(stories_payload, ensure_ascii=False, indent=2)
    return (
        f"You are the senior news scriptwriter for '{channel.name}' "
        f"(badge: '{channel.brand_badge}', niche: '{channel.niche}').\n"
        f"{narration_rule}\n\n"
        "STRICT RULES:\n"
        "1. Fact-Grounding: Only state facts, numbers, dates, names, and quotes "
        "present in the JSON stories below. Never invent or extrapolate claims.\n"
        "2. Cover EVERY provided `story_id` once in order, using "
        f"{min_beats}-{max_beats} beats per story (each beat {words_guide}; "
        f"aiming for {dur_note}).\n"
        "3. Standalone Reel-Ready Story Shape: Each story must make sense on "
        "its own (25-40s if exported as a standalone Reel) using this arc: "
        "Hook (consequence or question, at most 10 words, no intro/greeting) "
        "-> What happened -> Why it matters -> Takeaway -> Source. "
        "Put the opening hook headline on the first beat's `on_screen_text` "
        "(strictly <= 10 words, grounded in the source article). Lead the hook "
        "with concrete human/safety/wallet/civic stakes or a vivid verified fact "
        "(avoid dry procedural jargon or clickbait). Only add a "
        "comment or share prompt at the end when a genuine question fits.\n"
        "4. Visual Pacing & Story Image Switching: The FIRST beat of EVERY story "
        "(section='story') MUST use `visual_type='stock_photo'` so each story "
        "opens immediately on a real photo with its lower-third headline (NEVER "
        "open a story with `headline_card` or `chapter_card`). Prefer `stock_photo` "
        "for subsequent context beats too; reserve full-screen `stat_card` strictly "
        "for numeric hero callouts (and avoid plain text-only `headline_card` or "
        "`quote_card` beats unless no photo fits). Whenever a "
        "story has multiple `stock_photo` beats, EVERY beat MUST switch to a "
        "different, distinct `visual_query` showing another relevant angle/scene "
        "of that story (never repeat the same `visual_query` inside a story). "
        "`visual_query` must describe concrete, story-authentic stock scenes with "
        "accurate structure/type (e.g., 'concrete highway viaduct bridge' rather "
        "than generic 'bridge', 'dense forest wildlife trees' rather than generic "
        "'office building' for wildlife/rural stories, 'indian courtroom gavel' "
        "for court bail, with no people names/celebrities, and never write "
        "meta-exclusion phrases like 'no celebrity news'). For Indian stories, "
        "localize `visual_query` to Indian landmarks and scenes (e.g., "
        "'New Delhi Parliament', 'Mumbai skyline', 'Indian metro', "
        "'Supreme Court of India') instead of generic prompts like "
        "'government office building' or 'voting ballot box'.\n"
        "5. On `stat_card` beats, provide both `stat_value` and `stat_label`, "
        "and `stat_value` MUST include its unit or context (e.g., '17 Years', "
        "'Age 23', '3,270 Reports', '2% GDP')—never a bare number alone.\n"
        "6. Welcome-Only Intro (No Topic Preview): Keep `intro_narration` to "
        f"a brief 1-sentence channel welcome greeting ONLY (e.g., {intro_example}). "
        "Do NOT list, summarize, or preview what today's news will cover—jump "
        "straight into Story 1 after the welcome.\n\n"
        f"VERIFIED STORIES INPUT:\n{serialized}"
    )
