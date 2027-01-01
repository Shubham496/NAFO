"""Stage 4: Wikimedia Commons & Wikipedia pageimages lookup with legal guards."""

from __future__ import annotations

import html
import logging
import re
import time
from typing import Any, Optional

import httpx

from src.stock_catalog import AspectLabel
from src.visuals.relevance import _is_safe_commons_license

logger = logging.getLogger(__name__)

WIKIMEDIA_USER_AGENT = (
    "TubeProject/1.0 (https://github.com/nafo-news/TubeProject; "
    "copyright-safe news visuals)"
)
_COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
_ENWIKI_API_URL = "https://en.wikipedia.org/w/api.php"
_ALLOWED_COMMONS_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
_BLOCKED_RESTRICTIONS = frozenset({"trademarked", "insignia"})
_WARN_RESTRICTIONS = frozenset({"personality"})
_FALSE_NONFREE_VALUES = frozenset({"", "false", "0", "no"})
_TRUE_ATTR_VALUES = frozenset({"true", "1", "yes"})
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_RESTRICTION_SPLIT_RE = re.compile(r"[|,;\s]+")
_ATTR_PREFIXES = ("cc-by", "cc by", "godl", "ogl", "open government licence")
_MAX_WM_WIDTH = 1920


def _strip_html(raw: Any) -> str:
    """Strip HTML tags and collapse whitespace in Commons extmetadata fields."""
    if not raw:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", html.unescape(str(raw)))
    return " ".join(cleaned.split()).strip()


def _parse_restrictions(meta: dict[str, Any]) -> set[str]:
    """Extract lowercase restriction tokens (e.g. trademarked, insignia)."""
    raw = str((meta.get("Restrictions") or {}).get("value") or "").strip()
    if not raw:
        return set()
    return {
        tok.strip().lower()
        for tok in _RESTRICTION_SPLIT_RE.split(raw)
        if tok.strip()
    }


def _has_non_free_flag(meta: dict[str, Any]) -> bool:
    """Return True when Commons extmetadata marks a file as NonFree."""
    raw = str((meta.get("NonFree") or {}).get("value") or "").strip().lower()
    return raw not in _FALSE_NONFREE_VALUES


def _format_commons_license(lic_short: str, meta: dict[str, Any]) -> str:
    """Format Wikimedia Commons license string with Artist/Credit attribution."""
    base = f"Wikimedia Commons ({lic_short})"
    attr_raw = (
        str((meta.get("AttributionRequired") or {}).get("value") or "").strip().lower()
    )
    norm_lic = lic_short.lower().strip()
    needs_attr = attr_raw in _TRUE_ATTR_VALUES or any(
        norm_lic.startswith(p) for p in _ATTR_PREFIXES
    )
    if not needs_attr:
        return base
    artist = _strip_html((meta.get("Artist") or {}).get("value"))
    credit = _strip_html((meta.get("Credit") or {}).get("value"))
    byline = (artist or credit)[:120].strip()
    return f"{base} — by {byline}" if byline else base


def _effective_commons_dims(
    info: dict[str, Any],
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> Optional[tuple[int, int, str]]:
    """Validate native image dims and pick non-upscaled download URL.

    Wikimedia returns ``thumbwidth=1920`` even when upscaling tiny originals
    (e.g. ``344x206``). Always validate native ``width``/``height`` first, and
    ensure downscaled panoramas still meet minimum bounds.
    """
    orig_w = int(info.get("width") or 0)
    orig_h = int(info.get("height") or 0)
    thumb_w = int(info.get("thumbwidth") or 0)
    thumb_h = int(info.get("thumbheight") or 0)
    orig_url = str(info.get("url") or "").strip()
    thumb_url = str(info.get("thumburl") or "").strip()

    min_pd_w = min(min_width, 800) if aspect == "16x9" else min_width
    min_pd_h = min(min_height, 600) if aspect == "16x9" else min_height

    if orig_w < min_pd_w or orig_h < min_pd_h:
        return None
    if aspect == "16x9" and orig_w <= orig_h:
        return None
    if aspect == "9x16" and orig_h < orig_w:
        return None

    # Use thumbnail only when downscaling an oversized original (> 1920px wide).
    if thumb_url and orig_w > _MAX_WM_WIDTH and thumb_w > 0 and thumb_h > 0:
        if thumb_w < min_pd_w or thumb_h < min_pd_h:
            return None
        return thumb_w, thumb_h, thumb_url
    img_url = orig_url or thumb_url
    if not img_url:
        return None
    return orig_w, orig_h, img_url


def _parse_commons_page(
    page_id: str,
    page: dict[str, Any],
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> Optional[dict[str, Any]]:
    """Validate one Commons API page dict and return StockCandidate kwargs."""
    if page.get("missing") is not None:
        return None
    infos = page.get("imageinfo") or []
    if not infos:
        return None
    info = infos[0]
    desc_url = str(info.get("descriptionurl") or "").strip()
    if "commons.wikimedia.org" not in desc_url.lower():
        return None
    mime = str(info.get("mime") or "").lower()
    if mime not in _ALLOWED_COMMONS_MIMES:
        return None

    meta = info.get("extmetadata") or {}
    lic_short = str((meta.get("LicenseShortName") or {}).get("value") or "").strip()
    if not _is_safe_commons_license(lic_short):
        return None
    if _has_non_free_flag(meta):
        return None

    restrictions = _parse_restrictions(meta)
    blocked = restrictions & _BLOCKED_RESTRICTIONS
    if blocked:
        logger.debug(
            "Skipping Commons file %r due to Restrictions: %s",
            page.get("title"),
            ",".join(sorted(blocked)),
        )
        return None
    warned = restrictions & _WARN_RESTRICTIONS
    if warned:
        logger.warning(
            "Commons file %r carries advisory Restrictions: %s",
            page.get("title"),
            ",".join(sorted(warned)),
        )

    dims = _effective_commons_dims(
        info, aspect=aspect, min_width=min_width, min_height=min_height
    )
    if dims is None:
        return None
    width, height, img_url = dims

    raw_title = str(page.get("title") or "").removeprefix("File:")
    desc_clean = _strip_html((meta.get("ImageDescription") or {}).get("value"))
    return {
        "provider": "public_domain",
        "provider_asset_id": str(page.get("pageid") or page_id),
        "image_url": img_url,
        "source_url": desc_url or img_url,
        "license_name": _format_commons_license(lic_short, meta),
        "width": width,
        "height": height,
        "tags": f"{raw_title} {desc_clean}".strip(),
        "title": raw_title,
        "description": desc_clean or raw_title,
    }


def _wikimedia_get_json(
    http_client: httpx.Client,
    url: str,
    params: dict[str, str],
    *,
    max_busy_retries: int = 2,
    busy_backoff_sec: float = 1.0,
) -> dict[str, Any]:
    """GET Wikimedia API JSON, retrying HTTP-200 CirrusSearch busy errors."""
    for attempt in range(max_busy_retries + 1):
        resp = http_client.get(
            url,
            params=params,
            headers={"User-Agent": WIKIMEDIA_USER_AGENT},
        )
        resp.raise_for_status()
        payload = resp.json()
        api_err = payload.get("error") if isinstance(payload, dict) else None
        if not api_err:
            return payload if isinstance(payload, dict) else {}

        code = str(api_err.get("code") or "api-error")
        info = str(api_err.get("info") or "")
        is_busy = "too-busy" in code.lower() or "busy" in info.lower()
        if is_busy and attempt < max_busy_retries:
            logger.warning(
                "Wikimedia %s busy (%s); retrying (%d/%d).",
                url,
                code,
                attempt + 1,
                max_busy_retries,
            )
            if busy_backoff_sec > 0:
                time.sleep(busy_backoff_sec * (attempt + 1))
            continue

        logger.warning("Wikimedia API error from %s: %s (%s)", url, code, info)
        return {}
    return {}


def _build_candidates(
    pages: dict[str, Any],
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> list[Any]:
    """Convert raw Commons pages dict into validated ``StockCandidate`` objects."""
    from src.visuals.providers import StockCandidate

    ordered = sorted(
        pages.items(),
        key=lambda kv: int(kv[1].get("index", 999)) if isinstance(kv[1], dict) else 999,
    )
    results: list[StockCandidate] = []
    for page_id, page in ordered:
        parsed = _parse_commons_page(
            str(page_id),
            page,
            aspect=aspect,
            min_width=min_width,
            min_height=min_height,
        )
        if parsed is not None:
            results.append(StockCandidate(**parsed))
    return results


def _search_wikimedia_commons(
    query: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 10,
) -> list[Any]:
    """Query Wikimedia Commons for verified PD/CC-BY bitmap subject photos."""
    gsr = query.strip()
    if gsr and "filetype:" not in gsr.lower():
        gsr = f"{gsr} filetype:bitmap"
    data = _wikimedia_get_json(
        http_client,
        _COMMONS_API_URL,
        {
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": gsr,
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": str(_MAX_WM_WIDTH),
            "format": "json",
        },
    )
    pages = (data.get("query") or {}).get("pages") or {}
    return _build_candidates(
        pages, aspect=aspect, min_width=min_width, min_height=min_height
    )


def _search_wikipedia_pageimages(
    query: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    article_limit: int = 2,
) -> list[Any]:
    """Fetch lead ``pageimages`` of top Wikipedia articles, verified on Commons."""
    try:
        art_data = _wikimedia_get_json(
            http_client,
            _ENWIKI_API_URL,
            {
                "action": "query",
                "generator": "search",
                "gsrnamespace": "0",
                "gsrsearch": query.strip(),
                "gsrlimit": str(article_limit),
                "prop": "pageimages",
                "piprop": "name",
                "format": "json",
            },
        )
    except httpx.HTTPError as exc:
        logger.debug("Wikipedia pageimages lookup unavailable for %r: %s", query, exc)
        return []

    art_pages = (art_data.get("query") or {}).get("pages") or {}
    ordered_arts = sorted(art_pages.values(), key=lambda p: p.get("index", 999))
    file_titles: list[str] = []
    for art in ordered_arts:
        pi_name = str(art.get("pageimage") or "").strip()
        if not pi_name:
            continue
        title = f"File:{pi_name}"
        if title not in file_titles:
            file_titles.append(title)
    if not file_titles:
        return []

    commons_data = _wikimedia_get_json(
        http_client,
        _COMMONS_API_URL,
        {
            "action": "query",
            "titles": "|".join(file_titles),
            "redirects": "1",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": str(_MAX_WM_WIDTH),
            "format": "json",
        },
    )
    pages = (commons_data.get("query") or {}).get("pages") or {}
    return _build_candidates(
        pages, aspect=aspect, min_width=min_width, min_height=min_height
    )


def search_public_domain_wikimedia(
    query: str,
    *,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    limit: int = 10,
    article_limit: int = 2,
) -> list[Any]:
    """Primary Wikipedia ``pageimages`` lookup with Commons bitmap search fallback."""
    results = _search_wikipedia_pageimages(
        query,
        aspect=aspect,
        min_width=min_width,
        min_height=min_height,
        http_client=http_client,
        article_limit=article_limit,
    )
    if len(results) >= 2:
        return results

    seen_ids = {c.provider_asset_id for c in results}
    fallback = _search_wikimedia_commons(
        query,
        aspect=aspect,
        min_width=min_width,
        min_height=min_height,
        http_client=http_client,
        limit=limit,
    )
    for cand in fallback:
        if cand.provider_asset_id not in seen_ids:
            seen_ids.add(cand.provider_asset_id)
            results.append(cand)
    return results
