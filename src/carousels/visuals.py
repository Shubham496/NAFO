"""Copyright-safe stock photo resolver for standalone 4:5 carousels."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import httpx

from src.config_loader import AppConfig
from src.schemas import ScriptBeat, VisualAsset
from src.stock_catalog import StockCatalog
from src.visuals import resolve_stock_image_for_beat, target_visual_specs

from .models import CarouselDeck, CarouselSlidePlan


def _photo_key(asset: Optional[VisualAsset]) -> Optional[str]:
    """Return canonical dedup key for a verified non-card image."""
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


def _slide_to_beat(deck: CarouselDeck, slide: CarouselSlidePlan) -> ScriptBeat:
    """Adapt a carousel slide into the minimal ``ScriptBeat`` contract for lookup."""
    query = (slide.stock_query or deck.title).strip()
    text = (slide.headline or deck.cover_headline or deck.title).strip()
    return ScriptBeat(
        beat_id=f"slide_{slide.slide_index:02d}",
        story_id=deck.story_id,
        section="story",
        chapter_title=deck.title,
        category=deck.category,
        narration=text,
        tts_text=text,
        caption_text=text,
        on_screen_headline=text,
        visual_type="stock_photo",
        stock_query=query,
        on_screen_source=slide.source_label,
        source_url=deck.source_url,  # type: ignore[arg-type]
        motion="static",
    )


def resolve_carousel_photos(
    deck: CarouselDeck,
    cfg: AppConfig,
    *,
    post_dir: Path,
    reserved_cover_keys: Optional[set[str]] = None,
    enable_vision_qa: bool = True,
    catalog: Optional[StockCatalog] = None,
    http_client: Optional[httpx.Client] = None,
) -> tuple[CarouselDeck, Optional[str]]:
    """Resolve copyright-safe landscape photos for carousel ``1080x740`` photo zones.

    Stat slides stay graphic-only. Fails closed to ``photo_path=None`` (clean
    Deep Navy slide backdrop) when no verified photo passes Vision QA.
    Returns ``(updated_deck, cover_photo_key)``.
    """
    specs = target_visual_specs("briefing_16x9")
    aspect, min_w, min_h = specs[0], specs[1], specs[2]
    own_catalog = catalog is None
    own_client = http_client is None
    active_catalog = catalog or StockCatalog(
        cfg.project_root / "assets" / "stock" / "catalog.db",
        stock_root=cfg.project_root / "assets" / "stock",
    )
    active_client = http_client or httpx.Client(timeout=20.0, follow_redirects=True)
    visuals_dir = post_dir / "visuals"
    visuals_dir.mkdir(parents=True, exist_ok=True)

    episode_used_ids: set[int] = set()
    story_used_ids: set[int] = set()
    rate_limited: set[str] = set()
    reserved = reserved_cover_keys if reserved_cover_keys is not None else set()
    cover_key: Optional[str] = None
    cover_fallback_path: Optional[str] = None
    updated_slides: list[CarouselSlidePlan] = []

    try:
        for slide in deck.slides:
            if slide.slide_type == "stat":
                updated_slides.append(slide)
                continue
            beat = _slide_to_beat(deck, slide)
            asset = resolve_stock_image_for_beat(
                beat,
                active_catalog,
                cfg,
                episode_visuals_dir=visuals_dir,
                aspect=aspect,
                min_width=min_w,
                min_height=min_h,
                episode_used_ids=episode_used_ids,
                http_client=active_client,
                enable_qa=True,
                enable_vision_qa=enable_vision_qa,
                rate_limited_providers=rate_limited,
                story_used_ids=story_used_ids,
            )
            key = _photo_key(asset)
            # Avoid duplicate cover photos across stories in the same day's batch.
            if slide.slide_type == "cover" and key is not None and key in reserved:
                updated_slides.append(slide)
                continue

            if key is not None:
                if slide.slide_type == "cover":
                    cover_key = key
                    cover_fallback_path = asset.local_path
                updated_slides.append(
                    slide.model_copy(
                        update={
                            "photo_path": asset.local_path,
                            "photo_provider": asset.provider,
                            "photo_license": asset.license,
                        }
                    )
                )
            elif cover_fallback_path is not None and slide.slide_type == "detail":
                updated_slides.append(
                    slide.model_copy(update={"photo_path": cover_fallback_path})
                )
            else:
                updated_slides.append(slide)
    finally:
        if own_client:
            active_client.close()
        if own_catalog:
            active_catalog.close()

    return deck.model_copy(update={"slides": updated_slides}), cover_key
