"""Stage 4 (Task 4.1): Copyright-safe local-first & diversity-aware visual resolver.

Public package facade keeping backwards-compatible imports (``from src.visuals
import ...``) and CLI invocation (``python -m src.visuals``).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime

from src.config_loader import load_config
from src.gather import resolve_timezone
from src.visuals.providers import (
    DEFAULT_STOCK_FETCH_WORKERS,
    StockCandidate,
    _broaden_stock_query,
    _matches_orientation_and_size,
    _provider_order,
    _search_pexels,
    _search_pixabay,
    _search_unsplash,
    _search_wikimedia_commons,
    _search_wikipedia_pageimages,
    _verify_and_save_image,
    fetch_remote_candidates,
    search_public_domain_wikimedia,
    target_visual_specs,
)
from src.visuals.relevance import (
    RelevanceResult,
    _is_safe_commons_license,
    _tokenize,
    evaluate_candidate_relevance,
    infer_stock_category,
    should_try_public_domain,
)
from src.visuals.resolver import (
    _filter_local_records,
    _passes_visual_qa,
    resolve_stock_image_for_beat,
    resolve_visuals_for_episode,
)

__all__ = [
    "DEFAULT_STOCK_FETCH_WORKERS",
    "RelevanceResult",
    "StockCandidate",
    "_broaden_stock_query",
    "_filter_local_records",
    "_is_safe_commons_license",
    "_matches_orientation_and_size",
    "_passes_visual_qa",
    "_provider_order",
    "_search_pexels",
    "_search_pixabay",
    "_search_unsplash",
    "_search_wikimedia_commons",
    "_search_wikipedia_pageimages",
    "_tokenize",
    "_verify_and_save_image",
    "evaluate_candidate_relevance",
    "fetch_remote_candidates",
    "infer_stock_category",
    "main",
    "resolve_stock_image_for_beat",
    "resolve_visuals_for_episode",
    "search_public_domain_wikimedia",
    "should_try_public_domain",
    "target_visual_specs",
]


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

    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    assets, visuals_manifest, visuals_path = resolve_visuals_for_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        allow_unapproved=args.allow_unapproved,
    )
    elapsed = time.monotonic() - t0
    stock_count = sum(1 for a in assets if a.provider != "local_card")
    print(
        f"Resolved {len(visuals_manifest.assets)} visual assets ({stock_count} "
        f"stock/PD, {len(assets) - stock_count} local cards) -> {visuals_path}"
    )
    from src.qa import check_image_gaps

    gap_res = check_image_gaps(episode_dir, cfg, assets=assets)
    for warn in gap_res.warnings:
        print(f"[visuals] WARN: {warn}")
    iso = run_date.isoformat()
    counts: dict[str, int | str] = {
        "assets": len(assets),
        "stock": stock_count,
        "cards": len(assets) - stock_count,
    }
    if visuals_manifest.vision_qa_checked is not None:
        counts["vision_checked"] = visuals_manifest.vision_qa_checked
    if visuals_manifest.vision_qa_cache_hits is not None:
        counts["cache_hits"] = visuals_manifest.vision_qa_cache_hits
    print_stage_summary(
        "visuals",
        status="FAIL" if not gap_res.passed else ("WARN" if gap_res.warnings else "OK"),
        duration_sec=elapsed,
        run_date=iso,
        counts=counts,
        warnings=len(gap_res.warnings),
        artifact=visuals_path,
        next_cmd=f"python -m src.pipeline render --date {iso}",
    )
    if not gap_res.passed:
        raise RuntimeError(
            "Post-visuals image-gap gate failed: " + "; ".join(gap_res.errors)
        )


if __name__ == "__main__":
    main()
