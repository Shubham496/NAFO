"""Stage 1: Curated RSS news gatherer, 24-hour filter, and story clustering.

Fetches text-only headlines, timestamps, and summaries from enabled sources in
``config/sources.yaml``, enforces the strict last-24-hours timezone-aware cutoff,
silently drops blocked keywords, clusters overlapping coverage across outlets,
and writes ``output/YYYY-MM-DD/stories.json`` (``StoriesBundle``).
"""

from __future__ import annotations

import argparse
import difflib
import email.utils
import hashlib
import json
import logging
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote_plus, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import feedparser
import httpx
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config_loader import AppConfig, TrendSource, load_config
from src.schemas import StoriesBundle, StoryItem

_LOGGER = logging.getLogger(__name__)
_EVENT_GROUP_MAX_CANDIDATES = 40
_EVENT_GROUP_MAX_MODELS = 3

# Prebuilt offsets avoid tzdata failures on minimal Windows/CI Python installs.
_BUILTIN_OFFSETS: dict[str, timezone] = {
    "UTC": timezone.utc,
    "Etc/UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
    "Asia/Calcutta": timezone(timedelta(hours=5, minutes=30)),
}
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_UPDATE_MARKER_RE = re.compile(
    r"\b(?:day\s+\d+|updated?|arrest(?:ed|s)?|resigns?|dies|died|verdict|"
    r"suspend(?:ed|s)?|enters?|lift(?:ed|s)?|approv(?:ed|es)?|reject(?:ed|s)?|"
    r"launch(?:ed|es)?|returns?|reach(?:ed|es)?|confirms?|confirmed)\b",
    re.IGNORECASE,
)
DEFAULT_FETCH_WORKERS = 5
_MAX_FUTURE_SKEW = timedelta(minutes=5)
_IST_SUFFIX_RE = re.compile(r"\s*\bIST\s*$", re.IGNORECASE)
_IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _fetch_url_text(client: httpx.Client, url: str) -> Optional[str]:
    """Fetch URL body text, returning ``None`` on timeout or HTTP error."""
    try:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text
    except Exception as exc:
        _LOGGER.warning("Feed/URL fetch failed for %s: %s", url, exc)
        return None


def resolve_timezone(tz_name: str) -> tzinfo:
    """Resolve an IANA timezone name with safe fallbacks for minimal Windows."""
    if tz_name in _BUILTIN_OFFSETS:
        return _BUILTIN_OFFSETS[tz_name]
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unsupported timezone without tzdata: {tz_name!r}") from exc


def strip_html_text(raw_html: str) -> str:
    """Extract clean plain text from HTML without keeping tags or image links."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    # Strip embedded media tags so gather never saves or scrapes article images.
    for tag in soup(["script", "style", "img", "noscript"]):
        tag.decompose()
    return " ".join(soup.get_text(" ", strip=True).split())


def parse_entry_timestamp(
    entry: Any,
    *,
    now_utc: Optional[datetime] = None,
    max_future_skew: timedelta = _MAX_FUTURE_SKEW,
) -> Optional[datetime]:
    """Parse an RSS/Atom entry timestamp into a timezone-aware UTC datetime."""
    parsed_dt: Optional[datetime] = None
    for key in ("published", "updated"):
        raw = entry.get(key)
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
            has_ist = bool(_IST_SUFFIX_RE.search(text))
            rfc_text = _IST_SUFFIX_RE.sub(" +0530", text) if has_ist else text
            try:
                dt = email.utils.parsedate_to_datetime(rfc_text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_IST_TZ if has_ist else timezone.utc)
                parsed_dt = dt.astimezone(timezone.utc)
                break
            except (TypeError, ValueError):
                pass
            try:
                if has_ist:
                    iso_text = _IST_SUFFIX_RE.sub("+05:30", text)
                elif text.endswith("Z"):
                    iso_text = text[:-1] + "+00:00"
                else:
                    iso_text = text
                dt = datetime.fromisoformat(iso_text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_IST_TZ if has_ist else timezone.utc)
                parsed_dt = dt.astimezone(timezone.utc)
                break
            except ValueError:
                pass

    if parsed_dt is None:
        for key in ("published_parsed", "updated_parsed"):
            parsed = entry.get(key)
            if parsed is not None:
                try:
                    parsed_dt = datetime(*parsed[:6], tzinfo=timezone.utc)
                    break
                except (TypeError, ValueError):
                    pass

    if parsed_dt is None:
        return None
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if parsed_dt > ref_now + max_future_skew:
        _LOGGER.warning(
            "Dropping entry with future timestamp %s (now=%s)",
            parsed_dt.isoformat(),
            ref_now.isoformat(),
        )
        return None
    return parsed_dt


def story_id_from_url(url: str) -> str:
    """Generate a deterministic 12-char story ID from a canonical URL."""
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:12]


def _normalize_tokens(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens of length >= 3 for matching."""
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 3]


def title_similarity(title_a: str, title_b: str) -> float:
    """Compute similarity in [0, 1] using sequence ratio and token Jaccard."""
    norm_a = " ".join(_normalize_tokens(title_a))
    norm_b = " ".join(_normalize_tokens(title_b))
    if not norm_a or not norm_b:
        return 0.0
    seq = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
    set_a, set_b = set(norm_a.split()), set(norm_b.split())
    union = set_a | set_b
    jaccard = len(set_a & set_b) / float(len(union)) if union else 0.0
    # Take the stricter signal (max) so reordered headlines still deduplicate.
    return max(seq, jaccard)


def extract_article_plain_text(
    url: str,
    client: httpx.Client,
    max_chars: int = 3500,
) -> str:
    """Fetch an article URL and extract plain paragraph text (no images)."""
    try:
        resp = client.get(url, timeout=10.0)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "img"]):
            tag.decompose()
        paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        clean = [
            p
            for p in paras
            if len(p) > 40
            and "subscribe" not in p.lower()
            and "cookie" not in p.lower()
        ]
        # Cap paragraphs and chars to keep downstream scriptwriter prompts bounded.
        return "\n".join(clean[:18])[:max_chars]
    except Exception:
        return ""


def _blocked_keyword_match(text: str, blocked_keywords: list[str]) -> Optional[str]:
    """Return the first whole-word/phrase blocked keyword match (simple plurals)."""
    lowered = text.lower()
    for raw_kw in blocked_keywords:
        kw = raw_kw.strip().lower()
        if not kw:
            continue
        parts = kw.split()
        last = parts[-1]
        if len(last) > 2 and last.endswith("y") and last[-2] not in "aeiou":
            last_pat = re.escape(last[:-1]) + r"(?:y|ies)"
        else:
            last_pat = re.escape(last) + r"(?:s|es)?"
        body_pats = [re.escape(p) for p in parts[:-1]] + [last_pat]
        pattern = r"(?<![a-z0-9])" + r"\s+".join(body_pats) + r"(?![a-z0-9])"
        if re.search(pattern, lowered):
            return raw_kw.strip()
    return None


def _is_blocked(title: str, summary: str, blocked_keywords: list[str]) -> bool:
    """Return True when any exclusion keyword matches on word/phrase boundaries."""
    if not blocked_keywords:
        return False
    matched = _blocked_keyword_match(f"{title} {summary}", blocked_keywords)
    if matched is not None:
        _LOGGER.info(
            "Dropped story/topic matching blocked keyword %r: %s",
            matched,
            title[:120],
        )
        return True
    return False


def _is_mostly_non_latin(text: str, threshold: float = 0.3) -> bool:
    """Return True when non-Latin script letters exceed ``threshold`` share."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    non_latin = sum(1 for ch in letters if ord(ch) > 0x024F)
    return (non_latin / float(len(letters))) >= threshold


def _is_blocked_domain(url: str, source_name: str, blocked_domains: list[str]) -> bool:
    """Return True if URL host or Google News source matches a blocked domain."""
    if not blocked_domains:
        return False
    host = urlparse(url).netloc.lower().lstrip("www.")
    norm_source = re.sub(r"[^a-z0-9]+", "", (source_name or "").lower())
    for raw_dom in blocked_domains:
        dom = raw_dom.strip().lower().lstrip("www.")
        if not dom:
            continue
        if host == dom or host.endswith(f".{dom}"):
            return True
        # news.google.com wraps target URLs, so match source label against domain root.
        dom_root = re.sub(r"[^a-z0-9]+", "", dom.split(".")[0])
        if host == "news.google.com" and len(dom_root) >= 5 and dom_root in norm_source:
            return True
    return False


@dataclass
class TrendingTopic:
    """Normalized clean trending topic from Twitter/X or Google Trends."""

    topic: str
    query: str
    region: str
    source_name: str
    rank: int
    tokens: tuple[str, ...]
    related_items: list[tuple[str, str, str, Optional[datetime]]] = field(
        default_factory=list
    )


def _normalize_trend_topic(raw: str) -> str:
    """Strip hashtags/underscores and split CamelCase into a readable query."""
    cleaned = raw.strip().lstrip("#").replace("_", " ")
    cleaned = re.sub(r"([a-z])([A-Z])", r"\1 \2", cleaned)
    cleaned = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", cleaned)
    return " ".join(cleaned.split())


def _build_trending_topic(
    raw_topic: str,
    src: TrendSource,
    rank: int,
    blocked: list[str],
    related_items: Optional[list[tuple[str, str, str, Optional[datetime]]]] = None,
    *,
    require_latin_script: bool = True,
) -> Optional[TrendingTopic]:
    """Normalize and keyword-filter a raw trend entry into a ``TrendingTopic``."""
    query = _normalize_trend_topic(raw_topic)
    if not query:
        return None
    if require_latin_script and _is_mostly_non_latin(query):
        return None
    rel_blob = " ".join(item[0] for item in (related_items or []))
    if _is_blocked(f"{raw_topic} {query}", rel_blob, blocked):
        return None
    tokens = tuple(dict.fromkeys(_normalize_tokens(query)))
    return TrendingTopic(
        topic=raw_topic.strip(),
        query=query,
        region=src.region.upper(),
        source_name=src.name,
        rank=rank,
        tokens=tokens,
        related_items=related_items or [],
    )


def _parse_trends24_html(
    html: str,
    src: TrendSource,
    blocked: list[str],
    limit: int,
    *,
    require_latin_script: bool = True,
) -> list[TrendingTopic]:
    """Parse deduplicated trending topic links from trends24 HTML cards."""
    soup = BeautifulSoup(html, "html.parser")
    links = soup.select("ol.trend-card__list li a")
    if not links:
        links = soup.select(".trend-card__list a")
    topics: list[TrendingTopic] = []
    seen: set[str] = set()
    for link in links:
        raw = link.get_text(" ", strip=True)
        key = raw.lower()
        if not raw or key in seen:
            continue
        seen.add(key)
        item = _build_trending_topic(
            raw,
            src,
            len(topics) + 1,
            blocked,
            require_latin_script=require_latin_script,
        )
        if item is not None:
            topics.append(item)
            if len(topics) >= limit:
                break
    return topics


def _parse_google_trends_rss(
    xml_text: str,
    src: TrendSource,
    blocked: list[str],
    limit: int,
    *,
    require_latin_script: bool = True,
    now_utc: Optional[datetime] = None,
) -> list[TrendingTopic]:
    """Parse Google Trends RSS entries and attach their linked ``ht_news`` item."""
    feed = feedparser.parse(xml_text)
    topics: list[TrendingTopic] = []
    for entry in getattr(feed, "entries", []):
        raw = strip_html_text(str(entry.get("title") or ""))
        if not raw:
            continue
        pub_dt = parse_entry_timestamp(entry, now_utc=now_utc)
        rel_title = strip_html_text(str(entry.get("ht_news_item_title") or ""))
        rel_url = str(entry.get("ht_news_item_url") or "").strip()
        rel_source = str(entry.get("ht_news_item_source") or src.name).strip()
        related = (
            [(rel_title, rel_url, rel_source, pub_dt)] if rel_title and rel_url else []
        )
        item = _build_trending_topic(
            raw,
            src,
            len(topics) + 1,
            blocked,
            related_items=related,
            require_latin_script=require_latin_script,
        )
        if item is not None:
            topics.append(item)
            if len(topics) >= limit:
                break
    return topics


def fetch_trending_topics(
    cfg: AppConfig,
    client: httpx.Client,
    *,
    max_workers: int = DEFAULT_FETCH_WORKERS,
    now_utc: Optional[datetime] = None,
) -> list[TrendingTopic]:
    """Fetch and filter trending topics (India prioritized, no celeb/gossip)."""
    trends_cfg = cfg.sources.trends
    blocked = [
        *cfg.sources.filtering.blocked_keywords,
        *trends_cfg.blocked_keywords,
    ]
    req_latin = trends_cfg.require_latin_script
    limit = trends_cfg.max_trends_per_source
    collected: list[TrendingTopic] = []
    seen_queries: set[str] = set()
    sources = list(cfg.sources.enabled_trend_sources)
    if not sources:
        return []
    workers = max(1, min(max_workers, len(sources)))
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            texts = list(
                pool.map(lambda s: _fetch_url_text(client, str(s.url)), sources)
            )
    else:
        texts = [_fetch_url_text(client, str(s.url)) for s in sources]

    for src, body in zip(sources, texts):
        if body is None:
            continue
        if src.kind == "trends24":
            parsed = _parse_trends24_html(
                body, src, blocked, limit, require_latin_script=req_latin
            )
        else:
            parsed = _parse_google_trends_rss(
                body,
                src,
                blocked,
                limit,
                require_latin_script=req_latin,
                now_utc=now_utc,
            )

        for topic in parsed:
            key = topic.query.lower()
            if key not in seen_queries:
                seen_queries.add(key)
                collected.append(topic)

    return sorted(
        collected,
        key=lambda t: (0 if t.region == "IN" else 1, t.rank),
    )


def _match_trend_to_story(
    title: str, summary: str, trends: list[TrendingTopic]
) -> Optional[TrendingTopic]:
    """Match a gathered story to the highest-priority overlapping trend topic."""
    blob = f"{title} {summary}".lower()
    story_tokens = set(_normalize_tokens(blob))
    for trend in trends:
        q_lower = trend.query.lower()
        if len(q_lower) >= 4 and q_lower in blob:
            return trend
        if not trend.tokens:
            continue
        overlap = story_tokens & set(trend.tokens)
        # Single-token trends require length >= 5 to avoid short generic false hits.
        if len(overlap) >= 2 or (
            len(trend.tokens) == 1
            and len(trend.tokens[0]) >= 5
            and trend.tokens[0] in story_tokens
        ):
            return trend
    return None


def _fetch_trend_news_items(
    trend: TrendingTopic,
    cfg: AppConfig,
    client: httpx.Client,
    cutoff_utc: datetime,
    fetch_full_text: bool,
    *,
    now_utc: Optional[datetime] = None,
) -> list[StoryItem]:
    """Resolve fact-grounded 24h news articles matching a clean trending topic."""
    trends_cfg = cfg.sources.trends
    blocked = [
        *cfg.sources.filtering.blocked_keywords,
        *trends_cfg.blocked_keywords,
    ]
    blocked_domains = trends_cfg.blocked_domains
    req_latin = trends_cfg.require_latin_script
    category = "india" if trend.region == "IN" else "general"
    results: list[StoryItem] = []
    seen_urls: set[str] = set()

    for rel_title, rel_url, rel_source, pub_dt in trend.related_items:
        if pub_dt is None or pub_dt < cutoff_utc or rel_url in seen_urls:
            continue
        if _is_blocked_domain(rel_url, rel_source, blocked_domains):
            continue
        if req_latin and _is_mostly_non_latin(rel_title):
            continue
        if _is_blocked(rel_title, "", blocked):
            continue
        summary = extract_article_plain_text(rel_url, client) if fetch_full_text else ""
        if _is_blocked(rel_title, summary, blocked):
            continue
        try:
            results.append(
                StoryItem(
                    id=story_id_from_url(rel_url),
                    title=rel_title,
                    source_name=rel_source or trend.source_name,
                    url=rel_url,  # type: ignore[arg-type]
                    published_at=pub_dt,
                    category=category,
                    trust_tier=2,
                    summary_text=summary,
                    trending_topic=trend.topic,
                    trending_region=trend.region,
                    trend_rank=trend.rank,
                )
            )
            seen_urls.add(rel_url)
        except Exception:
            continue
        if len(results) >= 1:
            return results

    tmpl = cfg.sources.trends.news_search_url_template
    if not tmpl:
        return results
    search_url = tmpl.format(query=quote_plus(trend.query))
    try:
        resp = client.get(search_url)
        resp.raise_for_status()
    except Exception:
        return results

    feed = feedparser.parse(resp.text)
    for entry in getattr(feed, "entries", []):
        pub_dt = parse_entry_timestamp(entry, now_utc=now_utc)
        if pub_dt is None or pub_dt < cutoff_utc:
            continue
        title = strip_html_text(str(entry.get("title") or ""))
        link = str(entry.get("link") or "").strip()
        if not title or not link or link in seen_urls:
            continue
        raw_sum = str(entry.get("summary") or entry.get("description") or "")
        summary = strip_html_text(raw_sum)
        source_obj = entry.get("source")
        src_title = (
            str(source_obj.get("title") or "").strip()
            if isinstance(source_obj, dict)
            else ""
        )
        if _is_blocked_domain(link, src_title, blocked_domains):
            continue
        if req_latin and _is_mostly_non_latin(title):
            continue
        if _is_blocked(title, summary, blocked):
            continue
        if fetch_full_text and len(summary) < 400:
            body = extract_article_plain_text(link, client)
            if body:
                summary = body
        try:
            results.append(
                StoryItem(
                    id=story_id_from_url(link),
                    title=title,
                    source_name=src_title or f"{trend.source_name} News",
                    url=link,  # type: ignore[arg-type]
                    published_at=pub_dt,
                    category=category,
                    trust_tier=2,
                    summary_text=summary,
                    trending_topic=trend.topic,
                    trending_region=trend.region,
                    trend_rank=trend.rank,
                )
            )
            seen_urls.add(link)
        except Exception:
            continue
        if len(results) >= 1:
            break
    return results


class _EventClusterGroup(BaseModel):
    """One real-world news event represented by candidate indices."""

    indices: list[int] = Field(min_length=1)
    event_label: str = ""


class _EventGroupingResponse(BaseModel):
    """Structured event-grouping response returned by Gemini."""

    groups: list[_EventClusterGroup] = Field(min_length=1)


EventGrouperFn = Callable[[list[StoryItem], AppConfig], Optional[list[list[int]]]]


def _merge_cluster_member(head: StoryItem, candidate: StoryItem) -> None:
    """Merge corroborating URLs, richer summary, and trend metadata into ``head``."""
    existing_urls: set[str] = {str(head.url)} | {str(u) for u in head.cluster_sources}
    for url in (candidate.url, *candidate.cluster_sources):
        url_str = str(url)
        if url_str not in existing_urls:
            head.cluster_sources = list(head.cluster_sources) + [url]
            existing_urls.add(url_str)
    if len(candidate.summary_text) > len(head.summary_text):
        head.summary_text = candidate.summary_text
    if candidate.trending_topic and (
        not head.trending_topic
        or (
            (candidate.trending_region or "").upper() == "IN"
            and (head.trending_region or "").upper() != "IN"
        )
    ):
        head.trending_topic = candidate.trending_topic
        head.trending_region = candidate.trending_region
        head.trend_rank = candidate.trend_rank


def _is_transient_grouping_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return True
    msg = f"{type(exc).__name__} {exc}".upper()
    return any(
        tok in msg
        for tok in ("429", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "TIMEOUT")
    )


def group_stories_by_event_gemini(
    candidates: list[StoryItem],
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    timeout_sec: float = 30.0,
) -> Optional[list[list[int]]]:
    """Group top candidate stories into distinct real-world events via 1 Gemini call.

    Returns ``None`` on API error or missing credentials so callers can fall back
    cleanly to deterministic ``title_similarity`` clusters.
    """
    if len(candidates) < 2:
        return None
    if client is None and not cfg.env.get_secret("GEMINI_API_KEY"):
        return None

    active_client = client
    if active_client is None:
        http_client = httpx.Client(timeout=timeout_sec)
        active_client = genai.Client(
            api_key=cfg.env.require_gemini_key(),
            http_options=types.HttpOptions(
                timeout=max(1, int(timeout_sec * 1000)),
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_client=http_client,
            ),
        )

    lines = []
    for idx, item in enumerate(candidates):
        snippet = " ".join((item.summary_text or "").split())[:160]
        line = f"{idx}. [{item.source_name}] {item.title}"
        if snippet:
            line += f" — {snippet}"
        lines.append(line)

    prompt = (
        "Group these news articles by the SAME underlying real-world event.\n"
        "Rules:\n"
        "1. Merge articles covering the same event: alternate headlines, advisories, "
        "follow-ups, reactions, live updates, and different angles of that event.\n"
        "2. Keep DIFFERENT events SEPARATE even if they share a person, country, "
        "state, or institution (e.g., Trump Cuba strike != Trump chip export bill; "
        "Parliament tribal debate != Tobacco Board bill != Rajya Sabha walkout; "
        "Tamil Nadu fishermen != Mekedatu dam != bus collision).\n"
        "3. Put each 0-based index in at most one group. Single-article events are "
        "allowed as 1-index groups.\n\n" + "\n".join(lines)
    )

    primary = cfg.channel.scripting.model.strip()
    fallbacks = getattr(cfg.channel.scripting, "fallback_models", ()) or ()
    models = list(
        dict.fromkeys(m for m in [primary, *(f.strip() for f in fallbacks)] if m)
    )[:_EVENT_GROUP_MAX_MODELS]
    if not models:
        return None

    for idx, model_name in enumerate(models):
        try:
            response = active_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=_EventGroupingResponse,
                ),
            )
            raw = (getattr(response, "text", None) or "").strip()
            if not raw:
                raise ValueError("Gemini event grouper returned empty response")
            parsed = _EventGroupingResponse.model_validate_json(raw)
            return [g.indices for g in parsed.groups]
        except Exception as exc:
            if idx + 1 < len(models) and _is_transient_grouping_error(exc):
                continue
            _LOGGER.warning(
                "Event grouping via Gemini failed (%s: %s); keeping title clusters",
                type(exc).__name__,
                exc,
            )
            return None
    return None


def cluster_and_rank_stories(
    items: list[StoryItem],
    similarity_threshold: float,
    now_utc: datetime,
    *,
    cfg: Optional[AppConfig] = None,
    event_grouper: Optional[EventGrouperFn] = None,
    gemini_client: Optional[genai.Client] = None,
) -> list[StoryItem]:
    """Deduplicate overlapping stories into clusters and rank by tier/recency."""
    # Process higher-trust and newer items first so they become cluster heads.
    ordered = sorted(
        items,
        key=lambda item: (item.trust_tier, -item.published_at.timestamp()),
    )
    clusters: list[StoryItem] = []

    for candidate in ordered:
        matched_head: Optional[StoryItem] = None
        for head in clusters:
            if (
                str(candidate.url) == str(head.url)
                or title_similarity(candidate.title, head.title) >= similarity_threshold
            ):
                matched_head = head
                break

        if matched_head is None:
            clusters.append(candidate.model_copy(deep=True))
            continue

        _merge_cluster_member(matched_head, candidate)

    def _rank_key(item: StoryItem) -> tuple[float, float]:
        age_hours = max(0.0, (now_utc - item.published_at).total_seconds() / 3600.0)
        # Cap corroboration bonus at 3 outlets so wire-syndicated floods don't dominate.
        corroboration_score = min(len(item.cluster_sources), 3) * 1.5
        trust_score = (6 - item.trust_tier) * 2.0
        recency_score = max(0.0, 24.0 - age_hours) * 0.25
        trend_boost = 0.0
        if item.trending_topic:
            trend_boost = 6.0 if (item.trending_region or "").upper() == "IN" else 3.0
        total_score = corroboration_score + trust_score + recency_score + trend_boost
        return (-total_score, -item.published_at.timestamp())

    ranked = sorted(clusters, key=_rank_key)

    should_group = len(ranked) >= 2 and (
        event_grouper is not None
        or (
            cfg is not None
            and (
                gemini_client is not None or bool(cfg.env.get_secret("GEMINI_API_KEY"))
            )
        )
    )
    if should_group:
        top_slice = ranked[:_EVENT_GROUP_MAX_CANDIDATES]
        tail_slice = ranked[_EVENT_GROUP_MAX_CANDIDATES:]
        groups: Optional[list[list[int]]] = None
        try:
            if event_grouper is not None:
                assert cfg is not None
                groups = event_grouper(top_slice, cfg)
            elif cfg is not None:
                groups = group_stories_by_event_gemini(
                    top_slice, cfg, client=gemini_client
                )
        except Exception as exc:
            _LOGGER.warning(
                "Event grouper raised %s: %s; keeping title clusters",
                type(exc).__name__,
                exc,
            )
            groups = None

        if groups is not None:
            merged_top: list[StoryItem] = []
            seen: set[int] = set()
            n_top = len(top_slice)
            for raw_group in groups:
                valid = [
                    i
                    for i in dict.fromkeys(raw_group)
                    if isinstance(i, int) and 0 <= i < n_top and i not in seen
                ]
                if not valid:
                    continue
                # Preserve highest-ranked cluster member as representative head.
                valid.sort()
                head = top_slice[valid[0]]
                seen.add(valid[0])
                for member_idx in valid[1:]:
                    _merge_cluster_member(head, top_slice[member_idx])
                    seen.add(member_idx)
                merged_top.append(head)
            for i in range(n_top):
                if i not in seen:
                    merged_top.append(top_slice[i])
            ranked = sorted(merged_top + tail_slice, key=_rank_key)

    return ranked


def _extract_numbers(text: str) -> set[str]:
    return set(_NUMBER_RE.findall(text))


def _summary_hash(summary_text: str) -> Optional[str]:
    cleaned = summary_text.strip()
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def load_recent_published_stories(
    cfg: AppConfig, target_date: date, lookback_days: int
) -> list[dict[str, Any]]:
    """Load prior-day ``published_stories`` rows without creating a new DB."""
    if lookback_days <= 0:
        return []
    db_path = cfg.project_root / "logs" / "run_logs.db"
    if not db_path.is_file():
        return []
    min_date = (target_date - timedelta(days=lookback_days)).isoformat()
    max_date = target_date.isoformat()
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """
                SELECT episode_date, url, title, summary_hash,
                       key_numbers_json, status
                  FROM published_stories
                 WHERE episode_date >= ? AND episode_date < ?
                   AND status = 'published'
                 ORDER BY episode_date DESC
                """,
                (min_date, max_date),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def apply_cross_day_dedup(
    items: list[StoryItem],
    recent_rows: list[dict[str, Any]],
    similarity_threshold: float,
) -> list[StoryItem]:
    """Drop unchanged repeats from prior days and flag follow-ups ``is_update``."""
    if not recent_rows:
        return items
    kept: list[StoryItem] = []
    for item in items:
        item_url = str(item.url).strip()
        matched: Optional[dict[str, Any]] = None
        same_url = False
        for row in recent_rows:
            row_url = str(row.get("url") or "").strip()
            if row_url and item_url == row_url:
                matched = row
                same_url = True
                break
            row_title = str(row.get("title") or "")
            if row_title and title_similarity(item.title, row_title) >= (
                similarity_threshold
            ):
                matched = row
                break
        if matched is None:
            kept.append(item)
            continue

        try:
            old_nums = set(json.loads(matched.get("key_numbers_json") or "[]"))
        except (TypeError, json.JSONDecodeError):
            old_nums = set()
        new_nums = _extract_numbers(f"{item.title} {item.summary_text}")
        has_new_numbers = bool(new_nums - old_nums)

        old_markers = {
            m.lower()
            for m in _UPDATE_MARKER_RE.findall(str(matched.get("title") or ""))
        }
        new_markers = {m.lower() for m in _UPDATE_MARKER_RE.findall(item.title)}
        has_new_markers = bool(new_markers - old_markers)

        if same_url:
            old_hash = matched.get("summary_hash")
            new_hash = _summary_hash(item.summary_text)
            summary_changed = bool(old_hash and new_hash and new_hash != old_hash)
            is_genuine_update = (summary_changed and has_new_numbers) or has_new_markers
        else:
            is_genuine_update = has_new_numbers or has_new_markers

        if is_genuine_update:
            updated = item.model_copy(update={"is_update": True})
            kept.append(updated)
    return kept


def gather_news(
    cfg: AppConfig,
    *,
    run_date: Optional[date] = None,
    now_utc: Optional[datetime] = None,
    http_client: Optional[httpx.Client] = None,
    fetch_full_text: bool = False,
    recent_published: Optional[list[dict[str, Any]]] = None,
    max_workers: int = DEFAULT_FETCH_WORKERS,
) -> tuple[StoriesBundle, Path]:
    """Fetch, filter (<=24h), deduplicate, rank, and save ``stories.json``."""
    resolved_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    tz = resolve_timezone(cfg.channel.channel.timezone)
    target_date = run_date or resolved_now.astimezone(tz).date()

    # Hard-cap lookback at 24h to uphold the daily production SLA invariant.
    lookback_hours = min(
        cfg.sources.filtering.max_age_hours,
        cfg.channel.channel.lookback_hours,
        24,
    )
    cutoff_utc = resolved_now - timedelta(hours=lookback_hours)
    blocked = cfg.sources.filtering.blocked_keywords

    own_client = http_client is None
    client = http_client or httpx.Client(
        timeout=12.0,
        follow_redirects=True,
        headers={"User-Agent": "TubeProject/1.0"},
    )
    raw_items: list[StoryItem] = []
    workers = max(1, max_workers)

    try:
        enabled_sources = list(cfg.sources.enabled_sources)
        if len(enabled_sources) > 1 and workers > 1:
            with ThreadPoolExecutor(
                max_workers=min(workers, len(enabled_sources))
            ) as pool:
                feed_texts = list(
                    pool.map(
                        lambda s: _fetch_url_text(client, str(s.url)), enabled_sources
                    )
                )
        else:
            feed_texts = [_fetch_url_text(client, str(s.url)) for s in enabled_sources]

        candidates: list[dict[str, Any]] = []
        urls_for_body: list[str] = []
        seen_body_urls: set[str] = set()
        failed_feeds = 0
        for src, feed_text in zip(enabled_sources, feed_texts):
            if feed_text is None:
                failed_feeds += 1
                _LOGGER.warning(
                    "Skipping feed %s (fetch failed: %s)", src.name, src.url
                )
                continue
            feed = feedparser.parse(feed_text)
            for entry in getattr(feed, "entries", []):
                pub_dt = parse_entry_timestamp(entry, now_utc=resolved_now)
                if pub_dt is None or pub_dt < cutoff_utc:
                    continue

                title = strip_html_text(str(entry.get("title") or ""))
                link = str(entry.get("link") or "").strip()
                if not title or not link:
                    continue

                raw_sum = str(entry.get("summary") or entry.get("description") or "")
                summary = strip_html_text(raw_sum)
                if _is_blocked(title, summary, blocked):
                    continue

                if (
                    fetch_full_text
                    and len(summary) < 400
                    and link not in seen_body_urls
                ):
                    seen_body_urls.add(link)
                    urls_for_body.append(link)
                candidates.append(
                    {
                        "title": title,
                        "link": link,
                        "pub_dt": pub_dt,
                        "summary": summary,
                        "source_name": src.name,
                        "category": src.category,
                        "trust_tier": src.trust_tier,
                    }
                )

        body_by_url: dict[str, str] = {}
        if urls_for_body:
            if len(urls_for_body) > 1 and workers > 1:
                with ThreadPoolExecutor(
                    max_workers=min(workers, len(urls_for_body))
                ) as pool:
                    bodies = list(
                        pool.map(
                            lambda u: extract_article_plain_text(u, client),
                            urls_for_body,
                        )
                    )
            else:
                bodies = [extract_article_plain_text(u, client) for u in urls_for_body]
            body_by_url = {
                url: body for url, body in zip(urls_for_body, bodies) if body
            }

        for cand in candidates:
            link = cand["link"]
            summary = cand["summary"]
            if fetch_full_text and len(summary) < 400 and link in body_by_url:
                summary = body_by_url[link]
            try:
                item = StoryItem(
                    id=story_id_from_url(link),
                    title=cand["title"],
                    source_name=cand["source_name"],
                    url=link,  # type: ignore[arg-type]
                    published_at=cand["pub_dt"],
                    category=cand["category"],
                    trust_tier=cand["trust_tier"],
                    summary_text=summary,
                )
            except Exception:
                continue
            raw_items.append(item)

        if cfg.sources.enabled_trend_sources:
            trends = fetch_trending_topics(
                cfg, client, max_workers=workers, now_utc=resolved_now
            )
            covered_queries: set[str] = set()
            for item in raw_items:
                matched = _match_trend_to_story(item.title, item.summary_text, trends)
                if matched is not None:
                    item.trending_topic = matched.topic
                    item.trending_region = matched.region
                    item.trend_rank = matched.rank
                    covered_queries.add(matched.query.lower())

            pending_trends = []
            max_queries = cfg.sources.trends.max_news_queries
            for trend in trends:
                if len(pending_trends) >= max_queries:
                    break
                # Only fetch extra news searches for trends not already covered by RSS.
                if trend.query.lower() in covered_queries:
                    continue
                pending_trends.append(trend)

            if len(pending_trends) > 1 and workers > 1:
                with ThreadPoolExecutor(
                    max_workers=min(workers, len(pending_trends))
                ) as pool:
                    trend_batches = list(
                        pool.map(
                            lambda t: _fetch_trend_news_items(
                                t,
                                cfg,
                                client,
                                cutoff_utc,
                                fetch_full_text,
                                now_utc=resolved_now,
                            ),
                            pending_trends,
                        )
                    )
            else:
                trend_batches = [
                    _fetch_trend_news_items(
                        t,
                        cfg,
                        client,
                        cutoff_utc,
                        fetch_full_text,
                        now_utc=resolved_now,
                    )
                    for t in pending_trends
                ]
            for batch in trend_batches:
                raw_items.extend(batch)
    finally:
        if own_client:
            client.close()

    ranked = cluster_and_rank_stories(
        raw_items,
        similarity_threshold=cfg.sources.filtering.dedup_similarity_threshold,
        now_utc=resolved_now,
        cfg=cfg,
    )
    if cfg.sources.filtering.cross_day_dedup_enabled:
        history = (
            recent_published
            if recent_published is not None
            else load_recent_published_stories(
                cfg,
                target_date,
                cfg.sources.filtering.cross_day_dedup_days,
            )
        )
        ranked = apply_cross_day_dedup(
            ranked,
            history,
            cfg.sources.filtering.dedup_similarity_threshold,
        )
    bundle = StoriesBundle(
        run_date=target_date,
        cutoff_utc=cutoff_utc,
        stories=ranked,
    )
    out_dir = cfg.project_root / "output" / target_date.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "stories.json"
    if not ranked and out_path.is_file():
        _LOGGER.warning(
            "Gathered 0 stories (%d/%d feeds failed); "
            "refusing to overwrite existing %s",
            failed_feeds,
            len(enabled_sources),
            out_path,
        )
        return bundle, out_path
    out_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
    return bundle, out_path


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entry point for Stage 1 news gathering."""
    parser = argparse.ArgumentParser(description="TubeProject Stage 1: Gather RSS news")
    parser.add_argument("--date", help="Override episode run date (YYYY-MM-DD)")
    parser.add_argument(
        "--full-text",
        action="store_true",
        help="Fetch plain paragraph text from article URLs when summary is short",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    parsed_date = date.fromisoformat(args.date) if args.date else None
    bundle, out_path = gather_news(
        cfg,
        run_date=parsed_date,
        fetch_full_text=args.full_text,
    )
    print(f"Gathered {len(bundle.stories)} stories -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
