"""Stage 1 orchestrator (``gather_news``) and CLI entrypoint."""

from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import feedparser
import httpx

from src.config_loader import AppConfig, load_config
from src.schemas import StoriesBundle, StoryItem

from .clustering import cluster_and_rank_stories
from .dedup import apply_cross_day_dedup, load_recent_published_stories
from .fetching import (
    DEFAULT_FETCH_WORKERS,
    _fetch_url_text,
    _is_blocked,
    extract_article_plain_text,
    parse_entry_timestamp,
    resolve_timezone,
    story_id_from_url,
    strip_html_text,
)
from .trends import (
    _fetch_trend_news_items,
    _match_trend_to_story,
    fetch_trending_topics,
)

_LOGGER = logging.getLogger(__name__)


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

    import time

    from src.cli_summary import print_stage_summary

    cfg = load_config()
    parsed_date = date.fromisoformat(args.date) if args.date else None
    t0 = time.monotonic()
    bundle, out_path = gather_news(
        cfg,
        run_date=parsed_date,
        fetch_full_text=args.full_text,
    )
    elapsed = time.monotonic() - t0
    print(f"Gathered {len(bundle.stories)} stories -> {out_path}")
    iso = bundle.run_date.isoformat()
    updates = sum(1 for s in bundle.stories if s.is_update)
    print_stage_summary(
        "gather",
        status="OK" if bundle.stories else "WARN",
        duration_sec=elapsed,
        run_date=iso,
        counts={"stories": len(bundle.stories), "updates": updates},
        warnings=0 if bundle.stories else 1,
        artifact=out_path,
        next_cmd=f"python -m src.pipeline script --date {iso}",
    )
    return 0
