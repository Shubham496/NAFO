"""Stage 2: Fact-grounded scriptwriter, pronunciation pass, and metadata builder.

Reads ``output/YYYY-MM-DD/stories.json`` (``StoriesBundle``), generates a
fact-grounded beat-by-beat script via ``google-genai`` structured JSON output
(``gemini-3.5-flash-lite`` default), enforces mandatory ``hinglish_audio_en_text``
narration and verified source URLs per beat, normalizes TTS text via
``config/pronunciation.json``, and writes ``script.json`` + ``metadata.json``
with ``approved=False`` pending human review.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, PronunciationConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    CardSpec,
    EpisodeScript,
    MotionType,
    NormalizedLanguageMode,
    ScriptBeat,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
    VisualType,
)

_CARD_BLOCK_RE = re.compile(r"\s+")
_META_EXCLUSION_RE = re.compile(
    r"\b(?:no\s+celeb(?:rity|rities)?|no\s+gossip|non[- ]celebrity)\b",
    re.IGNORECASE,
)
# Reject formal preview phrases in welcome-only intros (Roman & Devanagari).
_INTRO_PREVIEW_RE = re.compile(
    r"(?:today'?s\s+news|will\s+cover|we\s+cover|today\s+we|top\s+stories|"
    r"headlines|updates|briefing\s+covers|aaj\s+ki\s+(?:mukhya|badi|top)\s+"
    r"khabr(?:ein|en)|aaj\s+hum|baat\s+karenge|cover\s+karenge|"
    r"charcha\s+karenge|pesh\s+hain|badi\s+updates|आज\s+की\s+मुख्य\s+खबरें|"
    r"ताजा\s+खबरें|आज\s+हम|बात\s+करेंगे|पेश\s+हैं|कवर\s+करेंगे|चर्चा\s+करेंगे|"
    r"बड़ी\s+खबरें|बड़ी\s+अपडेट्स)",
    re.IGNORECASE,
)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_WORD_TOKEN_RE = re.compile(r"[A-Za-z]+")
# Common Hindi grammar markers used to catch purely English narration outputs.
_HINGLISH_FUNCTION_WORDS: frozenset[str] = frozenset(
    {
        "hai",
        "hain",
        "tha",
        "thi",
        "ho",
        "hua",
        "hui",
        "hue",
        "hoga",
        "hogi",
        "honge",
        "ka",
        "ke",
        "ki",
        "ko",
        "ne",
        "par",
        "aur",
        "se",
        "mein",
        "tak",
        "liye",
        "saath",
        "baad",
        "pehle",
        "beech",
        "baare",
        "yeh",
        "woh",
        "jis",
        "jab",
        "kyunki",
        "lekin",
        "bhi",
        "nahi",
        "nahin",
        "kar",
        "kiya",
        "kiye",
        "karke",
        "karne",
        "karenge",
        "karti",
        "karta",
        "karte",
        "raha",
        "rahi",
        "rahe",
        "rakha",
        "gaya",
        "gayi",
        "gaye",
        "diya",
        "liya",
        "aaj",
        "aapka",
        "apne",
        "apna",
        "apni",
        "namaskar",
        "swagat",
        "dhanyavaad",
        "shukriya",
        "khabar",
        "khabrein",
        "naye",
        "nayi",
        "naya",
        "jisse",
        "jisme",
        "waqt",
        "itna",
    }
)


class _LlmBeatDraft(BaseModel):
    """Structured beat emitted by Gemini inside a single story block."""

    section: str = Field(
        description="Beat section: 'story' or 'context'.",
    )
    narration: str = Field(
        description=(
            "Spoken Roman-script Hinglish narration paced to the prompt's "
            "beat word/duration range, strictly grounded in the source story."
        ),
    )
    english_text: Optional[str] = Field(
        default=None,
        description=(
            "Complete-sentence crisp English translation/summary of this "
            "beat's spoken Hinglish narration for on-screen reading strips."
        ),
    )
    on_screen_text: str = Field(
        description="Concise English card/caption headline (<= 14 words).",
    )
    visual_type: VisualType = Field(
        description=(
            "One of: stock_photo, headline_card, chapter_card, "
            "stat_card, quote_card."
        ),
    )
    visual_query: str = Field(
        description=(
            "Descriptive English stock search query (3-6 words, no people "
            "names/celebrities) or concise card title."
        ),
    )
    stat_value: Optional[str] = Field(
        default=None,
        description=(
            "Metric with unit/context if visual_type is stat_card "
            "(e.g. '25% GDP', '17 Years', 'Age 23', '3,270 Reports'). "
            "Never a bare number alone."
        ),
    )
    stat_label: Optional[str] = Field(
        default=None,
        description="Short English metric label if visual_type is stat_card.",
    )
    stat_note: Optional[str] = Field(
        default=None,
        description="Optional short factual note grounded in the article.",
    )
    motion: MotionType = Field(default="zoom_in")


class _LlmStoryScriptDraft(BaseModel):
    """Structured per-story block linking strictly to an existing story_id."""

    story_id: str = Field(
        description="Exact id of one story from the provided stories list.",
    )
    chapter_title: str = Field(
        description="Concise English chapter title (3-7 words).",
    )
    category: str = Field(
        description="Uppercase English category label (e.g. 'TECH · INDIA').",
    )
    beats: list[_LlmBeatDraft] = Field(
        min_length=2,
        max_length=8,
        description="Ordered beats covering this story.",
    )


class _LlmEpisodeDraft(BaseModel):
    """Top-level structured output returned by Gemini for Stage 2."""

    episode_title: str = Field(
        description="Engaging factual English YouTube title (<= 90 chars).",
    )
    intro_narration: str = Field(
        description=(
            "Short 1-sentence Roman-script Hinglish welcome greeting ONLY "
            "(max 10 words, e.g. 'Namaskar, NAFO mein aapka swagat hai.'). "
            "NEVER mention today's stories, topics, or what the video will cover."
        ),
    )
    intro_on_screen: str = Field(
        description=(
            "Short English welcome card subtitle (e.g. "
            "'News & Facts Only | Daily Briefing')."
        ),
    )
    stories: list[_LlmStoryScriptDraft] = Field(min_length=1)
    outro_narration: str = Field(
        description="Brief closing narration and channel CTA.",
    )
    outro_on_screen: str = Field(
        description="Short English outro card text.",
    )
    youtube_description: str = Field(
        description="2-3 sentence factual English overview of today's stories.",
    )
    tags: list[str] = Field(min_length=3, max_length=15)


class EpisodeMetadata(BaseModel):
    """Stage 2 YouTube metadata written to ``output/YYYY-MM-DD/metadata.json``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=2, ge=1)
    title: str
    description: str
    chapters: list[dict[str, str]] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    cta: str
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    privacy_status: str = "private"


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
        "(strictly <= 10 words, grounded in the source article). Only add a "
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
        "meta-exclusion phrases like 'no celebrity news').\n"
        "5. On `stat_card` beats, provide both `stat_value` and `stat_label`, "
        "and `stat_value` MUST include its unit or context (e.g., '17 Years', "
        "'Age 23', '3,270 Reports', '2% GDP')—never a bare number alone.\n"
        "6. Welcome-Only Intro (No Topic Preview): Keep `intro_narration` to "
        f"a brief 1-sentence channel welcome greeting ONLY (e.g., {intro_example}). "
        "Do NOT list, summarize, or preview what today's news will cover—jump "
        "straight into Story 1 after the welcome.\n\n"
        f"VERIFIED STORIES INPUT:\n{serialized}"
    )


def _is_transient_gemini_error(exc: Exception) -> bool:
    """Identify transient 429/503/unavailable API errors eligible for fallback."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return True
    msg = str(exc).upper()
    return any(
        tok in msg
        for tok in ("429", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "HIGH DEMAND")
    )


def _call_gemini_structured(
    prompt: str,
    cfg: AppConfig,
    client: Optional[genai.Client] = None,
) -> _LlmEpisodeDraft:
    """Invoke Gemini structured output with timeout and transient model fallback."""
    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=60_000,
                # Disable SDK internal retries so model_chain fallback triggers quickly.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    candidates = [
        cfg.channel.scripting.model.strip(),
        *(m.strip() for m in cfg.channel.scripting.fallback_models),
    ]
    model_chain = list(dict.fromkeys(m for m in candidates if m))
    last_exc: Optional[Exception] = None

    for idx, model_name in enumerate(model_chain):
        try:
            response = active_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=_LlmEpisodeDraft,
                ),
            )
            raw_text = (getattr(response, "text", None) or "").strip()
            if not raw_text:
                raise ValueError("Gemini scriptwriter returned an empty response")
            return _LlmEpisodeDraft.model_validate_json(raw_text)
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(model_chain) and _is_transient_gemini_error(exc):
                continue
            raise

    assert last_exc is not None
    raise last_exc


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
                    stock_query=beat_draft.visual_query.strip() if is_photo else None,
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


def _draft_word_count(draft: _LlmEpisodeDraft) -> int:
    """Count total spoken narration words across intro, stories, and outro."""
    total = len(draft.intro_narration.split()) + len(draft.outro_narration.split())
    for story in draft.stories:
        total += sum(len(beat.narration.split()) for beat in story.beats)
    return total


def _needs_production_expansion(
    draft: _LlmEpisodeDraft,
    cfg: AppConfig,
) -> bool:
    """Return True when a production draft is too short for the 8-10 min target."""
    scripting = cfg.channel.scripting
    min_total_words = int(scripting.target_duration_minutes * 165)
    if _draft_word_count(draft) < min_total_words:
        return True
    return any(len(st.beats) < scripting.min_beats_per_story for st in draft.stories)


def _generate_batched_production_draft(
    selected: list[StoryItem],
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    batch_size: int = 3,
) -> _LlmEpisodeDraft:
    """Generate production drafts in small batches so Gemini never drops stories."""
    scripting = cfg.channel.scripting
    _min_w, _max_w, words_guide = _beat_pacing_guide(cfg)
    all_story_drafts: list[_LlmStoryScriptDraft] = []
    all_tags: list[str] = []
    first_draft: Optional[_LlmEpisodeDraft] = None
    last_draft: Optional[_LlmEpisodeDraft] = None

    for start in range(0, len(selected), batch_size):
        chunk = selected[start : start + batch_size]
        want_ids = [s.id for s in chunk]
        batch_prompt = (
            f"{build_scriptwriter_prompt(chunk, cfg, mode='production')}\n\n"
            f"IMPORTANT: Return ALL {len(chunk)} stories in order with "
            f"{scripting.min_beats_per_story}-{scripting.max_beats_per_story} "
            f"beats each ({words_guide}). Keep each story's opening "
            "`on_screen_text` <= 10 words."
        )
        batch_draft = _call_gemini_structured(batch_prompt, cfg, client=client)
        got_ids = [s.story_id for s in batch_draft.stories]
        # Retry once if the batch omitted a story_id; keep whichever covered more.
        if any(sid not in got_ids for sid in want_ids):
            retry_draft = _call_gemini_structured(batch_prompt, cfg, client=client)
            retry_ids = [s.story_id for s in retry_draft.stories]
            if len(set(retry_ids) & set(want_ids)) >= len(set(got_ids) & set(want_ids)):
                batch_draft = retry_draft

        if first_draft is None:
            first_draft = batch_draft
        last_draft = batch_draft
        by_sid = {s.story_id: s for s in batch_draft.stories}
        for sid in want_ids:
            if sid in by_sid:
                all_story_drafts.append(by_sid[sid])
        all_tags.extend(batch_draft.tags)

    assert first_draft is not None and last_draft is not None
    return first_draft.model_copy(
        update={
            "stories": all_story_drafts,
            "outro_narration": last_draft.outro_narration,
            "outro_on_screen": last_draft.outro_on_screen,
            "tags": list(dict.fromkeys(all_tags))[:15],
        }
    )


class _LlmBeatRewrite(BaseModel):
    """Single-beat Roman-script Hinglish rewrite emitted on validation retry."""

    narration: str = Field(
        description="Rewritten beat narration in Roman-script Hinglish only."
    )


def _rewrite_hinglish_beat(
    bad_text: str,
    reason: str,
    story_context: str,
    cfg: AppConfig,
    client: Optional[genai.Client] = None,
) -> str:
    """Ask Gemini once to rewrite a single failing beat into Roman Hinglish."""
    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=30_000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    prompt = (
        "Rewrite ONLY the single news narration beat below into natural, "
        "conversational Roman-script Hinglish (Latin letters ONLY — zero "
        "Devanagari characters, NOT purely English). Preserve every fact, "
        "number, date, and name accurately without adding new claims.\n"
        f"Story context: {story_context}\n"
        f"Validation error: {reason}\n"
        f"Beat to rewrite: {bad_text}"
    )
    response = active_client.models.generate_content(
        model=cfg.channel.scripting.model.strip(),
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=_LlmBeatRewrite,
        ),
    )
    raw = (getattr(response, "text", None) or "").strip()
    if not raw:
        raise ValueError("Empty response during single-beat Hinglish retry")
    return _LlmBeatRewrite.model_validate_json(raw).narration.strip()


def _repair_hinglish_draft(
    draft: _LlmEpisodeDraft,
    stories: list[StoryItem],
    cfg: AppConfig,
    *,
    rewriter: Callable[[str, str, str, AppConfig], str],
) -> _LlmEpisodeDraft:
    """Perform at most one bounded single-beat retry for failing Hinglish beats."""
    story_titles = {s.id: s.title for s in stories}
    updates: dict[str, object] = {}

    if not cfg.channel.video.skip_intro_card:
        intro_err = check_hinglish_narration(draft.intro_narration)
        if intro_err is not None:
            updates["intro_narration"] = rewriter(
                draft.intro_narration, intro_err, "Channel welcome intro", cfg
            )

    new_stories: list[_LlmStoryScriptDraft] = []
    changed_story = False
    for st in draft.stories:
        new_beats: list[_LlmBeatDraft] = []
        changed_beat = False
        ctx = story_titles.get(st.story_id, st.chapter_title)
        for beat in st.beats:
            err = check_hinglish_narration(beat.narration)
            if err is not None:
                fixed = rewriter(beat.narration, err, ctx, cfg)
                new_beats.append(beat.model_copy(update={"narration": fixed}))
                changed_beat = True
            else:
                new_beats.append(beat)
        if changed_beat:
            new_stories.append(st.model_copy(update={"beats": new_beats}))
            changed_story = True
        else:
            new_stories.append(st)
    if changed_story:
        updates["stories"] = new_stories

    outro_err = check_hinglish_narration(draft.outro_narration)
    if outro_err is not None:
        updates["outro_narration"] = rewriter(
            draft.outro_narration, outro_err, "Episode outro", cfg
        )
    return draft.model_copy(update=updates) if updates else draft


def generate_script_and_metadata(
    stories_path: Path,
    cfg: AppConfig,
    output_dir: Optional[Path] = None,
    story_count: Optional[int] = None,
    mode: Optional[Literal["production", "test"]] = None,
    client: Optional[genai.Client] = None,
    draft_generator: Optional[Callable[[str, AppConfig], _LlmEpisodeDraft]] = None,
    beat_rewriter: Optional[Callable[[str, str, str, AppConfig], str]] = None,
) -> tuple[EpisodeScript, EpisodeMetadata, Path, Path]:
    """Generate and persist ``script.json`` and ``metadata.json`` from Stage 1."""
    if not stories_path.is_file():
        raise FileNotFoundError(f"Stage 1 stories file not found: {stories_path}")

    bundle = StoriesBundle.model_validate_json(stories_path.read_text(encoding="utf-8"))
    active_mode = mode or cfg.channel.channel.default_run_mode
    default_count = (
        cfg.channel.channel.test_stories_per_episode
        if active_mode == "test"
        else cfg.channel.channel.stories_per_episode
    )
    target_count = story_count or default_count
    selected = select_stories_for_episode(bundle, target_count)
    if not selected:
        raise ValueError(f"No stories available in {stories_path}")

    prompt = build_scriptwriter_prompt(selected, cfg, mode=active_mode)
    if draft_generator is not None:
        draft = draft_generator(prompt, cfg)
    elif active_mode == "production" and len(selected) > 4:
        draft = _generate_batched_production_draft(selected, cfg, client=client)
    else:
        draft = _call_gemini_structured(prompt, cfg, client=client)
        if active_mode == "production" and _needs_production_expansion(draft, cfg):
            scripting = cfg.channel.scripting
            _min_w, _max_w, words_guide = _beat_pacing_guide(cfg)
            expand_prompt = (
                f"{prompt}\n\n"
                "CRITICAL LENGTH CORRECTION: Your previous draft was only "
                f"{_draft_word_count(draft)} words, which is too short for an "
                "8-10 minute video. Rewrite with EXACTLY "
                f"{scripting.min_beats_per_story}-{scripting.max_beats_per_story} "
                f"beats per story and {words_guide} narration "
                f"(target ~{int(scripting.target_duration_minutes * 180)}-"
                f"{int(scripting.target_duration_minutes * 210)} total words)."
            )
            retry_draft = _call_gemini_structured(expand_prompt, cfg, client=client)
            if _draft_word_count(retry_draft) > _draft_word_count(draft):
                draft = retry_draft

    if cfg.channel.audio.language_mode == "hinglish_audio_en_text":
        active_rewriter = beat_rewriter
        if active_rewriter is None and draft_generator is None:

            def _default_rewriter(txt: str, err: str, ctx: str, c: AppConfig) -> str:
                return _rewrite_hinglish_beat(txt, err, ctx, c, client=client)

            active_rewriter = _default_rewriter
        if active_rewriter is not None:
            draft = _repair_hinglish_draft(
                draft, selected, cfg, rewriter=active_rewriter
            )

    script = assemble_episode_script(draft, selected, bundle.run_date, cfg)
    metadata = build_episode_metadata(draft, script, cfg)

    target_dir = output_dir or stories_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    script_path = target_dir / "script.json"
    metadata_path = target_dir / "metadata.json"

    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    metadata_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    return script, metadata, script_path, metadata_path


def verify_script_grounding(
    script: EpisodeScript,
    stories_path: Optional[Path] = None,
) -> list[str]:
    """Validate fact-grounding invariants and return any error messages."""
    errors: list[str] = []
    refs_by_id = {ref.story_id: ref for ref in script.stories_used}

    if stories_path is not None:
        if not stories_path.is_file():
            errors.append(f"Stories file not found for verification: {stories_path}")
        else:
            bundle = StoriesBundle.model_validate_json(
                stories_path.read_text(encoding="utf-8")
            )
            bundle_by_id = {s.id: s for s in bundle.stories}
            for ref in script.stories_used:
                story = bundle_by_id.get(ref.story_id)
                if story is None:
                    errors.append(
                        f"Story {ref.story_id!r} missing from {stories_path.name}"
                    )
                elif str(ref.url) != str(story.url):
                    errors.append(
                        f"Story {ref.story_id!r} URL mismatch against "
                        f"{stories_path.name}"
                    )

    for beat in script.beats:
        if beat.section in {"story", "context"}:
            ref = refs_by_id.get(beat.story_id or "")
            if ref is None:
                errors.append(
                    f"Beat {beat.beat_id!r} references unknown story_id "
                    f"{beat.story_id!r}"
                )
            elif str(beat.source_url) != str(ref.url):
                errors.append(
                    f"Beat {beat.beat_id!r} source_url does not match story "
                    f"{ref.story_id!r}"
                )
        for text_field in (beat.narration, beat.on_screen_text or ""):
            if _META_EXCLUSION_RE.search(text_field):
                errors.append(
                    f"Beat {beat.beat_id!r} contains forbidden meta-exclusion " "copy"
                )
    return errors


def format_script_review_summary(script: EpisodeScript) -> str:
    """Format an episode script into a human-readable QA review checklist."""
    lines = [
        f"=== SCRIPT REVIEW: {script.run_date.isoformat()} ===",
        f"Title   : {script.episode_title}",
        f"Mode    : {script.language_mode} | Voice: {script.voice} | "
        f"Preset: {script.style_preset}",
        f"Approved: {script.approved}",
        "",
        "Sources:",
    ]
    for ref in script.stories_used:
        lines.append(f"  - [{ref.story_id}] {ref.source_name}: {ref.url}")

    lines.append("\nBeats:")
    for beat in script.beats:
        lines.append(
            f"  [{beat.beat_id}] ({beat.section} / {beat.visual_type}) "
            f"{beat.chapter_title or ''}".rstrip()
        )
        if beat.on_screen_text:
            lines.append(f"    Screen   : {beat.on_screen_text}")
        if beat.stat_value:
            lines.append(f"    Stat     : {beat.stat_value} — {beat.stat_label or ''}")
        lines.append(f"    Narration: {beat.narration}")
        if beat.tts_text and beat.tts_text != beat.narration:
            lines.append(f"    TTS Text : {beat.tts_text}")
        lines.append(f"    Source   : {beat.on_screen_source}")
    return "\n".join(lines)


def _apply_beat_edit(
    script: EpisodeScript,
    beat_id: str,
    pronunciation: Optional[PronunciationConfig],
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> None:
    """Interactively edit one beat's narration/headline and re-run pronunciation."""
    target = next((b for b in script.beats if b.beat_id == beat_id), None)
    if target is None:
        output_fn(f"Beat {beat_id!r} not found.")
        return

    output_fn(f"Current narration: {target.narration}")
    new_narration = input_fn("New narration (Enter to keep): ").strip()
    if new_narration:
        target.narration = new_narration
        target.caption_text = new_narration
        if pronunciation is not None:
            target.tts_text = normalize_pronunciation(new_narration, pronunciation)
        else:
            target.tts_text = new_narration

    output_fn(f"Current on-screen text: {target.on_screen_text or ''}")
    new_screen = input_fn("New on-screen text (Enter to keep): ").strip()
    if new_screen:
        target.on_screen_text = new_screen


def approve_script(
    script_path: Path,
    *,
    approve: Optional[bool] = None,
    stories_path: Optional[Path] = None,
    pronunciation: Optional[PronunciationConfig] = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> EpisodeScript:
    """Human review gate for ``script.json`` before TTS/visuals/rendering.

    Pass ``approve=True`` or ``approve=False`` for non-interactive CLI updates,
    or leave ``approve=None`` for interactive review and optional inline edits.
    """
    if not script_path.is_file():
        raise FileNotFoundError(f"Script file not found: {script_path}")

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    resolved_stories = stories_path
    if resolved_stories is None:
        sibling = script_path.parent / "stories.json"
        if sibling.is_file():
            resolved_stories = sibling

    errors = verify_script_grounding(script, stories_path=resolved_stories)
    if errors:
        raise ValueError(
            "Script failed fact-grounding check:\n- " + "\n- ".join(errors)
        )

    if approve is True:
        script.approved = True
        script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        return script

    if approve is False:
        script.approved = False
        script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        return script

    output_fn(format_script_review_summary(script))
    while True:
        choice = input_fn(
            "\nAction: [a]pprove / [r]eject / [e <beat_id>] edit / [q]uit: "
        ).strip()
        lower = choice.lower()
        if lower in {"a", "approve"}:
            post_errors = verify_script_grounding(script, stories_path=resolved_stories)
            if post_errors:
                raise ValueError(
                    "Script failed fact-grounding check:\n- " + "\n- ".join(post_errors)
                )
            script.approved = True
            script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
            output_fn(f"Approved script saved -> {script_path}")
            return script
        if lower in {"r", "reject"}:
            script.approved = False
            script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
            output_fn(f"Rejected script (approved=False) saved -> {script_path}")
            return script
        if lower in {"q", "quit"}:
            output_fn("Exited review without changing approval status.")
            return script
        if lower.startswith("e "):
            beat_id = choice[2:].strip()
            _apply_beat_edit(script, beat_id, pronunciation, input_fn, output_fn)
            continue
        output_fn("Invalid choice. Enter a, r, e <beat_id>, or q.")


def require_approved_script(script_path: Path) -> EpisodeScript:
    """Load ``script.json`` and enforce ``approved=True`` for downstream stages."""
    if not script_path.is_file():
        raise FileNotFoundError(f"Script file not found: {script_path}")
    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    if not script.approved:
        raise PermissionError(
            f"Script {script_path} is not approved yet (approved=False). "
            f"Review and approve it first with: python -m src.scriptwriter "
            f"--review --date {script.run_date.isoformat()} --approve"
        )
    return script


def main() -> None:
    """CLI entrypoint for Stage 2 generation and human review gate."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 2: Fact-grounded script & review gate"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--stories",
        type=int,
        default=None,
        help="Override number of stories to include from stories.json",
    )
    parser.add_argument(
        "--mode",
        choices=("production", "test"),
        default=None,
        help="Duration mode: production (8-10 min) or test (1.2-1.5 min)",
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Run the Task 2.3 human review gate on existing script.json",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Non-interactively mark script.json approved=True (use with --review)",
    )
    parser.add_argument(
        "--reject",
        action="store_true",
        help="Non-interactively mark script.json approved=False (use with --review)",
    )
    args = parser.parse_args()
    if args.approve and args.reject:
        parser.error("Cannot specify both --approve and --reject")

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    stories_path = episode_dir / "stories.json"
    script_path = episode_dir / "script.json"

    if args.review or args.approve or args.reject:
        decision: Optional[bool] = None
        if args.approve:
            decision = True
        elif args.reject:
            decision = False
        reviewed = approve_script(
            script_path,
            approve=decision,
            stories_path=stories_path if stories_path.is_file() else None,
            pronunciation=cfg.pronunciation,
        )
        print(f"Review complete (approved={reviewed.approved}) -> {script_path}")
        return

    script, metadata, script_path, meta_path = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=episode_dir,
        story_count=args.stories,
        mode=args.mode,
    )
    print(
        f"Generated script ({len(script.beats)} beats, "
        f"{len(script.stories_used)} stories, approved={script.approved}) "
        f"-> {script_path}"
    )
    print(f"Generated metadata ({metadata.title!r}) -> {meta_path}")


if __name__ == "__main__":
    main()
