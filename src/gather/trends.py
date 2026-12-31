"""Trending topic fetching, parsing, matching, and news-search resolution."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import quote_plus

import feedparser
import httpx
from bs4 import BeautifulSoup

from src.config_loader import AppConfig, TrendSource
from src.schemas import StoryItem

from .fetching import (
    DEFAULT_FETCH_WORKERS,
    _fetch_url_text,
    _is_blocked,
    _is_blocked_domain,
    _is_mostly_non_latin,
    _normalize_tokens,
    extract_article_plain_text,
    parse_entry_timestamp,
    story_id_from_url,
    strip_html_text,
)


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
