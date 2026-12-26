"""Stage 4 (Task 4.1): Copyright-safe local-first & diversity-aware visual resolver.

Resolves ``stock_photo`` beats in an approved ``script.json`` by:
1. Checking ``StockCatalog`` (SQLite + FTS5) for subtype-compatible,
   non-recently-used matches (respecting ``reuse_cooldown_days`` and
   ``min_local_pool_size`` so the same 1-2 images never endlessly rotate).
2. Optionally querying Wikimedia Commons (strictly verified Public Domain /
   commercial-safe CC-BY / CC-BY-SA licenses) when a named landmark, bridge,
   or public project is referenced.
3. Querying Pixabay / Unsplash / Pexels stock APIs with orientation, resolution,
   anti-mockup, and structural subtype filtering (e.g., rejecting suspension
   bridge images when a concrete/viaduct/arch bridge is discussed).
4. Registering downloaded assets in ``assets/stock/`` + ``catalog.db``,
   referencing those canonical paths directly via SQLite ``catalog_asset_id``
   (without copying stock photos into episode folders), rendering only
   episode-specific branded cards into ``output/YYYY-MM-DD/visuals/``, and
   writing ``output/YYYY-MM-DD/visuals/visuals.json``.
"""

from __future__ import annotations

import argparse
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Optional

import httpx
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict

from src.cards import render_beat_card
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    AssetProvider,
    EpisodeScript,
    ScriptBeat,
    VisualAsset,
    VisualsManifest,
)
from src.scriptwriter import require_approved_script
from src.stock_catalog import (
    AspectLabel,
    StockCatalog,
    StockRecord,
)
from src.visual_qa import VisionQaFn, run_visual_qa

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PROPER_NOUN_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b")

_DISALLOWED_VISUAL_TERMS: tuple[str, ...] = (
    "green screen",
    "greenscreen",
    "chroma key",
    "mockup",
    "vector",
    "clipart",
    "cartoon",
    "anime",
    "3d render",
    "template",
    "matrix",
    "green code",
    "green computer code",
    "computer code on screen",
    "code on screen",
    "binary code",
    "glowing green",
    "falling code",
    "watermark",
    "shutterstock",
    "getty",
    "alamy",
    "istock",
    "dreamstime",
)

# Data-driven structural/subject subtype conflict table:
# (query_triggers, optional_anchor_terms, conflicting_candidate_terms, reason)
_SUBTYPE_CONFLICT_RULES: tuple[
    tuple[frozenset[str], frozenset[str], frozenset[str], str], ...
] = (
    (
        frozenset(
            {
                "concrete",
                "viaduct",
                "girder",
                "beam",
                "flyover",
                "overpass",
                "arch",
                "stone",
                "box",
                "railway",
                "metro",
            }
        ),
        frozenset({"bridge", "viaduct", "flyover", "overpass"}),
        frozenset(
            {
                "suspension",
                "cable-stayed",
                "cable stayed",
                "golden gate",
                "brooklyn",
                "tower bridge",
                "rope",
                "wooden",
                "bamboo",
                "footbridge",
            }
        ),
        "concrete/beam/arch bridge conflicts with suspension/wooden bridge",
    ),
    (
        frozenset({"suspension", "cable-stayed", "cable stayed"}),
        frozenset({"bridge"}),
        frozenset({"stone arch", "wooden", "rope", "bamboo", "viaduct"}),
        "suspension bridge conflicts with stone/wooden/viaduct bridge",
    ),
    (
        frozenset({"wooden", "timber", "rope", "bamboo"}),
        frozenset({"bridge"}),
        frozenset({"suspension", "concrete", "highway", "steel", "overpass"}),
        "wooden/rope bridge conflicts with modern highway/suspension bridge",
    ),
    (
        frozenset({"metro", "subway", "bullet", "high-speed", "electric", "vande"}),
        frozenset({"train", "rail", "railway", "metro", "subway"}),
        frozenset({"steam", "coal", "vintage", "antique"}),
        "modern electric/metro rail conflicts with steam/vintage locomotive",
    ),
    (
        frozenset({"solar", "photovoltaic"}),
        frozenset(),
        frozenset({"coal", "smokestack", "nuclear", "diesel"}),
        "solar power conflicts with fossil/nuclear plant",
    ),
    (
        frozenset({"wind", "turbine"}),
        frozenset({"energy", "power", "farm", "wind"}),
        frozenset({"coal", "smokestack", "solar panel"}),
        "wind energy conflicts with coal/solar imagery",
    ),
    (
        frozenset({"airliner", "passenger", "commercial", "airport"}),
        frozenset({"plane", "aircraft", "aviation", "flight", "airport"}),
        frozenset({"fighter", "warplane", "biplane", "military jet"}),
        "commercial aviation conflicts with military/vintage aircraft",
    ),
    (
        frozenset({"cargo", "container", "freighter"}),
        frozenset({"ship", "vessel", "port", "cargo", "container"}),
        frozenset({"cruise", "yacht", "sailboat", "canoe"}),
        "cargo shipping conflicts with leisure boat imagery",
    ),
    (
        frozenset({"warship", "naval", "destroyer", "submarine", "carrier"}),
        frozenset(),
        frozenset({"cruise", "yacht", "sailboat", "fishing boat"}),
        "naval vessel conflicts with civilian leisure vessel",
    ),
    (
        frozenset(
            {
                "wildlife",
                "forest",
                "hunting",
                "jungle",
                "tribal",
                "rural",
                "village",
                "farmer",
                "agriculture",
            }
        ),
        frozenset(),
        frozenset(
            {
                "glass building",
                "clear glass",
                "skyscraper",
                "glass facade",
                "office tower",
                "corporate office",
            }
        ),
        "wildlife/forest/rural topic conflicts with modern glass skyscraper",
    ),
    (
        frozenset({"indian", "india"}),
        frozenset({"flag", "police", "court", "parliament", "building", "government"}),
        frozenset(
            {
                "american-flag",
                "united states",
                "massachusetts",
                "milford",
                "nypd",
                "us flag",
            }
        ),
        "Indian civic/flag query conflicts with explicit US landmark/flag",
    ),
)

_QUALIFIER_TOKENS: frozenset[str] = frozenset(
    {
        "concrete",
        "viaduct",
        "girder",
        "beam",
        "flyover",
        "overpass",
        "arch",
        "stone",
        "suspension",
        "cable-stayed",
        "wooden",
        "railway",
        "metro",
        "electric",
        "bullet",
        "solar",
        "wind",
        "hydro",
        "thermal",
        "cargo",
        "container",
        "naval",
        "passenger",
        "commercial",
        "highway",
    }
)

_GENERIC_QUERY_TOKENS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "angle",
        "aerial",
        "area",
        "are",
        "as",
        "at",
        "back",
        "background",
        "big",
        "blur",
        "blurred",
        "building",
        "by",
        "center",
        "centre",
        "city",
        "close",
        "closeup",
        "day",
        "detail",
        "details",
        "digital",
        "exterior",
        "focus",
        "focused",
        "for",
        "foreground",
        "from",
        "front",
        "global",
        "government",
        "govt",
        "high",
        "house",
        "image",
        "in",
        "india",
        "indian",
        "indoor",
        "indoors",
        "interior",
        "is",
        "issue",
        "landscape",
        "large",
        "local",
        "low",
        "macro",
        "modern",
        "national",
        "new",
        "news",
        "of",
        "office",
        "old",
        "on",
        "or",
        "outdoor",
        "outdoors",
        "overhead",
        "people",
        "person",
        "photo",
        "picture",
        "plan",
        "policy",
        "portrait",
        "report",
        "room",
        "scene",
        "scheme",
        "service",
        "shot",
        "side",
        "small",
        "state",
        "system",
        "tech",
        "technology",
        "texture",
        "the",
        "time",
        "to",
        "top",
        "town",
        "update",
        "view",
        "wide",
        "with",
        "work",
        "working",
        "world",
        "year",
    }
)

_SAFE_COMMONS_PREFIXES: tuple[str, ...] = (
    "public domain",
    "pd-",
    "cc0",
    "cc-by",
    "cc by",
    "ogl",
    "open government licence",
    "godl",
)
_UNSAFE_LICENSE_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:nc|nd|fair\s+use|copyrighted|"
    r"all\s+rights\s+reserved|non[- ]commercial|no[- ]derivatives)"
    r"(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_NAMED_INFRA_HINTS: frozenset[str] = frozenset(
    {
        "bridge",
        "viaduct",
        "dam",
        "tunnel",
        "expressway",
        "airport",
        "station",
        "port",
        "plant",
        "reactor",
        "spacecraft",
        "satellite",
        "temple",
        "monument",
        "parliament",
    }
)
_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "tech_ai",
        ("ai", "tech", "server", "chip", "semiconductor", "software", "cloud", "data"),
    ),
    (
        "economy_finance",
        ("economy", "bank", "rbi", "sebi", "market", "rupee", "trade", "oil", "gdp"),
    ),
    (
        "mobility_ev",
        ("ev", "electric", "train", "metro", "rail", "aviation", "airport", "car"),
    ),
    (
        "cyber_policy",
        ("cyber", "law", "court", "policy", "government", "ministry", "parliament"),
    ),
    (
        "environment_agri",
        ("solar", "wind", "climate", "water", "river", "agri", "farm", "forest"),
    ),
    (
        "infra",
        ("bridge", "viaduct", "highway", "road", "port", "dam", "tunnel", "building"),
    ),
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


class RelevanceResult(BaseModel):
    """Outcome of anti-noise and structural subtype compatibility checks."""

    model_config = ConfigDict(extra="forbid")

    eligible: bool
    score: float
    reason: str = "ok"


def _tokenize(text: str) -> set[str]:
    """Extract lowercase alphanumeric/hyphen tokens for relevance matching."""
    return set(_TOKEN_RE.findall(text.lower()))


def evaluate_candidate_relevance(
    query: str,
    tags: str,
    *,
    title: str = "",
    description: str = "",
    query_history: str = "",
    story_context: str = "",
) -> RelevanceResult:
    """Score candidate relevance while rejecting mockups and subtype conflicts."""
    candidate_text = " ".join(
        part for part in (tags, title, description, query_history) if part
    ).lower()
    if not candidate_text.strip():
        return RelevanceResult(eligible=False, score=0.0, reason="empty metadata")

    for bad in _DISALLOWED_VISUAL_TERMS:
        if bad in candidate_text:
            return RelevanceResult(
                eligible=False,
                score=-100.0,
                reason=f"disallowed visual term: {bad}",
            )

    q_only_tokens = _tokenize(query.lower())
    q_lower = f"{query} {story_context}".strip().lower()
    q_tokens = _tokenize(q_lower)
    c_tokens = _tokenize(candidate_text)

    for triggers, anchors, conflicts, reason in _SUBTYPE_CONFLICT_RULES:
        has_trigger = any(
            (term in q_lower if " " in term or "-" in term else term in q_tokens)
            for term in triggers
        )
        has_anchor = (
            True
            if not anchors
            else any(
                (term in q_lower if " " in term else term in q_tokens)
                for term in anchors
            )
        )
        if has_trigger and has_anchor:
            for conflict in conflicts:
                matched = (
                    conflict in candidate_text
                    if " " in conflict or "-" in conflict
                    else conflict in c_tokens
                )
                if matched:
                    return RelevanceResult(
                        eligible=False,
                        score=-50.0,
                        reason=f"subtype conflict ({reason}): matched {conflict!r}",
                    )

    subject_q = q_only_tokens - _GENERIC_QUERY_TOKENS
    subject_overlap = subject_q & c_tokens
    overlap = q_only_tokens & c_tokens
    if not overlap:
        return RelevanceResult(
            eligible=False, score=0.0, reason="no keyword overlap with query"
        )
    if subject_q and not subject_overlap:
        return RelevanceResult(
            eligible=False,
            score=0.0,
            reason="only generic keyword overlap with query",
        )
    if len(subject_q) >= 2 and len(subject_overlap) < 2:
        return RelevanceResult(
            eligible=False,
            score=0.0,
            reason="insufficient subject-token overlap with query",
        )
    place_nouns = frozenset(
        {
            "building",
            "buildings",
            "hall",
            "court",
            "office",
            "hq",
            "headquarters",
            "parliament",
            "ministry",
            "station",
            "school",
            "hospital",
            "stadium",
        }
    )
    place_matches = place_nouns | frozenset(
        {"architecture", "facade", "tower", "house", "palace", "courthouse", "campus"}
    )
    if (q_only_tokens & place_nouns) and len(subject_overlap) < 2:
        # Block unrelated objects (e.g. a broom) when a building/court query hits only
        # a single adjective like "municipal".
        if not (c_tokens & place_matches):
            return RelevanceResult(
                eligible=False,
                score=0.0,
                reason="missing structural building/place subject in candidate",
            )

    score = float(len(subject_overlap)) * 3.0 + float(len(overlap - subject_overlap))
    if description:
        desc_overlap = subject_q & _tokenize(description)
        score += float(len(desc_overlap)) * 1.5
    matched_qualifiers = overlap & _QUALIFIER_TOKENS
    score += float(len(matched_qualifiers)) * 3.0

    # Mild penalty if query asked for a structural qualifier absent from metadata.
    requested_qualifiers = q_only_tokens & _QUALIFIER_TOKENS
    missing_qualifiers = requested_qualifiers - c_tokens
    score -= float(len(missing_qualifiers)) * 0.5
    return RelevanceResult(eligible=True, score=score, reason="ok")


def infer_stock_category(beat: ScriptBeat) -> str:
    """Infer one of the 6 ``StockCatalog`` folders from beat fields."""
    haystack = " ".join(
        p
        for p in (beat.category or "", beat.chapter_title or "", beat.visual_query)
        if p
    ).lower()
    tokens = _tokenize(haystack)
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(kw in tokens or kw in haystack for kw in keywords):
            return category
    return "infra"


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


_ENTITY_TERMS: frozenset[str] = frozenset(
    {
        "india",
        "japan",
        "jharkhand",
        "kolkata",
        "delhi",
        "mumbai",
        "bengaluru",
        "brussels",
        "quad",
        "parliament",
        "ministry",
        "government",
        "commissioner",
        "court",
    }
)


def should_try_public_domain(beat: ScriptBeat) -> Optional[str]:
    """Return a clean Wikimedia Commons search query for named/official subjects."""
    fields = (beat.chapter_title or "", beat.on_screen_text or "", beat.visual_query)
    combined = " ".join(p for p in fields if p)
    proper = _PROPER_NOUN_RE.findall(combined)
    tokens = _tokenize(combined)
    if proper and (tokens & _NAMED_INFRA_HINTS):
        return f"{proper[0]} {next(iter(tokens & _NAMED_INFRA_HINTS))}"
    if proper:
        return proper[0]
    matched_entities = [
        w for w in _TOKEN_RE.findall(combined.lower()) if w in _ENTITY_TERMS
    ]
    if matched_entities:
        q_words = [w for w in beat.visual_query.split() if len(w) > 2]
        hint = next(iter(tokens & _NAMED_INFRA_HINTS), q_words[-1] if q_words else "")
        if hint and hint.lower() != matched_entities[0]:
            return f"{matched_entities[0]} {hint}".strip()
        return matched_entities[0]
    return None


def _is_safe_commons_license(license_short: str) -> bool:
    """Allow strictly commercial-safe Public Domain / CC-BY / CC-BY-SA licenses."""
    norm = " ".join(license_short.lower().split())
    if not norm:
        return False
    if _UNSAFE_LICENSE_RE.search(norm):
        return False
    return any(norm.startswith(prefix) for prefix in _SAFE_COMMONS_PREFIXES)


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
        headers={"User-Agent": "TubeProject/1.0 (copyright-safe news visuals)"},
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


def _provider_order(cfg: AppConfig) -> list[str]:
    """Return deduplicated stock API priority order from primary/fallback config."""
    vis = cfg.channel.visuals
    ordered: list[str] = []
    candidates = (
        vis.primary_provider,
        vis.fallback_provider,
        "pixabay",
        "unsplash",
        "pexels",
    )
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
) -> list[StockCandidate]:
    """Query enabled public-domain and stock APIs in configured priority order."""
    all_candidates: list[StockCandidate] = []
    skipped = skip_providers if skip_providers is not None else set()
    search_query = (query_override or beat.visual_query).strip()

    if (
        cfg.channel.visuals.enable_public_domain_search
        and "public_domain" not in skipped
    ):
        pd_query = should_try_public_domain(beat)
        if pd_query:
            try:
                all_candidates.extend(
                    _search_wikimedia_commons(
                        pd_query,
                        aspect=aspect,
                        min_width=min_width,
                        min_height=min_height,
                        http_client=http_client,
                    )
                )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {403, 429}:
                    skipped.add("public_domain")
            except httpx.HTTPError:
                pass

    key_map = {
        "pixabay": cfg.env.get_secret("PIXABAY_API_KEY"),
        "unsplash": cfg.env.get_secret("UNSPLASH_ACCESS_KEY"),
        "pexels": cfg.env.get_secret("PEXELS_API_KEY"),
    }
    searchers = {
        "pixabay": _search_pixabay,
        "unsplash": _search_unsplash,
        "pexels": _search_pexels,
    }
    broad_query = _broaden_stock_query(search_query)

    for provider in _provider_order(cfg):
        if provider in skipped:
            continue
        api_key = key_map.get(provider)
        if not api_key:
            continue
        try:
            found = searchers[provider](
                search_query,
                api_key,
                aspect=aspect,
                min_width=min_width,
                min_height=min_height,
                http_client=http_client,
            )
            if not found and broad_query and broad_query != search_query:
                found = searchers[provider](
                    broad_query,
                    api_key,
                    aspect=aspect,
                    min_width=min_width,
                    min_height=min_height,
                    http_client=http_client,
                )
            if not found and len(search_query.split()) > 3:
                tail_query = " ".join(search_query.split()[-2:])
                if tail_query not in {search_query, broad_query}:
                    found = searchers[provider](
                        tail_query,
                        api_key,
                        aspect=aspect,
                        min_width=min_width,
                        min_height=min_height,
                        http_client=http_client,
                    )
            all_candidates.extend(found)
            if len(all_candidates) >= 6:
                break
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                skipped.add(provider)
            continue
        except httpx.HTTPError:
            continue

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


def _filter_local_records(
    records: Iterable[StockRecord],
    query: str,
    stock_root: Path,
    *,
    story_context: str = "",
) -> list[tuple[StockRecord, float]]:
    """Keep existing, subtype-compatible local records ordered by best match first."""
    scored: list[tuple[StockRecord, float]] = []
    for rec in records:
        if not (stock_root / rec.rel_path).is_file():
            continue
        has_verified_meta = bool(
            (rec.description or "").strip() or (rec.tags or "").strip()
        )
        rel = evaluate_candidate_relevance(
            query,
            rec.tags,
            # Do not let legacy mislabeled filenames/query_history spoof subject tokens
            # once tags/description exist (e.g. Milford Police HQ or handcuffs).
            title="" if has_verified_meta else rec.filename,
            description=rec.description,
            query_history="" if has_verified_meta else rec.query_history,
            story_context=story_context,
        )
        if rel.eligible:
            scored.append((rec, rel.score))
    # Prioritize best story/query relevance first; break ties by least recent reuse.
    scored.sort(
        key=lambda pair: (
            -pair[1],
            pair[0].use_count,
            pair[0].last_used_at or "",
        )
    )
    return scored


def _passes_visual_qa(
    image_path: Path,
    beat: ScriptBeat,
    catalog: StockCatalog,
    record_id: int,
    cfg: AppConfig,
    episode_used_ids: set[int],
    *,
    enable_qa: bool,
    enable_vision_qa: bool,
    vision_checker: Optional[VisionQaFn],
) -> bool:
    """Run Task 4.3 QA on a candidate image and mark failures rejected."""
    if not enable_qa:
        return True
    verdict = run_visual_qa(
        image_path,
        query=beat.visual_query,
        on_screen_text=(
            f"{beat.chapter_title or ''} — {beat.on_screen_text or ''}".strip(" —")
        ),
        cfg=cfg,
        enable_vision=enable_vision_qa,
        vision_checker=vision_checker,
    )
    if verdict.description:
        catalog.update_description(record_id, verdict.description)
    if verdict.approved:
        return True
    # Only permanently reject intrinsic quality defects (watermark/mockup/corrupt);
    # keep clean photos usable for future stories whose query/description matches.
    is_intrinsic_defect = (
        verdict.source == "heuristic"
        or verdict.has_watermark
        or verdict.is_mockup_or_cartoon
    )
    if is_intrinsic_defect:
        catalog.mark_rejected(record_id, verdict.reason)
    episode_used_ids.add(record_id)
    return False


def resolve_stock_image_for_beat(
    beat: ScriptBeat,
    catalog: StockCatalog,
    cfg: AppConfig,
    *,
    episode_visuals_dir: Path,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    episode_used_ids: set[int],
    http_client: httpx.Client,
    enable_qa: bool = True,
    enable_vision_qa: bool = True,
    vision_checker: Optional[VisionQaFn] = None,
    rate_limited_providers: Optional[set[str]] = None,
    story_used_ids: Optional[set[int]] = None,
) -> VisualAsset:
    """Resolve one ``stock_photo`` beat with story-switching, relevance & QA."""
    category = infer_stock_category(beat)
    vis_cfg = cfg.channel.visuals
    limited = rate_limited_providers if rate_limited_providers is not None else set()
    story_seen = story_used_ids if story_used_ids is not None else set()
    effective_query = (
        beat.visual_query
        if beat.visual_type == "stock_photo"
        else (beat.chapter_title or beat.visual_query)
    )

    # Step 1: Search local FTS5 pool for best-fitting assets (relevance > novelty).
    local_raw = catalog.search_local(
        effective_query,
        aspect=aspect,
        min_width=min_width,
        min_height=min_height,
        exclude_ids=episode_used_ids,
        cooldown_days=None,
        limit=25,
    )
    story_ctx = f"{beat.chapter_title or ''} {beat.on_screen_text or ''}".strip()
    local_pool = _filter_local_records(
        local_raw, effective_query, catalog.stock_root, story_context=story_ctx
    )

    # Reuse locally whenever enough relevant matches exist (ignoring prior use_count).
    if len(local_pool) >= vis_cfg.min_local_pool_size:
        for chosen_rec, _ in local_pool:
            src_file = catalog.stock_root / chosen_rec.rel_path
            if not _passes_visual_qa(
                src_file,
                beat,
                catalog,
                chosen_rec.id,
                cfg,
                episode_used_ids,
                enable_qa=enable_qa,
                enable_vision_qa=enable_vision_qa,
                vision_checker=vision_checker,
            ):
                continue
            catalog.mark_used(chosen_rec.id)
            episode_used_ids.add(chosen_rec.id)
            story_seen.add(chosen_rec.id)
            return VisualAsset(
                beat_id=beat.beat_id,
                local_path=str(src_file.resolve()),
                provider=chosen_rec.provider,  # type: ignore[arg-type]
                license=chosen_rec.license,
                source_url=chosen_rec.source_url,
                width=chosen_rec.width,
                height=chosen_rec.height,
                catalog_asset_id=chosen_rec.id,
                story_source_url=beat.source_url,
            )

    # Step 2: Local pool is below diversity threshold -> fetch fresh remote stock.
    query_beat = (
        beat
        if effective_query == beat.visual_query
        else (
            beat.model_copy(update={"stock_query": effective_query})
            if beat.visual_type == "stock_photo"
            else beat
        )
    )
    remote_raw = fetch_remote_candidates(
        query_beat,
        cfg,
        aspect=aspect,
        min_width=min_width,
        min_height=min_height,
        http_client=http_client,
        skip_providers=limited,
        query_override=effective_query,
    )
    scored_remote: list[tuple[StockCandidate, float, bool]] = []
    for cand in remote_raw:
        rel = evaluate_candidate_relevance(
            effective_query,
            cand.tags,
            title=cand.title,
            description=cand.description,
            story_context=story_ctx,
        )
        if not rel.eligible:
            continue
        existing = catalog.get_by_provider_asset(cand.provider, cand.provider_asset_id)
        if existing is not None and existing.id in episode_used_ids:
            continue
        if existing is not None and not existing.visual_ok:
            continue
        # Prefer verified original public-domain / official govt / CC photos.
        pd_bonus = 4.0 if cand.provider == "public_domain" else 0.0
        scored_remote.append((cand, rel.score + pd_bonus, existing is None))

    scored_remote.sort(key=lambda item: (-item[1], 0 if item[2] else 1))

    max_remote_attempts = 5
    remote_attempts = 0
    for cand, _, _ in scored_remote:
        if remote_attempts >= max_remote_attempts:
            break
        if cand.provider in limited:
            continue
        remote_attempts += 1
        try:
            dl = http_client.get(cand.image_url)
            if dl.status_code == 429 or b"rate limit" in dl.content[:128].lower():
                # Some providers return HTTP 200/403 text bodies when rate-limited.
                limited.add(cand.provider)
                continue
            dl.raise_for_status()
            target = catalog.target_path(
                category,
                beat.visual_query,
                cand.width,
                cand.height,
                cand.provider,
                cand.provider_asset_id,
                ext="jpg",
            )
            is_pd = cand.provider == "public_domain"
            # Wikimedia PD photos often have 4:3/3:2 ratios; skip strict 16:9 lock.
            pd_aspect: AspectLabel = (
                "any" if is_pd else aspect  # type: ignore[assignment]
            )
            real_w, real_h = _verify_and_save_image(
                dl.content,
                target,
                aspect=pd_aspect,
                min_width=min(min_width, 800) if is_pd else min_width,
                min_height=min(min_height, 600) if is_pd else min_height,
            )
            if target.suffix.lower() != ".jpg" and not target.exists():
                target = target.with_suffix(".png")
            rel_path = target.relative_to(catalog.stock_root).as_posix()
            rec = catalog.register_asset(
                provider=cand.provider,
                provider_asset_id=cand.provider_asset_id,
                category=category,
                rel_path=rel_path,
                width=real_w,
                height=real_h,
                tags=cand.tags,
                description=cand.description or cand.title or cand.tags,
                query=beat.visual_query,
                license_name=cand.license_name,
                source_url=cand.source_url,
            )
            if not _passes_visual_qa(
                target,
                beat,
                catalog,
                rec.id,
                cfg,
                episode_used_ids,
                enable_qa=enable_qa,
                enable_vision_qa=enable_vision_qa,
                vision_checker=vision_checker,
            ):
                continue
            catalog.mark_used(rec.id)
            episode_used_ids.add(rec.id)
            story_seen.add(rec.id)
            return VisualAsset(
                beat_id=beat.beat_id,
                local_path=str(target.resolve()),
                provider=rec.provider,  # type: ignore[arg-type]
                license=rec.license,
                source_url=rec.source_url,
                width=rec.width,
                height=rec.height,
                catalog_asset_id=rec.id,
                story_source_url=beat.source_url,
            )
        except (httpx.HTTPError, ValueError):
            continue

    # Step 3: Allow cross-story reuse only for strict same-query local matches.
    # Never broaden to loose single-word matches; fail closed to a branded card.
    fallback_pool = local_pool
    if not fallback_pool:
        strict_raw = catalog.search_local(
            effective_query,
            aspect=aspect,
            min_width=min_width,
            min_height=min_height,
            exclude_ids=story_seen,
            cooldown_days=None,
            limit=25,
        )
        fallback_pool = _filter_local_records(
            strict_raw,
            effective_query,
            catalog.stock_root,
            story_context=story_ctx,
        )

    for chosen_rec, _ in fallback_pool:
        src_file = catalog.stock_root / chosen_rec.rel_path
        if not _passes_visual_qa(
            src_file,
            beat,
            catalog,
            chosen_rec.id,
            cfg,
            episode_used_ids,
            enable_qa=enable_qa,
            enable_vision_qa=enable_vision_qa,
            vision_checker=vision_checker,
        ):
            continue
        catalog.mark_used(chosen_rec.id)
        episode_used_ids.add(chosen_rec.id)
        story_seen.add(chosen_rec.id)
        return VisualAsset(
            beat_id=beat.beat_id,
            local_path=str(src_file.resolve()),
            provider=chosen_rec.provider,  # type: ignore[arg-type]
            license=chosen_rec.license,
            source_url=chosen_rec.source_url,
            width=chosen_rec.width,
            height=chosen_rec.height,
            catalog_asset_id=chosen_rec.id,
            story_source_url=beat.source_url,
        )

    # Step 4: No compatible stock photo available -> defer safely to branded card.
    w = 1920 if aspect == "16x9" else 1080
    h = 1080 if aspect == "16x9" else 1920
    return VisualAsset(
        beat_id=beat.beat_id,
        local_path=str(episode_visuals_dir / f"{beat.beat_id}.png"),
        provider="local_card",
        license="Original Branded Card",
        source_url="local",
        width=w,
        height=h,
        story_source_url=beat.source_url,
    )


def resolve_visuals_for_episode(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    stock_root: Optional[Path] = None,
    allow_unapproved: bool = False,
    http_client: Optional[httpx.Client] = None,
    enable_qa: bool = True,
    enable_vision_qa: bool = True,
    vision_checker: Optional[VisionQaFn] = None,
) -> tuple[list[VisualAsset], VisualsManifest, Path]:
    """Resolve stock assets, render cards, and write ``visuals/visuals.json``."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    target_dir = output_dir or script_path.parent
    visuals_dir = target_dir / "visuals"
    visuals_dir.mkdir(parents=True, exist_ok=True)
    aspect, min_w, min_h = target_visual_specs(script, cfg)

    resolved_stock_root = stock_root or (cfg.project_root / "assets" / "stock")
    episode_used_ids: set[int] = set()
    story_used_by_id: dict[str, set[int]] = {}
    rate_limited_providers: set[str] = set()
    assets: list[VisualAsset] = []

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0, follow_redirects=True)
    try:
        with StockCatalog(resolved_stock_root) as catalog:
            for beat in script.beats:
                wants_photo = beat.visual_type == "stock_photo"
                if wants_photo:
                    story_key = beat.story_id or beat.beat_id
                    story_seen = story_used_by_id.setdefault(story_key, set())
                    asset = resolve_stock_image_for_beat(
                        beat,
                        catalog,
                        cfg,
                        episode_visuals_dir=visuals_dir,
                        aspect=aspect,
                        min_width=min_w,
                        min_height=min_h,
                        episode_used_ids=episode_used_ids,
                        http_client=client,
                        enable_qa=enable_qa,
                        enable_vision_qa=enable_vision_qa,
                        vision_checker=vision_checker,
                        rate_limited_providers=rate_limited_providers,
                        story_used_ids=story_seen,
                    )
                    if asset.provider == "local_card":
                        cw, ch = render_beat_card(
                            beat,
                            script.style_preset,
                            Path(asset.local_path),
                            cfg,
                        )
                        asset = asset.model_copy(update={"width": cw, "height": ch})
                else:
                    card_path = visuals_dir / f"{beat.beat_id}.png"
                    card_w, card_h = render_beat_card(
                        beat, script.style_preset, card_path, cfg
                    )
                    asset = VisualAsset(
                        beat_id=beat.beat_id,
                        local_path=str(card_path),
                        provider="local_card",
                        license="Original Branded Card",
                        source_url="local",
                        width=card_w,
                        height=card_h,
                        story_source_url=beat.source_url,
                    )
                assets.append(asset)
    finally:
        if owns_client:
            client.close()

    visuals_path = visuals_dir / "visuals.json"
    visuals_manifest = VisualsManifest(
        run_date=script.run_date,
        style_preset=script.style_preset,
        assets=assets,
    )
    visuals_path.write_text(
        visuals_manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    return assets, visuals_manifest, visuals_path


def main() -> None:
    """CLI entrypoint for Stage 4 Task 4.1 visual asset resolution."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 4: Copyright-safe visual asset resolver"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Allow running on script.json before human approval (dev testing only)",
    )
    args = parser.parse_args()

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    script_path = episode_dir / "script.json"

    assets, visuals_manifest, visuals_path = resolve_visuals_for_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        allow_unapproved=args.allow_unapproved,
    )
    stock_count = sum(1 for a in assets if a.provider != "local_card")
    print(
        f"Resolved {len(visuals_manifest.assets)} visual assets ({stock_count} "
        f"stock/PD, {len(assets) - stock_count} local cards) -> {visuals_path}"
    )


if __name__ == "__main__":
    main()
