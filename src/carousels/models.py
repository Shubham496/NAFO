"""Standalone 4:5 Instagram carousel models (zero video/TTS dependencies)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

CarouselSlideType = Literal["cover", "detail", "stat"]


class CarouselSlideDraft(BaseModel):
    """Structured LLM slide draft generated directly from a ``StoryItem``."""

    model_config = ConfigDict(extra="forbid")

    slide_type: Literal["detail", "stat"] = "detail"
    headline: str = Field(min_length=1)
    body: str = ""
    stat_value: Optional[str] = None
    stat_label: Optional[str] = None
    stat_note: Optional[str] = None
    stock_query: str = ""


class CarouselDeckDraft(BaseModel):
    """Structured LLM output for one story's Instagram 4:5 carousel."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    cover_headline: str = Field(min_length=1)
    cover_stock_query: str = ""
    caption_summary: str = ""
    slides: list[CarouselSlideDraft] = Field(min_length=1, max_length=5)


class CarouselSlidePlan(BaseModel):
    """Resolved carousel slide ready for Pillow 1080x1350 PNG rendering."""

    model_config = ConfigDict(extra="forbid")

    slide_index: int = Field(ge=1)
    slide_type: CarouselSlideType
    headline: str
    body: str = ""
    kicker: str
    source_label: str
    stat_value: Optional[str] = None
    stat_label: Optional[str] = None
    stat_note: Optional[str] = None
    stock_query: str = ""
    photo_path: Optional[str] = None
    photo_provider: Optional[str] = None
    photo_license: Optional[str] = None


class CarouselDeck(BaseModel):
    """Persisted per-story carousel plan written to ``deck.json``."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    source_name: str
    source_url: str
    category: str = "general"
    story_fingerprint: str
    cover_headline: str
    caption_summary: str = ""
    slides: list[CarouselSlidePlan] = Field(min_length=1)
