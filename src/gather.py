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
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import feedparser
import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl

from src.config_loader import AppConfig, load_config
from src.schemas import StoriesBundle, StoryItem

_BUILTIN_OFFSETS: dict[str, timezone] = {
    "UTC": timezone.utc,
    "Etc/UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
    "Asia/Calcutta": timezone(timedelta(hours=5, minutes=30)),
}
_TOKEN_RE = re.compile(r"[a-z0-9]+")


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
    for tag in soup(["script", "style", "img", "noscript"]):
        tag.decompose()
    return " ".join(soup.get_text(" ", strip=True).split())


def parse_entry_timestamp(entry: Any) -> Optional[datetime]:
    """Parse an RSS/Atom entry timestamp into a timezone-aware UTC datetime."""
    for key in ("published", "updated"):
        raw = entry.get(key)
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
            try:
                dt = email.utils.parsedate_to_datetime(text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (TypeError, ValueError):
                pass
            try:
                iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
                dt = datetime.fromisoformat(iso_text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except ValueError:
                pass

    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed is not None:
            try:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def story_id_from_url(url: str) -> str:
    """Generate a deterministic 12-char story ID from a canonical URL."""
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:12]


def _normalize_tokens(text: str) -> list[str]:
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
        return "\n".join(clean[:18])[:max_chars]
    except Exception:
        return ""


def _is_blocked(title: str, summary: str, blocked_keywords: list[str]) -> bool:
    if not blocked_keywords:
        return False
    blob = f"{title} {summary}".lower()
    return any(kw.lower() in blob for kw in blocked_keywords if kw.strip())


def cluster_and_rank_stories(
    items: list[StoryItem],
    similarity_threshold: float,
    now_utc: datetime,
) -> list[StoryItem]:
    """Deduplicate overlapping stories into clusters and rank by tier/recency."""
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

        existing_urls: set[str] = {str(matched_head.url)} | {
            str(u) for u in matched_head.cluster_sources
        }
        cand_url = str(candidate.url)
        if cand_url not in existing_urls:
            updated_sources: list[HttpUrl] = list(matched_head.cluster_sources) + [
                candidate.url
            ]
            matched_head.cluster_sources = updated_sources
        if len(candidate.summary_text) > len(matched_head.summary_text):
            matched_head.summary_text = candidate.summary_text

    def _rank_key(item: StoryItem) -> tuple[float, float]:
        age_hours = max(0.0, (now_utc - item.published_at).total_seconds() / 3600.0)
        corroboration_score = min(len(item.cluster_sources), 3) * 1.5
        trust_score = (6 - item.trust_tier) * 2.0
        recency_score = max(0.0, 24.0 - age_hours) * 0.25
        total_score = corroboration_score + trust_score + recency_score
        return (-total_score, -item.published_at.timestamp())

    return sorted(clusters, key=_rank_key)


def gather_news(
    cfg: AppConfig,
    *,
    run_date: Optional[date] = None,
    now_utc: Optional[datetime] = None,
    http_client: Optional[httpx.Client] = None,
    fetch_full_text: bool = False,
) -> tuple[StoriesBundle, Path]:
    """Fetch, filter (<=24h), deduplicate, rank, and save ``stories.json``."""
    resolved_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    tz = resolve_timezone(cfg.channel.channel.timezone)
    target_date = run_date or resolved_now.astimezone(tz).date()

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

    try:
        for src in cfg.sources.enabled_sources:
            try:
                resp = client.get(str(src.url))
                resp.raise_for_status()
            except Exception:
                continue

            feed = feedparser.parse(resp.text)
            for entry in getattr(feed, "entries", []):
                pub_dt = parse_entry_timestamp(entry)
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

                if fetch_full_text and len(summary) < 400:
                    body = extract_article_plain_text(link, client)
                    if body:
                        summary = body

                try:
                    item = StoryItem(
                        id=story_id_from_url(link),
                        title=title,
                        source_name=src.name,
                        url=link,  # type: ignore[arg-type]
                        published_at=pub_dt,
                        category=src.category,
                        trust_tier=src.trust_tier,
                        summary_text=summary,
                    )
                except Exception:
                    continue
                raw_items.append(item)
    finally:
        if own_client:
            client.close()

    ranked = cluster_and_rank_stories(
        raw_items,
        similarity_threshold=cfg.sources.filtering.dedup_similarity_threshold,
        now_utc=resolved_now,
    )
    bundle = StoriesBundle(
        run_date=target_date,
        cutoff_utc=cutoff_utc,
        stories=ranked,
    )
    out_dir = cfg.project_root / "output" / target_date.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "stories.json"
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
