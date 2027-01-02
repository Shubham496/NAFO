"""Story clustering (similarity + optional Gemini event grouping) and ranking."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from functools import lru_cache
from typing import Callable, Optional

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config_loader import AppConfig, RankingConfig
from src.schemas import StoryItem

from .fetching import title_similarity

_LOGGER = logging.getLogger(__name__)
_EVENT_GROUP_MAX_CANDIDATES = 40
_EVENT_GROUP_MAX_MODELS = 3
_SHAREABILITY_SUMMARY_CHARS = 300


@lru_cache(maxsize=256)
def _compile_shareability_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(" ".join(keyword.strip().lower().split()))
    return re.compile(
        rf"(?<![A-Za-z0-9]){escaped}(?:s|es|d|ed|ing|ment)?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


def compute_shareability_score(
    item: StoryItem,
    ranking_cfg: Optional[RankingConfig],
) -> float:
    """Compute a deterministic, capped shareability boost for verified stories.

    Each configured signal bucket contributes its weight at most once per story
    so keyword-stuffed headlines cannot dominate tier-1 trust and recency.
    """
    if (
        ranking_cfg is None
        or ranking_cfg.max_shareability_boost <= 0.0
        or not ranking_cfg.buckets
    ):
        return 0.0
    haystack = f"{item.title} {(item.summary_text or '')[:_SHAREABILITY_SUMMARY_CHARS]}"
    score = 0.0
    for bucket in ranking_cfg.buckets.values():
        if bucket.weight <= 0.0 or not bucket.keywords:
            continue
        if any(
            _compile_shareability_pattern(kw).search(haystack)
            for kw in bucket.keywords
            if kw.strip()
        ):
            score += bucket.weight
            if score >= ranking_cfg.max_shareability_boost:
                return float(ranking_cfg.max_shareability_boost)
    return float(score)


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

    ranking_cfg = cfg.sources.ranking if cfg is not None else None

    def _rank_key(item: StoryItem) -> tuple[float, float]:
        age_hours = max(0.0, (now_utc - item.published_at).total_seconds() / 3600.0)
        # Cap corroboration bonus at 3 outlets so wire-syndicated floods don't dominate.
        corroboration_score = min(len(item.cluster_sources), 3) * 1.5
        trust_score = (6 - item.trust_tier) * 2.0
        recency_score = max(0.0, 24.0 - age_hours) * 0.25
        trend_boost = 0.0
        if item.trending_topic:
            trend_boost = 6.0 if (item.trending_region or "").upper() == "IN" else 3.0
        shareability_score = compute_shareability_score(item, ranking_cfg)
        total_score = (
            corroboration_score
            + trust_score
            + recency_score
            + trend_boost
            + shareability_score
        )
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
