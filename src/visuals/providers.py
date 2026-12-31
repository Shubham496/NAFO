"""Stage 4: Remote stock/public-domain search providers & image validation."""

from __future__ import annotations

import io
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import httpx
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict

from src.config_loader import AppConfig
from src.schemas import AssetProvider, EpisodeScript, ScriptBeat
from src.stock_catalog import AspectLabel
from src.visuals.relevance import (
    _is_safe_commons_license,
    should_try_public_domain,
)

logger = logging.getLogger(__name__)

DEFAULT_STOCK_FETCH_WORKERS = 4
_STOCK_SKIP_CODES = frozenset({401, 429})
_PD_SKIP_CODES = frozenset({403, 429})
_OPENVERSE_ALLOWED_LICENSES = frozenset({"cc0", "by", "by-sa"})
WIKIMEDIA_USER_AGENT = (
    "TubeProject/1.0 (https://github.com/nafo-news/TubeProject; "
    "copyright-safe news visuals)"
)


class StockCandidate(BaseModel):
    """Normalized remote stock or public-domain candidate prior to download."""

    model_config = ConfigDict(extra="forbid")

    provider: AssetProvider
    provider_asset_id: str
    image_url: str
    source_url: str
    license_name: str
    width: int
    height: int
    tags: str = ""
    title: str = ""
    description: str = ""


def target_visual_specs(
    script: EpisodeScript, cfg: AppConfig
) -> tuple[AspectLabel, int, int]:
    """Return ``(aspect, min_width, min_height)`` for the episode preset."""
    vis = cfg.channel.visuals
    if script.style_preset == "briefing_16x9":
        return "16x9", vis.min_stock_width, 600
    return "9x16", vis.min_stock_width, vis.min_stock_height


def _matches_orientation_and_size(
    width: int,
    height: int,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> bool:
    """Verify minimum pixel bounds and requested orientation (16:9 vs 9:16)."""
    if width < min_width or height < min_height:
        return False
    if aspect == "16x9":
        return width > height
    if aspect == "9x16":
        return height >= width
    return True


def _search_wikimedia_commons(
    query: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 10,
) -> list[StockCandidate]:
    """Query Wikimedia Commons for verified PD/CC-BY original subject photos."""
    resp = http_client.get(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": query,
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1920",
            "format": "json",
        },
        headers={"User-Agent": WIKIMEDIA_USER_AGENT},
    )
    resp.raise_for_status()
    pages = (resp.json().get("query") or {}).get("pages") or {}
    results: list[StockCandidate] = []
    for page_id, page in pages.items():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "").lower()
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            continue
        meta = info.get("extmetadata") or {}
        lic_short = str((meta.get("LicenseShortName") or {}).get("value") or "").strip()
        if not _is_safe_commons_license(lic_short):
            continue

        width = int(info.get("thumbwidth") or info.get("width") or 0)
        height = int(info.get("thumbheight") or info.get("height") or 0)
        img_url = str(info.get("thumburl") or info.get("url") or "").strip()
        min_pd_w = min(min_width, 800) if aspect == "16x9" else min_width
        min_pd_h = min(min_height, 600) if aspect == "16x9" else min_height
        if not img_url or width < min_pd_w or height < min_pd_h:
            continue
        if aspect == "16x9" and width <= height:
            continue
        if aspect == "9x16" and height < width:
            continue

        raw_title = str(page.get("title") or "").removeprefix("File:")
        desc_raw = str((meta.get("ImageDescription") or {}).get("value") or "")
        desc_clean = re.sub(r"<[^>]+>", " ", desc_raw)
        results.append(
            StockCandidate(
                provider="public_domain",
                provider_asset_id=str(page_id),
                image_url=img_url,
                source_url=str(info.get("descriptionurl") or img_url),
                license_name=f"Wikimedia Commons ({lic_short})",
                width=width,
                height=height,
                tags=f"{raw_title} {desc_clean}".strip(),
                title=raw_title,
                description=" ".join(desc_clean.split()).strip() or raw_title,
            )
        )
    return results


def _search_pixabay(
    query: str,
    api_key: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 15,
) -> list[StockCandidate]:
    """Search Pixabay photos filtered by safe-search, orientation, and size."""
    orientation = "horizontal" if aspect == "16x9" else "vertical"
    resp = http_client.get(
        "https://pixabay.com/api/",
        params={
            "key": api_key,
            "q": query,
            "image_type": "photo",
            "safesearch": "true",
            "orientation": orientation,
            "min_width": str(min_width),
            "min_height": str(min_height),
            "per_page": str(limit),
        },
    )
    resp.raise_for_status()
    hits = resp.json().get("hits") or []
    candidates: list[StockCandidate] = []
    for hit in hits:
        width = int(hit.get("imageWidth") or 0)
        height = int(hit.get("imageHeight") or 0)
        img_url = str(hit.get("largeImageURL") or hit.get("webformatURL") or "").strip()
        if not img_url or not _matches_orientation_and_size(
            width, height, aspect, min_width, min_height
        ):
            continue
        candidates.append(
            StockCandidate(
                provider="pixabay",
                provider_asset_id=str(hit["id"]),
                image_url=img_url,
                source_url=str(hit.get("pageURL") or img_url),
                license_name="Pixabay Content License",
                width=width,
                height=height,
                tags=str(hit.get("tags") or ""),
                title=str(hit.get("tags") or ""),
                description=str(hit.get("tags") or ""),
            )
        )
    return candidates


def _search_unsplash(
    query: str,
    access_key: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 15,
) -> list[StockCandidate]:
    """Search Unsplash photos using high content filtering and orientation lock."""
    orientation = "landscape" if aspect == "16x9" else "portrait"
    resp = http_client.get(
        "https://api.unsplash.com/search/photos",
        params={
            "query": query,
            "orientation": orientation,
            "content_filter": "high",
            "per_page": str(limit),
        },
        headers={"Authorization": f"Client-ID {access_key}"},
    )
    resp.raise_for_status()
    items = resp.json().get("results") or []
    candidates: list[StockCandidate] = []
    for item in items:
        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        urls = item.get("urls") or {}
        raw_url = str(urls.get("raw") or "").strip()
        if raw_url and min_width > 1080:
            sep = "&" if "?" in raw_url else "?"
            img_url = f"{raw_url}{sep}w=1600&fit=max&q=85"
        else:
            img_url = str(urls.get("regular") or urls.get("full") or "").strip()
        if not img_url or not _matches_orientation_and_size(
            width, height, aspect, min_width, min_height
        ):
            continue
        alt = str(item.get("alt_description") or item.get("description") or "")
        desc_text = str(item.get("description") or item.get("alt_description") or "")
        tag_titles = " ".join(
            str(t.get("title") or "") for t in (item.get("tags") or [])
        )
        links = item.get("links") or {}
        candidates.append(
            StockCandidate(
                provider="unsplash",
                provider_asset_id=str(item["id"]),
                image_url=img_url,
                source_url=str(links.get("html") or img_url),
                license_name="Unsplash License",
                width=width,
                height=height,
                tags=f"{alt} {tag_titles}".strip(),
                title=alt,
                description=" ".join(desc_text.split()).strip(),
            )
        )
    return candidates


def _search_pexels(
    query: str,
    api_key: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 15,
) -> list[StockCandidate]:
    """Search Pexels large photos matching the target orientation."""
    orientation = "landscape" if aspect == "16x9" else "portrait"
    resp = http_client.get(
        "https://api.pexels.com/v1/search",
        params={
            "query": query,
            "orientation": orientation,
            "size": "large",
            "per_page": str(limit),
        },
        headers={"Authorization": api_key},
    )
    resp.raise_for_status()
    photos = resp.json().get("photos") or []
    candidates: list[StockCandidate] = []
    for photo in photos:
        width = int(photo.get("width") or 0)
        height = int(photo.get("height") or 0)
        src = photo.get("src") or {}
        img_url = str(src.get("large2x") or src.get("original") or "").strip()
        if not img_url or not _matches_orientation_and_size(
            width, height, aspect, min_width, min_height
        ):
            continue
        alt = str(photo.get("alt") or "")
        candidates.append(
            StockCandidate(
                provider="pexels",
                provider_asset_id=str(photo["id"]),
                image_url=img_url,
                source_url=str(photo.get("url") or img_url),
                license_name="Pexels License",
                width=width,
                height=height,
                tags=alt,
                title=alt,
                description=alt,
            )
        )
    return candidates


def _format_openverse_license(lic_slug: str, lic_version: str, creator: str) -> str:
    """Format full CC license and attribution label for catalog/manifest storage."""
    label = f"CC {lic_slug.upper()}" if lic_slug != "cc0" else "CC0"
    if lic_version:
        label = f"{label} {lic_version}"
    full = f"Openverse Flickr ({label})"
    return f"{full} — by {creator}" if creator else full


def _search_openverse(
    query: str,
    access_token: Optional[str] = None,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 15,
) -> list[StockCandidate]:
    """Search Openverse strictly for commercial Flickr CC0/BY/BY-SA photos."""
    aspect_ratio = "wide" if aspect == "16x9" else "tall"
    headers = {"User-Agent": WIKIMEDIA_USER_AGENT}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    resp = http_client.get(
        "https://api.openverse.org/v1/images/",
        params={
            "q": query,
            "source": "flickr",
            "license_type": "commercial",
            "license": "cc0,by,by-sa",
            "aspect_ratio": aspect_ratio,
            "page_size": str(limit),
        },
        headers=headers,
    )
    resp.raise_for_status()
    items = resp.json().get("results") or []
    candidates: list[StockCandidate] = []
    for item in items:
        lic_slug = str(item.get("license") or "").strip().lower()
        if lic_slug not in _OPENVERSE_ALLOWED_LICENSES:
            continue
        if str(item.get("source") or "flickr").strip().lower() != "flickr":
            continue
        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        img_url = str(item.get("url") or item.get("file_url") or "").strip()
        if not img_url or not _matches_orientation_and_size(
            width, height, aspect, min_width, min_height
        ):
            continue
        title = str(item.get("title") or "").strip()
        creator = str(item.get("creator") or "").strip()
        lic_ver = str(item.get("license_version") or "").strip()
        raw_tags = item.get("tags") or []
        tag_str = " ".join(
            str(t.get("name") or "") if isinstance(t, dict) else str(t)
            for t in raw_tags
        )
        attribution = str(item.get("attribution") or "").strip()
        candidates.append(
            StockCandidate(
                provider="openverse",
                provider_asset_id=str(item["id"]),
                image_url=img_url,
                source_url=str(item.get("foreign_landing_url") or img_url),
                license_name=_format_openverse_license(lic_slug, lic_ver, creator),
                width=width,
                height=height,
                tags=f"{title} {tag_str}".strip(),
                title=title,
                description=title or attribution,
            )
        )
    return candidates


def _provider_order(cfg: AppConfig) -> list[str]:
    """Return deduplicated stock API priority order, low-priority providers last."""
    vis = cfg.channel.visuals
    low_priority = set(getattr(vis, "low_priority_providers", ()) or ())
    ordered: list[str] = []
    candidates = (
        vis.primary_provider,
        vis.fallback_provider,
        "unsplash",
        "pixabay",
        "openverse",
        "pexels",
    )
    for p in candidates:
        if p not in ordered and p not in low_priority:
            ordered.append(p)
    for p in candidates:
        if p not in ordered:
            ordered.append(p)
    return ordered


def _broaden_stock_query(query: str) -> str:
    """Shorten overly specific 4-6 word queries to 2-3 core visual terms."""
    words = [w for w in query.strip().split() if len(w) > 2]
    if len(words) <= 2:
        return query.strip()
    return " ".join(words[:3]) if len(words) > 3 else " ".join(words[:2])


def _record_skipped_provider(
    skipped: set[str], provider: str, status_code: int
) -> None:
    """Add a failing provider to the per-run skip set and log a warning once."""
    if provider in skipped:
        return
    skipped.add(provider)
    if status_code == 401:
        logger.warning(
            "Skipping stock provider '%s' for remainder of run after HTTP 401 "
            "Unauthorized (check API key in .env).",
            provider,
        )
    else:
        logger.warning(
            "Skipping stock provider '%s' for remainder of run after HTTP %d.",
            provider,
            status_code,
        )


def _run_provider_search(
    task: tuple[str, Callable[[], list[StockCandidate]], frozenset[int]],
) -> tuple[str, list[StockCandidate], Optional[int]]:
    """Execute one provider search without mutating shared episode state."""
    provider, call, skip_codes = task
    try:
        return provider, call(), None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        return provider, [], status if status in skip_codes else None
    except httpx.HTTPError:
        return provider, [], None


def _execute_search_batch(
    tasks: list[tuple[str, Callable[[], list[StockCandidate]], frozenset[int]]],
    max_workers: int,
) -> list[tuple[str, list[StockCandidate], Optional[int]]]:
    """Run independent HTTP provider searches with bounded concurrency."""
    if not tasks:
        return []
    workers = max(1, min(max_workers, len(tasks)))
    if workers == 1 or len(tasks) == 1:
        return [_run_provider_search(t) for t in tasks]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # pool.map preserves priority order when merging results on main thread.
        return list(pool.map(_run_provider_search, tasks))


def fetch_remote_candidates(
    beat: ScriptBeat,
    cfg: AppConfig,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    skip_providers: Optional[set[str]] = None,
    query_override: Optional[str] = None,
    max_workers: int = DEFAULT_STOCK_FETCH_WORKERS,
    allow_openverse: bool = True,
) -> list[StockCandidate]:
    """Query enabled public-domain and stock APIs in priority order concurrently."""
    all_candidates: list[StockCandidate] = []
    skipped = skip_providers if skip_providers is not None else set()
    search_query = (query_override or beat.visual_query).strip()

    key_map = {
        "pixabay": cfg.env.get_secret("PIXABAY_API_KEY"),
        "unsplash": cfg.env.get_secret("UNSPLASH_ACCESS_KEY"),
        "pexels": cfg.env.get_secret("PEXELS_API_KEY"),
        "openverse": cfg.env.get_secret("OPENVERSE_API_TOKEN"),
    }
    searchers = {
        "pixabay": _search_pixabay,
        "unsplash": _search_unsplash,
        "pexels": _search_pexels,
        "openverse": _search_openverse,
    }

    def _make_stock_call(provider: str, api_key: Optional[str], query: str):
        searcher = searchers[provider]
        return lambda: searcher(
            query,
            api_key,
            aspect=aspect,
            min_width=min_width,
            min_height=min_height,
            http_client=http_client,
        )

    initial_tasks: list[
        tuple[str, Callable[[], list[StockCandidate]], frozenset[int]]
    ] = []
    if (
        cfg.channel.visuals.enable_public_domain_search
        and "public_domain" not in skipped
    ):
        pd_query = should_try_public_domain(beat)
        if pd_query:
            initial_tasks.append(
                (
                    "public_domain",
                    lambda q=pd_query: _search_wikimedia_commons(
                        q,
                        aspect=aspect,
                        min_width=min_width,
                        min_height=min_height,
                        http_client=http_client,
                    ),
                    _PD_SKIP_CODES,
                )
            )

    openverse_enabled = allow_openverse and getattr(
        cfg.channel.visuals, "enable_openverse_search", True
    )
    for provider in _provider_order(cfg):
        if provider in skipped:
            continue
        if provider == "openverse":
            if not openverse_enabled:
                continue
            api_key = key_map.get("openverse")
        else:
            api_key = key_map.get(provider)
            if not api_key:
                continue
        initial_tasks.append(
            (
                provider,
                _make_stock_call(provider, api_key, search_query),
                _STOCK_SKIP_CODES,
            )
        )

    empty_stock: list[tuple[str, str]] = []
    for provider, found, skip_status in _execute_search_batch(
        initial_tasks, max_workers
    ):
        if skip_status is not None:
            _record_skipped_provider(skipped, provider, skip_status)
            continue
        if found:
            all_candidates.extend(found)
        elif provider in key_map and key_map[provider]:
            empty_stock.append((provider, key_map[provider] or ""))

    broad_query = _broaden_stock_query(search_query)
    if (
        len(all_candidates) < 6
        and empty_stock
        and broad_query
        and broad_query != search_query
    ):
        retry_tasks = [
            (p, _make_stock_call(p, k, broad_query), _STOCK_SKIP_CODES)
            for p, k in empty_stock
            if p not in skipped
        ]
        still_empty: list[tuple[str, str]] = []
        for provider, found, skip_status in _execute_search_batch(
            retry_tasks, max_workers
        ):
            if skip_status is not None:
                _record_skipped_provider(skipped, provider, skip_status)
                continue
            if found:
                all_candidates.extend(found)
            elif key_map.get(provider):
                still_empty.append((provider, key_map[provider] or ""))
        empty_stock = still_empty

    if len(all_candidates) < 6 and empty_stock and len(search_query.split()) > 3:
        tail_query = " ".join(search_query.split()[-2:])
        if tail_query not in {search_query, broad_query}:
            tail_tasks = [
                (p, _make_stock_call(p, k, tail_query), _STOCK_SKIP_CODES)
                for p, k in empty_stock
                if p not in skipped
            ]
            for provider, found, skip_status in _execute_search_batch(
                tail_tasks, max_workers
            ):
                if skip_status is not None:
                    _record_skipped_provider(skipped, provider, skip_status)
                    continue
                all_candidates.extend(found)

    return all_candidates


def _verify_and_save_image(
    raw_bytes: bytes,
    dest_path: Path,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> tuple[int, int]:
    """Validate downloaded bytes via Pillow, verify resolution, and write to disk."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            width, height = img.size
            fmt = (img.format or "JPEG").upper()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Downloaded file is not a valid image: {exc}") from exc

    if not _matches_orientation_and_size(width, height, aspect, min_width, min_height):
        raise ValueError(
            f"Downloaded image {width}x{height} failed {aspect} "
            f"minimum {min_width}x{min_height}"
        )

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "PNG" and dest_path.suffix.lower() != ".png":
        dest_path = dest_path.with_suffix(".png")
    dest_path.write_bytes(raw_bytes)
    return width, height
