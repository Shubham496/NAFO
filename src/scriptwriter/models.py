"""Stage 2: Fact-grounded scriptwriter, pronunciation pass, and metadata builder.

Reads ``output/YYYY-MM-DD/stories.json`` (``StoriesBundle``), generates a
fact-grounded beat-by-beat script via ``google-genai`` structured JSON output
(``gemini-3.5-flash-lite`` default), enforces mandatory ``hinglish_audio_en_text``
narration and verified source URLs per beat, normalizes TTS text via
``config/pronunciation.json``, and writes ``script.json`` + ``metadata.json``
with ``approved=False`` pending human review.
"""

from __future__ import annotations

import re

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import MotionType, NormalizedLanguageMode, VisualType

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
