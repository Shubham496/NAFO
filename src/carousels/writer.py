"""Standalone Gemini slide-writer reading ``stories.json`` directly."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable, Optional

from google import genai
from google.genai import types

from src.config_loader import AppConfig
from src.schemas import StoriesBundle, StoryItem

from .models import CarouselDeck, CarouselDeckDraft, CarouselSlidePlan

CarouselLlmFn = Callable[[str, AppConfig], CarouselDeckDraft]

_DEFAULT_CAROUSEL_COUNT = 5


def story_fingerprint(story: StoryItem) -> str:
    """Return a deterministic content hash so unchanged stories reuse ``deck.json``."""
    payload = json.dumps(
        {
            "id": story.id,
            "title": story.title.strip(),
            "source": story.source_name.strip(),
            "summary": story.summary_text.strip(),
            "category": story.category.strip(),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def select_stories_for_carousels(
    bundle: StoriesBundle,
    *,
    story_ids: Optional[list[str]] = None,
    count: int = _DEFAULT_CAROUSEL_COUNT,
) -> list[tuple[int, StoryItem]]:
    """Select ``(1-based idx, StoryItem)`` pairs without any video pipeline input."""
    by_id = {story.id: (idx, story) for idx, story in enumerate(bundle.stories, 1)}
    if story_ids is not None:
        unknown = [sid for sid in story_ids if sid not in by_id]
        if unknown:
            raise ValueError(
                f"Unknown story_id(s) for carousel generation: {', '.join(unknown)}"
            )
        return [by_id[sid] for sid in story_ids]

    if count <= 0 or not bundle.stories:
        return []
    if len(bundle.stories) <= count:
        return [(idx, s) for idx, s in enumerate(bundle.stories, 1)]

    selected: list[tuple[int, StoryItem]] = []
    seen_ids: set[str] = set()
    seen_cats: set[str] = set()

    for idx, story in enumerate(bundle.stories, 1):
        cat = story.category.strip().lower()
        if cat not in seen_cats:
            selected.append((idx, story))
            seen_ids.add(story.id)
            seen_cats.add(cat)
            if len(selected) == count:
                return selected

    for idx, story in enumerate(bundle.stories, 1):
        if story.id not in seen_ids:
            selected.append((idx, story))
            seen_ids.add(story.id)
            if len(selected) == count:
                break
    return selected


def build_carousel_prompt(story: StoryItem, cfg: AppConfig) -> str:
    """Build a strict fact-grounding English 4:5 carousel prompt for one story."""
    channel_name = cfg.channel.channel.name
    story_payload = json.dumps(
        {
            "story_id": story.id,
            "title": story.title,
            "source_name": story.source_name,
            "category": story.category,
            "summary_text": story.summary_text[:2800],
        },
        ensure_ascii=False,
        indent=2,
    )
    return (
        f"You are the editorial carousel writer for {channel_name}.\n"
        "Turn the verified news story below into a crisp, high-save 1080x1350 (4:5)\n"
        "Instagram carousel deck in plain ENGLISH ONLY.\n\n"
        "STRICT RULES:\n"
        "1. Use ONLY facts, numbers, dates, names, and quotes present in the story\n"
        "   JSON below. Never invent, extrapolate, or add outside context.\n"
        "2. `cover_headline`: sharp factual hook, 6-12 words, concrete human/wallet/\n"
        "   safety/civic stakes when present. No clickbait, no emojis, no hashtags.\n"
        "3. `slides`: 3 to 4 concise slides. Use `slide_type='stat'` ONLY when the\n"
        "   story contains a verified key number/percentage/rupee figure, copying\n"
        "   `stat_value` verbatim from the text. Otherwise use `slide_type='detail'`.\n"
        "4. Each `detail` slide: `headline` (<= 9 words) + `body` (1 short factual\n"
        "   sentence, <= 22 words). Do not repeat the cover headline verbatim.\n"
        "5. `cover_stock_query` and each detail slide's `stock_query`: concrete\n"
        "   2-5 word English visual search query describing a real copyright-safe\n"
        "   scene/place/subject (prefer Indian context for Indian stories; avoid\n"
        "   abstract words like 'news' or 'update').\n"
        "6. `caption_summary`: 2 short crisp factual sentences summarizing what\n"
        "   happened and why it matters. No URLs, no bullets, no hashtags.\n"
        "7. Never include meta labels like 'no celebrity news'.\n\n"
        f"STORY JSON:\n{story_payload}\n"
    )


def _is_transient_gemini_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return True
    msg = f"{type(exc).__name__} {exc}".upper()
    return any(
        tok in msg
        for tok in (
            "429",
            "503",
            "UNAVAILABLE",
            "RESOURCE_EXHAUSTED",
            "HIGH DEMAND",
            "TIMEOUT",
            "TIMED OUT",
        )
    )


def _model_chain(cfg: AppConfig) -> list[str]:
    candidates = [
        cfg.channel.scripting.model.strip(),
        *(m.strip() for m in cfg.channel.scripting.fallback_models),
    ]
    return list(dict.fromkeys(m for m in candidates if m))


def _call_gemini_deck(
    prompt: str,
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    timeout_ms: int = 60_000,
) -> CarouselDeckDraft:
    """Call Gemini structured output with transient model fallback."""
    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    chain = _model_chain(cfg)
    last_exc: Optional[Exception] = None
    for idx, model_name in enumerate(chain):
        try:
            response = active_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=CarouselDeckDraft,
                ),
            )
            raw_text = (getattr(response, "text", None) or "").strip()
            if not raw_text:
                raise ValueError("Gemini carousel writer returned an empty response")
            return CarouselDeckDraft.model_validate_json(raw_text)
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(chain) and _is_transient_gemini_error(exc):
                continue
            raise

    assert last_exc is not None
    raise last_exc


def _draft_to_deck(story: StoryItem, draft: CarouselDeckDraft, fp: str) -> CarouselDeck:
    """Normalize a validated LLM draft into a render-ready ``CarouselDeck``."""
    kicker = (story.category or "DAILY BRIEFING").strip().upper()
    source_lbl = f"Source: {story.source_name.strip()}"
    cover_query = (draft.cover_stock_query or story.title).strip()

    slides: list[CarouselSlidePlan] = [
        CarouselSlidePlan(
            slide_index=1,
            slide_type="cover",
            headline=draft.cover_headline.strip(),
            body="",
            kicker=kicker,
            source_label=source_lbl,
            stock_query=cover_query,
        )
    ]

    for idx, item in enumerate(draft.slides[:4], start=2):
        slide_type = item.slide_type
        if slide_type == "stat" and not (item.stat_value or "").strip():
            slide_type = "detail"
        slides.append(
            CarouselSlidePlan(
                slide_index=idx,
                slide_type=slide_type,
                headline=item.headline.strip(),
                body=item.body.strip(),
                kicker=kicker,
                source_label=source_lbl,
                stat_value=item.stat_value.strip() if item.stat_value else None,
                stat_label=item.stat_label.strip() if item.stat_label else None,
                stat_note=item.stat_note.strip() if item.stat_note else None,
                stock_query=(item.stock_query or cover_query).strip(),
            )
        )

    return CarouselDeck(
        story_id=story.id,
        title=story.title.strip(),
        source_name=story.source_name.strip(),
        source_url=str(story.url),
        category=story.category.strip() or "general",
        story_fingerprint=fp,
        cover_headline=draft.cover_headline.strip(),
        caption_summary=draft.caption_summary.strip(),
        slides=slides,
    )


def generate_carousel_deck(
    story: StoryItem,
    cfg: AppConfig,
    *,
    cache_path: Optional[Path] = None,
    force: bool = False,
    client: Optional[genai.Client] = None,
    llm_fn: Optional[CarouselLlmFn] = None,
) -> tuple[CarouselDeck, bool]:
    """Generate (or reuse cached) ``CarouselDeck`` for one ``StoryItem``.

    Returns ``(deck, used_cache)``. Writes ``cache_path`` atomically when set.
    """
    fp = story_fingerprint(story)
    if not force and cache_path is not None and cache_path.is_file():
        cached = CarouselDeck.model_validate_json(
            cache_path.read_text(encoding="utf-8")
        )
        if cached.story_id == story.id and cached.story_fingerprint == fp:
            return cached, True

    prompt = build_carousel_prompt(story, cfg)
    if llm_fn is not None:
        draft = llm_fn(prompt, cfg)
    else:
        draft = _call_gemini_deck(prompt, cfg, client=client)
    deck = _draft_to_deck(story, draft, fp)

    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
        tmp_path.write_text(deck.model_dump_json(indent=2), encoding="utf-8")
        tmp_path.replace(cache_path)
    return deck, False
