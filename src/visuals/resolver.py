"""Stage 4: Local-first stock resolver, QA gating, card fallback & manifest."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Iterable, Optional

import httpx

from src.cards import render_beat_card
from src.config_loader import AppConfig
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    VisualAsset,
    VisualsManifest,
)
from src.stock_catalog import AspectLabel, StockCatalog, StockRecord
from src.visual_qa import VisionGate, VisionQaFn, VisualQaVerdict, run_visual_qa
from src.visual_qa_batch import (
    MAX_BATCH_SIZE,
    BatchCandidate,
    evaluate_batch_with_gate,
)
from src.visuals.entities import EntityLibrary, has_india_marker
from src.visuals.providers import (
    DEFAULT_STOCK_FETCH_WORKERS,
    WIKIMEDIA_USER_AGENT,
    StockCandidate,
    _verify_and_save_image,
    fetch_remote_candidates,
    target_visual_specs,
)
from src.visuals.relevance import (
    evaluate_candidate_relevance,
    infer_stock_category,
)

logger = logging.getLogger(__name__)

# Cap total appearances (original + Step 3.5 reuse) of any single asset per story.
MAX_SAME_STORY_ASSET_USES = 2


def _select_candidates_to_try(
    eligible_remote: list[StockCandidate],
    *,
    primary_limit: int = 5,
    fallback_limit: int = 3,
) -> list[StockCandidate]:
    """Select top candidates while reserving fallback slots across providers."""
    candidates = eligible_remote[:primary_limit]
    if candidates and len({c.provider for c in candidates}) == 1:
        top_provider = candidates[0].provider
        fallbacks = [
            c for c in eligible_remote[primary_limit:] if c.provider != top_provider
        ][:fallback_limit]
        candidates = candidates + fallbacks
    return candidates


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


def _can_run_vision_qa(
    cfg: AppConfig,
    *,
    enable_qa: bool,
    enable_vision_qa: bool,
    vision_checker: Optional[VisionQaFn],
) -> bool:
    """Return True only when Gemini Vision QA is enabled and callable."""
    return bool(
        enable_qa
        and enable_vision_qa
        and (vision_checker is not None or cfg.env.get_secret("GEMINI_API_KEY"))
    )


def _apply_visual_qa_verdict(
    verdict: VisualQaVerdict,
    catalog: StockCatalog,
    record_id: int,
    episode_used_ids: set[int],
    *,
    require_vision: bool = False,
) -> Optional[bool]:
    """Apply fail-closed catalog rules for one QA verdict; ``None`` means unverified."""
    if verdict.source == "vision_unavailable":
        # Unverified is not defective: never ban or mark used in this episode.
        return None
    if require_vision and verdict.source != "gemini_vision":
        # Openverse Flickr hits require confirmed Gemini Vision QA approval.
        return None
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
    query_override: Optional[str] = None,
    require_vision: bool = False,
) -> Optional[bool]:
    """Run Task 4.3 QA; return ``None`` when Vision QA is unavailable."""
    if require_vision and not _can_run_vision_qa(
        cfg,
        enable_qa=enable_qa,
        enable_vision_qa=enable_vision_qa,
        vision_checker=vision_checker,
    ):
        return None
    if not enable_qa:
        return True
    verdict = run_visual_qa(
        image_path,
        query=query_override or beat.visual_query,
        on_screen_text=(
            f"{beat.chapter_title or ''} — {beat.on_screen_text or ''}".strip(" —")
        ),
        cfg=cfg,
        enable_vision=enable_vision_qa,
        vision_checker=vision_checker,
    )
    return _apply_visual_qa_verdict(
        verdict,
        catalog,
        record_id,
        episode_used_ids,
        require_vision=require_vision,
    )


def _select_verified_local_record(
    pool: list[tuple[StockRecord, float]],
    beat: ScriptBeat,
    catalog: StockCatalog,
    cfg: AppConfig,
    episode_used_ids: set[int],
    *,
    enable_qa: bool,
    enable_vision_qa: bool,
    vision_checker: Optional[VisionQaFn],
    query_override: str,
    can_vision: bool,
) -> tuple[Optional[StockRecord], bool]:
    """Evaluate local pool in score order (2x2 batched when using ``VisionGate``)."""
    on_screen_ctx = f"{beat.chapter_title or ''} — {beat.on_screen_text or ''}".strip(
        " —"
    )
    if isinstance(vision_checker, VisionGate) and enable_qa and enable_vision_qa:
        eligible = [
            rec
            for rec, _ in pool
            if not (rec.provider == "openverse" and not can_vision)
        ]
        for start in range(0, len(eligible), MAX_BATCH_SIZE):
            chunk = eligible[start : start + MAX_BATCH_SIZE]
            items = [
                BatchCandidate(
                    path=catalog.stock_root / rec.rel_path,
                    query=query_override,
                    on_screen_text=on_screen_ctx,
                )
                for rec in chunk
            ]
            verdicts = evaluate_batch_with_gate(vision_checker, items, cfg)
            for rec, verdict in zip(chunk, verdicts):
                qa_ok = _apply_visual_qa_verdict(
                    verdict,
                    catalog,
                    rec.id,
                    episode_used_ids,
                    require_vision=(rec.provider == "openverse"),
                )
                if qa_ok is None:
                    return None, True
                if qa_ok:
                    return rec, False
        return None, False

    for chosen_rec, _ in pool:
        is_openverse = chosen_rec.provider == "openverse"
        src_file = catalog.stock_root / chosen_rec.rel_path
        qa_ok = _passes_visual_qa(
            src_file,
            beat,
            catalog,
            chosen_rec.id,
            cfg,
            episode_used_ids,
            enable_qa=enable_qa,
            enable_vision_qa=enable_vision_qa,
            vision_checker=vision_checker,
            query_override=query_override,
            require_vision=is_openverse,
        )
        if qa_ok is None:
            if is_openverse and not can_vision:
                continue
            return None, True
        if qa_ok:
            return chosen_rec, False
    return None, False


def _download_candidate_bytes(
    cand: StockCandidate,
    http_client: httpx.Client,
) -> tuple[StockCandidate, Optional[bytes], bool]:
    """Download raw image bytes without touching SQLite or filesystem state."""
    try:
        headers = (
            {"User-Agent": WIKIMEDIA_USER_AGENT}
            if cand.provider == "public_domain"
            else {}
        )
        dl = http_client.get(cand.image_url, headers=headers)
        if dl.status_code == 429 or b"rate limit" in dl.content[:128].lower():
            # Some providers return HTTP 200/403 text bodies when rate-limited.
            return cand, None, True
        dl.raise_for_status()
        return cand, dl.content, False
    except httpx.HTTPError:
        return cand, None, False


def _prefetch_candidates(
    candidates: list[StockCandidate],
    http_client: httpx.Client,
    max_workers: int,
) -> list[tuple[StockCandidate, Optional[bytes], bool]]:
    """Fetch top candidate image payloads concurrently in deterministic score order."""
    if not candidates:
        return []
    workers = max(1, min(max_workers, len(candidates)))
    if workers == 1 or len(candidates) == 1:
        return [_download_candidate_bytes(c, http_client) for c in candidates]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(
            pool.map(lambda c: _download_candidate_bytes(c, http_client), candidates)
        )


def _beat_wants_photo(beat: ScriptBeat) -> bool:
    """Keep full-screen cards for hero stat_card callouts and intro/outro."""
    return beat.visual_type != "stat_card" and beat.section in {"story", "context"}


def _effective_query(beat: ScriptBeat) -> str:
    """Return the canonical stock search query for a photo-eligible beat."""
    return (
        beat.visual_query
        if beat.visual_type == "stock_photo"
        else (beat.chapter_title or beat.visual_query)
    )


def _identify_local_miss_beats(
    beats: list[ScriptBeat],
    catalog: StockCatalog,
    cfg: AppConfig,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
) -> list[tuple[ScriptBeat, str]]:
    """Find photo-eligible beats whose local FTS5 pool is below threshold."""
    misses: list[tuple[ScriptBeat, str]] = []
    min_pool = cfg.channel.visuals.min_local_pool_size
    for beat in beats:
        if not _beat_wants_photo(beat):
            continue
        eff_q = _effective_query(beat)
        raw = catalog.search_local(
            eff_q,
            aspect=aspect,
            min_width=min_width,
            min_height=min_height,
            cooldown_days=None,
            limit=25,
        )
        ctx = f"{beat.chapter_title or ''} {beat.on_screen_text or ''}".strip()
        pool = _filter_local_records(raw, eff_q, catalog.stock_root, story_context=ctx)
        if len(pool) < min_pool:
            misses.append((beat, eff_q))
    return misses


def _run_beat_remote_search(
    beat: ScriptBeat,
    effective_query: str,
    cfg: AppConfig,
    aspect: AspectLabel,
    min_width: int,
    min_height: int,
    http_client: httpx.Client,
    shared_skip: Optional[set[str]] = None,
    skip_lock: Optional[threading.Lock] = None,
    allow_openverse: bool = True,
) -> tuple[list[StockCandidate], set[str]]:
    """Run one beat's remote search with thread-safe skip propagation."""
    query_beat = (
        beat
        if effective_query == beat.visual_query
        else (
            beat.model_copy(update={"stock_query": effective_query})
            if beat.visual_type == "stock_photo"
            else beat
        )
    )
    if shared_skip is not None and skip_lock is not None:
        with skip_lock:
            local_skip = set(shared_skip)
    else:
        local_skip = set()
    # Keep inner max_workers=1 so total concurrency stays bounded by outer pool.
    found = fetch_remote_candidates(
        query_beat,
        cfg,
        aspect=aspect,
        min_width=min_width,
        min_height=min_height,
        http_client=http_client,
        skip_providers=local_skip,
        query_override=effective_query,
        max_workers=1,
        allow_openverse=allow_openverse,
    )
    if shared_skip is not None and skip_lock is not None:
        with skip_lock:
            shared_skip.update(local_skip)
    return found, local_skip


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
    same_story_assets: Optional[list[VisualAsset]] = None,
    max_workers: int = DEFAULT_STOCK_FETCH_WORKERS,
    prefetched_remote: Optional[tuple[list[StockCandidate], set[str]]] = None,
    entity_library: Optional[EntityLibrary] = None,
) -> VisualAsset:
    """Resolve one photo-eligible beat with story-switching, relevance & QA."""
    entity_lib = entity_library or EntityLibrary.from_project(cfg.project_root)
    entity_match = entity_lib.match_beat(beat)
    if entity_match is not None and entity_match.asset is not None:
        return entity_match.asset
    require_india_marker = entity_match is not None
    category = infer_stock_category(beat)
    vis_cfg = cfg.channel.visuals
    limited = rate_limited_providers if rate_limited_providers is not None else set()
    story_seen = story_used_ids if story_used_ids is not None else set()
    effective_query = _effective_query(beat)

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
    low_priority = set(getattr(vis_cfg, "low_priority_providers", ()) or ())
    local_pool = _filter_local_records(
        local_raw, effective_query, catalog.stock_root, story_context=story_ctx
    )
    if low_priority:
        local_pool.sort(
            key=lambda item: (1 if item[0].provider in low_priority else 0, -item[1])
        )

    vision_unavailable = False
    can_vision = _can_run_vision_qa(
        cfg,
        enable_qa=enable_qa,
        enable_vision_qa=enable_vision_qa,
        vision_checker=vision_checker,
    )

    # Reuse locally whenever enough relevant matches exist (ignoring prior use_count).
    if len(local_pool) >= vis_cfg.min_local_pool_size:
        chosen_rec, vision_unavailable = _select_verified_local_record(
            local_pool,
            beat,
            catalog,
            cfg,
            episode_used_ids,
            enable_qa=enable_qa,
            enable_vision_qa=enable_vision_qa,
            vision_checker=vision_checker,
            query_override=effective_query,
            can_vision=can_vision,
        )
        if chosen_rec is not None:
            src_file = catalog.stock_root / chosen_rec.rel_path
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
    # Skip remote fetches entirely when Vision QA is unavailable.
    if not vision_unavailable:
        if prefetched_remote is not None:
            raw_prefetched, new_limited = prefetched_remote
            limited.update(new_limited)
            remote_raw = [c for c in raw_prefetched if c.provider not in limited]
        else:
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
                max_workers=max_workers,
                allow_openverse=can_vision,
            )
        scored_remote: list[tuple[StockCandidate, float, bool]] = []
        for cand in remote_raw:
            rel = evaluate_candidate_relevance(
                effective_query,
                cand.tags,
                title=cand.title,
                description=cand.description,
                story_context=story_ctx,
                is_public_domain=(cand.provider == "public_domain"),
            )
            if not rel.eligible:
                continue
            if require_india_marker and not has_india_marker(
                cand.title, cand.description, cand.tags
            ):
                continue
            existing = catalog.get_by_provider_asset(
                cand.provider, cand.provider_asset_id
            )
            if existing is not None and existing.id in episode_used_ids:
                continue
            if existing is not None and not existing.visual_ok:
                continue
            # Prefer verified original public-domain / official govt / CC photos.
            pd_bonus = 4.0 if cand.provider == "public_domain" else 0.0
            scored_remote.append((cand, rel.score + pd_bonus, existing is None))

        scored_remote.sort(
            key=lambda item: (
                1 if item[0].provider in low_priority else 0,
                -item[1],
                0 if item[2] else 1,
            )
        )

        eligible_remote = [
            cand for cand, _, _ in scored_remote if cand.provider not in limited
        ]
        batch_to_try = _select_candidates_to_try(eligible_remote)
        tried_keys: set[tuple[str, str]] = set()
        for _attempt in range(2):
            if not batch_to_try or vision_unavailable:
                break
            tried_keys.update((c.provider, c.provider_asset_id) for c in batch_to_try)
            # Download bytes concurrently; keep disk writes and catalog.db on main.
            prefetched = _prefetch_candidates(batch_to_try, http_client, max_workers)
            saw_rate_limit = False
            use_batch = (
                isinstance(vision_checker, VisionGate)
                and enable_qa
                and enable_vision_qa
            )
            staged_remote: list[tuple[StockCandidate, Path, StockRecord]] = []
            on_screen_ctx = (
                f"{beat.chapter_title or ''} — {beat.on_screen_text or ''}".strip(" —")
            )

            def _flush_remote_batch() -> Optional[VisualAsset]:
                nonlocal vision_unavailable
                if not staged_remote:
                    return None
                batch_slice = list(staged_remote)
                staged_remote.clear()
                items = [
                    BatchCandidate(
                        path=t_path,
                        query=effective_query,
                        on_screen_text=on_screen_ctx,
                    )
                    for _, t_path, _ in batch_slice
                ]
                assert isinstance(vision_checker, VisionGate)
                verdicts = evaluate_batch_with_gate(vision_checker, items, cfg)
                for (b_cand, b_target, b_rec), verdict in zip(batch_slice, verdicts):
                    qa_ok = _apply_visual_qa_verdict(
                        verdict,
                        catalog,
                        b_rec.id,
                        episode_used_ids,
                        require_vision=(b_cand.provider == "openverse"),
                    )
                    if qa_ok is None:
                        vision_unavailable = True
                        return None
                    if qa_ok:
                        catalog.mark_used(b_rec.id)
                        episode_used_ids.add(b_rec.id)
                        story_seen.add(b_rec.id)
                        return VisualAsset(
                            beat_id=beat.beat_id,
                            local_path=str(b_target.resolve()),
                            provider=b_rec.provider,  # type: ignore[arg-type]
                            license=b_rec.license,
                            source_url=b_rec.source_url,
                            width=b_rec.width,
                            height=b_rec.height,
                            catalog_asset_id=b_rec.id,
                            story_source_url=beat.source_url,
                        )
                return None

            for cand, raw_bytes, hit_rate_limit in prefetched:
                if cand.provider in limited:
                    continue
                if hit_rate_limit:
                    saw_rate_limit = True
                    logger.warning(
                        "Skipping stock provider '%s' for remainder of run after "
                        "HTTP 429 / rate limit during image download.",
                        cand.provider,
                    )
                    limited.add(cand.provider)
                    continue
                if raw_bytes is None:
                    continue
                try:
                    target = catalog.target_path(
                        category,
                        effective_query,
                        cand.width,
                        cand.height,
                        cand.provider,
                        cand.provider_asset_id,
                        ext="jpg",
                    )
                    is_pd = cand.provider == "public_domain"
                    # Wikimedia PD photos often have 4:3/3:2 ratios; skip 16:9 lock.
                    pd_aspect: AspectLabel = (
                        "any" if is_pd else aspect  # type: ignore[assignment]
                    )
                    real_w, real_h = _verify_and_save_image(
                        raw_bytes,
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
                        query=effective_query,
                        license_name=cand.license_name,
                        source_url=cand.source_url,
                    )
                    if use_batch:
                        if cand.provider == "openverse" and not can_vision:
                            continue
                        staged_remote.append((cand, target, rec))
                        if len(staged_remote) >= MAX_BATCH_SIZE:
                            chosen_asset = _flush_remote_batch()
                            if chosen_asset is not None:
                                return chosen_asset
                            if vision_unavailable:
                                break
                        continue
                    qa_ok = _passes_visual_qa(
                        target,
                        beat,
                        catalog,
                        rec.id,
                        cfg,
                        episode_used_ids,
                        enable_qa=enable_qa,
                        enable_vision_qa=enable_vision_qa,
                        vision_checker=vision_checker,
                        query_override=effective_query,
                        require_vision=(cand.provider == "openverse"),
                    )
                    if qa_ok is None:
                        if cand.provider == "openverse" and not can_vision:
                            continue
                        vision_unavailable = True
                        break
                    if not qa_ok:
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

            if use_batch and not vision_unavailable and staged_remote:
                chosen_asset = _flush_remote_batch()
                if chosen_asset is not None:
                    return chosen_asset

            if not saw_rate_limit or vision_unavailable:
                break
            batch_to_try = [
                c
                for c in eligible_remote
                if c.provider not in limited
                and (c.provider, c.provider_asset_id) not in tried_keys
            ][:3]

    # Step 3: Allow cross-story reuse only for strict same-query local matches.
    # On 9x16 story openers, never reuse another story's photo (IG-4 cover
    # uniqueness); 16x9 preserves strict same-query reuse for F43 coverage.
    block_opener_reuse = (
        aspect == "9x16"
        and bool(beat.story_id)
        and same_story_assets is not None
        and not same_story_assets
    )
    if not vision_unavailable and not block_opener_reuse:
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

        chosen_fb, _ = _select_verified_local_record(
            fallback_pool,
            beat,
            catalog,
            cfg,
            episode_used_ids,
            enable_qa=enable_qa,
            enable_vision_qa=enable_vision_qa,
            vision_checker=vision_checker,
            query_override=effective_query,
            can_vision=can_vision,
        )
        if chosen_fb is not None:
            src_file = catalog.stock_root / chosen_fb.rel_path
            catalog.mark_used(chosen_fb.id)
            episode_used_ids.add(chosen_fb.id)
            story_seen.add(chosen_fb.id)
            return VisualAsset(
                beat_id=beat.beat_id,
                local_path=str(src_file.resolve()),
                provider=chosen_fb.provider,  # type: ignore[arg-type]
                license=chosen_fb.license,
                source_url=chosen_fb.source_url,
                width=chosen_fb.width,
                height=chosen_fb.height,
                catalog_asset_id=chosen_fb.id,
                story_source_url=beat.source_url,
            )

    # Step 3.5 (Task 8.4 / 12.3): Reuse a verified photo from the same story before
    # falling back to a plain text-only card, capped per asset so nothing repeats 3+.
    if same_story_assets:
        use_counts: dict[str, int] = {}
        unique_verified: list[tuple[str, VisualAsset]] = []
        for asset in same_story_assets:
            if asset.provider == "local_card" or not Path(asset.local_path).is_file():
                continue
            key = (
                f"cat:{asset.catalog_asset_id}"
                if asset.catalog_asset_id is not None
                else f"path:{asset.local_path}"
            )
            if key not in use_counts:
                unique_verified.append((key, asset))
            use_counts[key] = use_counts.get(key, 0) + 1
        eligible_same = [
            (key, asset)
            for key, asset in unique_verified
            if use_counts[key] < MAX_SAME_STORY_ASSET_USES
        ]
        if eligible_same:
            last_asset = same_story_assets[-1]
            last_key = (
                f"cat:{last_asset.catalog_asset_id}"
                if last_asset.catalog_asset_id is not None
                else f"path:{last_asset.local_path}"
            )
            # Prefer least-used asset; avoid the immediately preceding beat if possible.
            eligible_same.sort(
                key=lambda item: (use_counts[item[0]], 1 if item[0] == last_key else 0)
            )
            chosen = eligible_same[0][1]
            return chosen.model_copy(
                update={
                    "beat_id": beat.beat_id,
                    "story_source_url": beat.source_url,
                }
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


def _asset_reuse_key(asset: VisualAsset) -> str:
    """Return a stable dedup/cap key for a resolved non-card photo asset."""
    return (
        f"cat:{asset.catalog_asset_id}"
        if asset.catalog_asset_id is not None
        else f"path:{asset.local_path}"
    )


def _backfill_same_story_cards(
    beats: list[ScriptBeat],
    assets: list[VisualAsset],
) -> int:
    """Fill photo-eligible ``local_card`` beats from any beat in the same story.

    Second pass after initial forward resolution (F41): lets early beats borrow
    verified photos discovered later in the same story while enforcing
    ``MAX_SAME_STORY_ASSET_USES`` and preferring non-adjacent beats. Leaves
    intentional cards (``stat_card``, ``intro``, ``outro``) untouched.
    """
    story_indices: dict[str, list[int]] = {}
    for idx, beat in enumerate(beats):
        story_key = beat.story_id or beat.beat_id
        story_indices.setdefault(story_key, []).append(idx)

    replaced = 0
    for indices in story_indices.values():
        use_counts: dict[str, int] = {}
        unique_photos: list[tuple[str, VisualAsset]] = []
        for idx in indices:
            asset = assets[idx]
            if asset.provider == "local_card" or not Path(asset.local_path).is_file():
                continue
            key = _asset_reuse_key(asset)
            if key not in use_counts:
                unique_photos.append((key, asset))
            use_counts[key] = use_counts.get(key, 0) + 1
        if not unique_photos:
            continue

        for pos, idx in enumerate(indices):
            beat = beats[idx]
            if not _beat_wants_photo(beat) or assets[idx].provider != "local_card":
                continue
            eligible = [
                (key, asset)
                for key, asset in unique_photos
                if use_counts[key] < MAX_SAME_STORY_ASSET_USES
            ]
            if not eligible:
                break
            neighbor_keys: set[str] = set()
            if pos > 0:
                prev_asset = assets[indices[pos - 1]]
                if prev_asset.provider != "local_card":
                    neighbor_keys.add(_asset_reuse_key(prev_asset))
            if pos + 1 < len(indices):
                next_asset = assets[indices[pos + 1]]
                if next_asset.provider != "local_card":
                    neighbor_keys.add(_asset_reuse_key(next_asset))
            eligible.sort(
                key=lambda item: (
                    1 if item[0] in neighbor_keys else 0,
                    use_counts[item[0]],
                )
            )
            chosen_key, chosen_asset = eligible[0]
            assets[idx] = chosen_asset.model_copy(
                update={
                    "beat_id": beat.beat_id,
                    "story_source_url": beat.source_url,
                }
            )
            use_counts[chosen_key] += 1
            replaced += 1
    return replaced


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
    max_workers: int = DEFAULT_STOCK_FETCH_WORKERS,
) -> tuple[list[VisualAsset], VisualsManifest, Path]:
    """Resolve stock assets, render cards, and write ``visuals/visuals.json``."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        from src.scriptwriter import require_approved_script

        script = require_approved_script(script_path)

    target_dir = output_dir or script_path.parent
    visuals_dir = target_dir / "visuals"
    visuals_dir.mkdir(parents=True, exist_ok=True)
    aspect, min_w, min_h = target_visual_specs(script, cfg)

    resolved_stock_root = stock_root or (cfg.project_root / "assets" / "stock")
    entity_library = EntityLibrary.from_project(cfg.project_root)
    episode_used_ids: set[int] = set()
    story_used_by_id: dict[str, set[int]] = {}
    story_verified_by_id: dict[str, list[VisualAsset]] = {}
    rate_limited_providers: set[str] = set()
    assets: list[VisualAsset] = []

    active_checker = vision_checker
    if (
        active_checker is None
        and enable_qa
        and enable_vision_qa
        and cfg.env.get_secret("GEMINI_API_KEY")
    ):
        active_checker = VisionGate()
    gate = active_checker if isinstance(active_checker, VisionGate) else None

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0, follow_redirects=True)
    try:
        with StockCatalog(resolved_stock_root) as catalog:
            miss_beats = (
                _identify_local_miss_beats(
                    script.beats, catalog, cfg, aspect, min_w, min_h
                )
                if max_workers > 1
                else []
            )
            use_cross_beat_pool = len(miss_beats) > 1 and max_workers > 1
            pool: Optional[ThreadPoolExecutor] = (
                ThreadPoolExecutor(max_workers=min(max_workers, len(miss_beats)))
                if use_cross_beat_pool
                else None
            )
            prefetch_futures: dict[
                str, Future[tuple[list[StockCandidate], set[str]]]
            ] = {}
            try:
                if pool is not None:
                    shared_skip: set[str] = set()
                    skip_lock = threading.Lock()
                    allow_ov = _can_run_vision_qa(
                        cfg,
                        enable_qa=enable_qa,
                        enable_vision_qa=enable_vision_qa,
                        vision_checker=active_checker,
                    )
                    for miss_beat, eff_q in miss_beats:
                        if entity_library.has_approved_image(miss_beat):
                            continue
                        prefetch_futures[miss_beat.beat_id] = pool.submit(
                            _run_beat_remote_search,
                            miss_beat,
                            eff_q,
                            cfg,
                            aspect,
                            min_w,
                            min_h,
                            client,
                            shared_skip,
                            skip_lock,
                            allow_ov,
                        )
                for beat in script.beats:
                    if _beat_wants_photo(beat):
                        story_key = beat.story_id or beat.beat_id
                        story_seen = story_used_by_id.setdefault(story_key, set())
                        story_verified = story_verified_by_id.setdefault(story_key, [])
                        prefetched = (
                            prefetch_futures[beat.beat_id].result()
                            if beat.beat_id in prefetch_futures
                            else None
                        )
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
                            vision_checker=active_checker,
                            rate_limited_providers=rate_limited_providers,
                            story_used_ids=story_seen,
                            same_story_assets=story_verified,
                            max_workers=max_workers,
                            prefetched_remote=prefetched,
                            entity_library=entity_library,
                        )
                        if asset.provider != "local_card":
                            story_verified.append(asset)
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

                # F41: Second pass lets earlier beats borrow photos from later beats
                # of the same story before rendering fallback cards for remaining gaps.
                _backfill_same_story_cards(script.beats, assets)
                for idx, (beat, asset) in enumerate(zip(script.beats, assets)):
                    if _beat_wants_photo(beat) and asset.provider == "local_card":
                        cw, ch = render_beat_card(
                            beat,
                            script.style_preset,
                            Path(asset.local_path),
                            cfg,
                        )
                        assets[idx] = asset.model_copy(
                            update={"width": cw, "height": ch}
                        )
            finally:
                if pool is not None:
                    pool.shutdown(wait=True, cancel_futures=True)
    finally:
        if owns_client:
            client.close()

    visuals_path = visuals_dir / "visuals.json"
    visuals_manifest = VisualsManifest(
        run_date=script.run_date,
        style_preset=script.style_preset,
        assets=assets,
        vision_qa_checked=gate.checked if gate is not None else None,
        vision_qa_cache_hits=gate.cache_hits if gate is not None else None,
        vision_qa_unavailable_count=(
            gate.unavailable_count if gate is not None else None
        ),
    )
    visuals_path.write_text(
        visuals_manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    return assets, visuals_manifest, visuals_path
