"""Standalone CLI & orchestrator for ``python -m src.carousels``."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
import time
from typing import Callable, Iterable, Optional

from src.cards import _resolve_active_theme
from src.cli_summary import print_stage_summary
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import StoriesBundle
from src.social_common import (
    CarouselsExportReport,
    StoryPostExport,
    _parse_story_ids,
    merge_post_exports,
)

from .models import CarouselDeck
from .renderer import render_carousel_deck
from .visuals import resolve_carousel_photos
from .writer import (
    _DEFAULT_CAROUSEL_COUNT,
    CarouselLlmFn,
    generate_carousel_deck,
    select_stories_for_carousels,
)

PhotoResolverFn = Callable[..., tuple[CarouselDeck, Optional[str]]]


def generate_carousels(
    stories_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    story_ids: Optional[Iterable[str]] = None,
    count: int = _DEFAULT_CAROUSEL_COUNT,
    force: bool = False,
    use_stock: bool = True,
    enable_vision_qa: bool = True,
    llm_fn: Optional[CarouselLlmFn] = None,
    photo_resolver_fn: Optional[PhotoResolverFn] = None,
) -> tuple[CarouselsExportReport, Path]:
    """Generate standalone 4:5 IG carousels directly from ``stories.json``."""
    if not stories_path.is_file():
        raise FileNotFoundError(f"stories.json not found: {stories_path}")
    bundle = StoriesBundle.model_validate_json(stories_path.read_text(encoding="utf-8"))
    if not bundle.stories:
        raise ValueError(f"stories.json contains no stories: {stories_path}")

    parsed_ids = _parse_story_ids(story_ids)
    selected = select_stories_for_carousels(bundle, story_ids=parsed_ids, count=count)
    if not selected:
        raise ValueError("No stories selected for carousel generation")

    ep_dir = output_dir or stories_path.parent
    social_dir = ep_dir / "social"
    posts_dir = social_dir / "posts"
    posts_dir.mkdir(parents=True, exist_ok=True)
    report_path = social_dir / "carousels_export.json"
    theme = _resolve_active_theme(cfg)
    order_by_id = {story.id: idx for idx, story in enumerate(bundle.stories, 1)}
    resolve_fn = photo_resolver_fn or resolve_carousel_photos

    reserved_cover_keys: set[str] = set()
    if parsed_ids is not None and report_path.is_file():
        existing = CarouselsExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        reexport_set = set(parsed_ids)
        if existing.run_date == bundle.run_date:
            for prev in existing.posts:
                if prev.story_id in reexport_set:
                    continue
                prev_deck_path = Path(prev.output_dir) / "deck.json"
                if prev_deck_path.is_file():
                    prev_deck = CarouselDeck.model_validate_json(
                        prev_deck_path.read_text(encoding="utf-8")
                    )
                    prev_photo = (
                        prev_deck.slides[0].photo_path if prev_deck.slides else None
                    )
                    if prev_photo:
                        prev_path = Path(prev_photo)
                        if prev_path.is_file():
                            reserved_cover_keys.add(
                                f"path:{prev_path.resolve().as_posix().lower()}"
                            )

    new_posts: list[StoryPostExport] = []
    cache_hits = 0
    for idx, story in selected:
        post_dir = posts_dir / f"{idx:02d}_{story.id}"
        deck_path = post_dir / "deck.json"
        deck, used_cache = generate_carousel_deck(
            story,
            cfg,
            cache_path=deck_path,
            force=force,
            llm_fn=llm_fn,
        )
        if used_cache:
            cache_hits += 1

        if use_stock and (force or not used_cache or not deck.slides[0].photo_path):
            deck, cover_key = resolve_fn(
                deck,
                cfg,
                post_dir=post_dir,
                reserved_cover_keys=reserved_cover_keys,
                enable_vision_qa=enable_vision_qa,
            )
            if cover_key is not None:
                reserved_cover_keys.add(cover_key)
            # Persist resolved photo paths back to deck.json for reuse/dedup.
            tmp_path = deck_path.with_suffix(".json.tmp")
            tmp_path.write_text(deck.model_dump_json(indent=2), encoding="utf-8")
            tmp_path.replace(deck_path)

        exported = render_carousel_deck(deck, post_dir, cfg, theme=theme)
        new_posts.append(exported)

    final_posts = (
        merge_post_exports(report_path, bundle.run_date, order_by_id, new_posts)
        if parsed_ids is not None
        else new_posts
    )
    report = CarouselsExportReport(
        run_date=bundle.run_date,
        posts_dir=str(posts_dir),
        source_stories_path=str(stories_path),
        posts=final_posts,
    )
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    if cache_hits:
        print(f"[carousels] reused {cache_hits} cached deck.json file(s)")
    return report, report_path


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for standalone 4:5 Instagram carousel generation."""
    parser = argparse.ArgumentParser(
        description=(
            "TubeProject standalone 4:5 Instagram carousel generator "
            "(reads stories.json directly; zero video/TTS dependencies)."
        )
    )
    parser.add_argument("--date", default=None, help="Run date YYYY-MM-DD")
    parser.add_argument(
        "--stories-path",
        default=None,
        help="Optional explicit path to stories.json",
    )
    parser.add_argument(
        "--story-ids",
        action="append",
        default=None,
        help="Explicit story_id(s) to generate (comma-separated or repeatable)",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=_DEFAULT_CAROUSEL_COUNT,
        help=(
            "Number of stories when --story-ids is omitted "
            f"(default: {_DEFAULT_CAROUSEL_COUNT})"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate deck.json even when cached story content matches",
    )
    parser.add_argument(
        "--no-stock",
        action="store_true",
        help="Render branded Deep Navy slides without stock photo lookup",
    )
    parser.add_argument(
        "--no-vision-qa",
        action="store_true",
        help="Skip Gemini Vision QA during stock photo lookup (offline dev only)",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    ep_dir = cfg.project_root / "output" / run_date.isoformat()
    stories_path = (
        Path(args.stories_path) if args.stories_path else ep_dir / "stories.json"
    )

    t0 = time.monotonic()
    report, report_path = generate_carousels(
        stories_path,
        cfg,
        output_dir=ep_dir,
        story_ids=args.story_ids,
        count=args.count,
        force=args.force,
        use_stock=not args.no_stock,
        enable_vision_qa=not args.no_vision_qa,
    )
    elapsed = time.monotonic() - t0
    iso = run_date.isoformat()
    print(f"[carousels] generated {len(report.posts)} carousel(s) -> {report_path}")
    print_stage_summary(
        "carousels",
        status="OK",
        duration_sec=elapsed,
        run_date=iso,
        counts={"carousels": len(report.posts)},
        warnings=0,
        artifact=report_path,
        next_cmd=f"python -m src.meta_uploader schedule --date {iso} --posts-only",
    )
    return 0
