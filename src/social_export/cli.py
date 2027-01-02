"""Episode-level social export orchestrator and CLI entrypoint."""

from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable, Optional

from src.assembler import assemble_episode
from src.cards import _resolve_active_theme
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VideoEncoder,
    VisualAsset,
)
from src.scriptwriter import require_approved_script
from src.tts import TtsTimingsReport
from src.video_review import require_video_review_signoff

from .carousel import export_story_carousel
from .models import (
    DEFAULT_SOCIAL_EXPORT_WORKERS,
    SocialExportReport,
    StoryPostExport,
    StoryShortExport,
    _cover_photo_key,
    _merge_social_report,
    _parse_story_ids,
    _select_reel_cover_beat,
    extract_story_groups,
)
from .shorts import export_story_short

_LOGGER = logging.getLogger(__name__)


def export_episode_social(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    include_shorts: bool = True,
    include_posts: bool = True,
    story_ids: Optional[Iterable[str]] = None,
    short_story_ids: Optional[Iterable[str]] = None,
    post_story_ids: Optional[Iterable[str]] = None,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    allow_unapproved: bool = False,
    allow_unreviewed: bool = False,
    require_photo_cover: bool = True,
    max_workers: int = DEFAULT_SOCIAL_EXPORT_WORKERS,
    assemble_fn: Callable[..., tuple[EpisodeManifest, Path, Path]] = assemble_episode,
) -> tuple[SocialExportReport, Path]:
    """Export per-story Reels/Shorts MP4s and 4:5 Instagram carousels for an episode."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    ep_dir = output_dir or script_path.parent
    if not allow_unapproved and not allow_unreviewed:
        require_video_review_signoff(ep_dir, require_qa_report=True)
    manifest_path = ep_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Episode manifest not found: {manifest_path}")
    manifest = EpisodeManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )

    timings_path = ep_dir / "audio" / "timings.json"
    timings_report = (
        TtsTimingsReport.model_validate_json(timings_path.read_text(encoding="utf-8"))
        if timings_path.is_file()
        else None
    )

    social_dir = ep_dir / "social"
    social_dir.mkdir(parents=True, exist_ok=True)
    theme = _resolve_active_theme(cfg)
    story_groups = extract_story_groups(script)
    selected_ids = _parse_story_ids(story_ids)
    reel_ids = _parse_story_ids(short_story_ids)
    carousel_ids = _parse_story_ids(post_story_ids)
    separate_mode = reel_ids is not None or carousel_ids is not None
    if selected_ids is not None and separate_mode:
        raise ValueError("Do not combine story_ids with short_story_ids/post_story_ids")
    if reel_ids is not None and carousel_ids is not None:
        overlap = [sid for sid in reel_ids if sid in set(carousel_ids)]
        if overlap:
            raise ValueError(
                "Reels and Posts must use separate stories "
                f"(overlap: {', '.join(overlap)})"
            )

    order_by_id = {ref.story_id: idx for idx, (ref, _) in enumerate(story_groups, 1)}
    checked_ids: list[str] = []
    for group_ids in (selected_ids, reel_ids, carousel_ids):
        if group_ids is not None:
            checked_ids.extend(group_ids)
    if checked_ids:
        unknown = [sid for sid in dict.fromkeys(checked_ids) if sid not in order_by_id]
        if unknown:
            raise ValueError(
                f"Unknown story_id(s) for social export: {', '.join(unknown)}"
            )

    reel_set = set(reel_ids) if reel_ids is not None else None
    post_set = set(carousel_ids) if carousel_ids is not None else None
    if separate_mode:
        union_set = (reel_set or set()) | (post_set or set())
        indexed_groups = [
            (idx, group)
            for idx, group in enumerate(story_groups, start=1)
            if group[0].story_id in union_set
        ]
    elif selected_ids is not None:
        selected_set = set(selected_ids)
        indexed_groups = [
            (idx, group)
            for idx, group in enumerate(story_groups, start=1)
            if group[0].story_id in selected_set
        ]
    else:
        indexed_groups = list(enumerate(story_groups, start=1))

    report_path = social_dir / "social_export.json"
    timing_by_id = {b.beat_id: b for b in manifest.beats}
    groups_by_id = {ref.story_id: beats for ref, beats in story_groups}
    reserved_cover_keys: set[str] = set()
    if (selected_ids is not None or separate_mode) and report_path.is_file():
        existing_rep = SocialExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        reexport_short_ids = {
            ref.story_id
            for _, (ref, _) in indexed_groups
            if include_shorts
            and (
                not separate_mode or (reel_set is not None and ref.story_id in reel_set)
            )
        }
        if existing_rep.run_date == script.run_date:
            for prev_short in existing_rep.shorts:
                if prev_short.story_id in reexport_short_ids:
                    continue
                prev_beats = groups_by_id.get(prev_short.story_id, [])
                if prev_beats:
                    prev_bt = timing_by_id.get(prev_beats[0].beat_id)
                    prev_key = _cover_photo_key(
                        prev_bt.visual_asset if prev_bt else None
                    )
                    if prev_key is not None:
                        reserved_cover_keys.add(prev_key)

    # Reserve unique non-card Reel covers serially in episode order so parallel
    # workers never race on cross-story photo deduplication.
    reel_cover_override: dict[str, Optional[VisualAsset]] = {}
    skipped_reel_ids: set[str] = set()
    if require_photo_cover and include_shorts:
        for _, (ref, beats) in indexed_groups:
            want_short_check = not separate_mode or (
                reel_set is not None and ref.story_id in reel_set
            )
            if not want_short_check:
                continue
            cover_beat, cover_key, promoted, reason = _select_reel_cover_beat(
                beats, timing_by_id, reserved_cover_keys
            )
            if cover_beat is None or cover_key is None:
                skipped_reel_ids.add(ref.story_id)
                _LOGGER.warning(
                    "[IG-4] Skipping Reel for story %s (%s): no unique photo cover",
                    ref.story_id,
                    reason,
                )
                print(
                    f"[WARN] Skipping Reel for {ref.story_id} ({reason}): "
                    "no unique photo cover available"
                )
                continue
            reserved_cover_keys.add(cover_key)
            if promoted:
                promo_asset = timing_by_id[cover_beat.beat_id].visual_asset
                reel_cover_override[ref.story_id] = promo_asset
                _LOGGER.info(
                    "[IG-4] Promoted %s photo onto Reel cover for story %s",
                    cover_beat.beat_id,
                    ref.story_id,
                )

    def _export_one_story(
        item: tuple[int, tuple[StorySourceRef, list[ScriptBeat]]],
    ) -> tuple[Optional[StoryShortExport], Optional[StoryPostExport]]:
        idx, (ref, beats) = item
        short_out: Optional[StoryShortExport] = None
        post_out: Optional[StoryPostExport] = None
        want_short = (
            include_shorts
            and ref.story_id not in skipped_reel_ids
            and (
                not separate_mode or (reel_set is not None and ref.story_id in reel_set)
            )
        )
        want_post = include_posts and (
            not separate_mode or (post_set is not None and ref.story_id in post_set)
        )
        if want_short:
            short_out = export_story_short(
                idx,
                ref,
                beats,
                script,
                manifest,
                timings_report,
                cfg,
                social_dir,
                cover_visual_override=reel_cover_override.get(ref.story_id),
                music_path=music_path,
                preferred_encoder=preferred_encoder,
                assemble_fn=assemble_fn,
            )
        if want_post:
            post_out = export_story_carousel(
                idx,
                ref,
                beats,
                manifest,
                cfg,
                social_dir,
                theme=theme,
            )
        return short_out, post_out

    workers = max(1, min(max_workers, len(indexed_groups))) if indexed_groups else 1
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pair_results = list(pool.map(_export_one_story, indexed_groups))
    else:
        pair_results = [_export_one_story(item) for item in indexed_groups]

    shorts = [s for s, _ in pair_results if s is not None]
    posts = [p for _, p in pair_results if p is not None]

    if selected_ids is not None or separate_mode:
        shorts, posts = _merge_social_report(
            report_path, script.run_date, order_by_id, shorts, posts
        )

    report = SocialExportReport(
        run_date=script.run_date,
        social_dir=str(social_dir),
        shorts=shorts,
        posts=posts,
    )
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report, report_path


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for per-story Reels/Shorts & Instagram carousel export."""
    parser = argparse.ArgumentParser(
        description="TubeProject: Per-story Reels/Shorts & Instagram carousel exporter"
    )
    parser.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    parser.add_argument("--shorts-only", action="store_true")
    parser.add_argument("--posts-only", action="store_true")
    parser.add_argument(
        "--encoder",
        choices=("h264_amf", "libx264", "h264_nvenc", "h264_qsv"),
        default="h264_amf",
    )
    parser.add_argument("--music", default=None)
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_SOCIAL_EXPORT_WORKERS,
        help="Concurrent worker threads for per-story exports (default 2)",
    )
    parser.add_argument(
        "--story-ids",
        action="append",
        default=None,
        help="Optional story_id(s) to re-export (comma-separated or repeatable)",
    )
    parser.add_argument(
        "--reel-story-ids",
        action="append",
        default=None,
        help="Story IDs exported as Reels only (disjoint from --post-story-ids)",
    )
    parser.add_argument(
        "--post-story-ids",
        action="append",
        default=None,
        help="Story IDs exported as 4:5 Posts only (disjoint from --reel-story-ids)",
    )
    parser.add_argument("--allow-unapproved", action="store_true")
    parser.add_argument(
        "--allow-unreviewed",
        action="store_true",
        help="Skip qa_report.json and video_review.json gate (dev testing only)",
    )
    parser.add_argument(
        "--allow-card-covers",
        action="store_true",
        help="Allow text-only or duplicate covers on IG Reels (overrides IG-4 gate)",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    ep_dir = cfg.project_root / "output" / run_date.isoformat()
    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    report, report_path = export_episode_social(
        ep_dir / "script.json",
        cfg,
        output_dir=ep_dir,
        include_shorts=not args.posts_only,
        include_posts=not args.shorts_only,
        story_ids=args.story_ids,
        short_story_ids=args.reel_story_ids,
        post_story_ids=args.post_story_ids,
        music_path=Path(args.music) if args.music else None,
        preferred_encoder=args.encoder,  # type: ignore[arg-type]
        allow_unapproved=args.allow_unapproved,
        allow_unreviewed=args.allow_unreviewed,
        require_photo_cover=not args.allow_card_covers,
        max_workers=args.workers,
    )
    elapsed = time.monotonic() - t0
    iso = run_date.isoformat()
    print(
        f"[social] exported {len(report.shorts)} shorts, "
        f"{len(report.posts)} carousels -> {report_path}"
    )
    print_stage_summary(
        "social_export",
        status="OK",
        duration_sec=elapsed,
        run_date=iso,
        counts={"shorts": len(report.shorts), "carousels": len(report.posts)},
        warnings=0,
        artifact=report_path,
        next_cmd=f"python -m src.meta_uploader schedule --date {iso}",
    )
    return 0
