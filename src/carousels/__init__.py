"""Standalone 4:5 Instagram carousel pipeline (reads ``stories.json`` directly)."""

from __future__ import annotations

from .cli import generate_carousels, main
from .models import (
    CarouselDeck,
    CarouselDeckDraft,
    CarouselSlideDraft,
    CarouselSlidePlan,
)
from .renderer import render_carousel_deck
from .visuals import resolve_carousel_photos
from .writer import (
    build_carousel_prompt,
    generate_carousel_deck,
    select_stories_for_carousels,
    story_fingerprint,
)

__all__ = [
    "CarouselDeck",
    "CarouselDeckDraft",
    "CarouselSlideDraft",
    "CarouselSlidePlan",
    "build_carousel_prompt",
    "generate_carousel_deck",
    "generate_carousels",
    "main",
    "render_carousel_deck",
    "resolve_carousel_photos",
    "select_stories_for_carousels",
    "story_fingerprint",
]
