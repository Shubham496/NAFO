"""Automated beat-level contact-sheet & review-digest generator (Rule #22).

Produces low-token keyframe contact sheets (1 mid-beat frame per beat + optional
card-boundary transition frames) and a compact ``review_digest.md`` under
``output/YYYY-MM-DD/review/`` so Visual QA runs without ad-hoc ffmpeg commands.
"""

from __future__ import annotations

import argparse
import math
import subprocess
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Sequence

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

from src.assembler.captions import build_beat_slots, group_slots_into_chapters
from src.config_loader import load_config
from src.episode_ops import find_audio_anomalies
from src.gather import resolve_timezone
from src.qa import PrePublishQaReport
from src.schemas import EpisodeManifest, EpisodeScript

_DEFAULT_COLS = 4
_DEFAULT_ROWS = 3
_LABEL_BAR_H = 34
_LONG_HOLD_SEC = 5.5


def _parse_csv_arg(raw_values: Optional[Sequence[str]]) -> list[str]:
    if not raw_values:
        return []
    out: list[str] = []
    for raw in raw_values:
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in out:
                out.append(cleaned)
    return out


def _load_label_font(size: int = 15) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _extract_frame(
    ffmpeg_exe: str,
    video_path: Path,
    timestamp_sec: float,
    dest_path: Path,
    width: int,
    height: int,
) -> bool:
    """Extract one scaled frame at ``timestamp_sec`` using fast input seeking."""
    cmd = [
        ffmpeg_exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black",
        str(dest_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode == 0 and dest_path.is_file()


def _build_tile_specs(
    script: EpisodeScript,
    manifest: EpisodeManifest,
    cfg_obj: object,
    *,
    only_chapters: Optional[set[str]] = None,
    include_transitions: bool = True,
) -> list[dict[str, object]]:
    """Build ordered mid-beat (+ card-boundary transition) frame specs."""
    slots = build_beat_slots(script, manifest, cfg_obj)  # type: ignore[arg-type]
    chapters = group_slots_into_chapters(slots)
    specs: list[dict[str, object]] = []
    prev_is_card: Optional[bool] = None
    prev_beat_id = ""

    for ch_idx, ch_slots in enumerate(chapters):
        ch_id = f"ch_{ch_idx:02d}"
        selected = only_chapters is None or ch_id in only_chapters
        for slot in ch_slots:
            t_start = (
                slot.timing.start_sec
                if slot.timing.start_sec is not None
                else slot.start_sec
            )
            dur = slot.timing.duration_sec
            provider = slot.timing.visual_asset.provider
            is_card = provider == "local_card"
            is_fallback = (
                is_card
                and slot.beat.section in {"story", "context"}
                and slot.beat.visual_type != "stat_card"
            )
            if (
                include_transitions
                and selected
                and prev_is_card is not None
                and prev_is_card != is_card
            ):
                specs.append(
                    {
                        "kind": "transition",
                        "chapter_id": ch_id,
                        "beat_id": slot.beat.beat_id,
                        "story_id": slot.beat.story_id or slot.beat.section,
                        "provider": provider,
                        "duration_sec": dur,
                        "timestamp_sec": max(0.0, t_start + 0.08),
                        "is_fallback": False,
                        "is_long_hold": False,
                        "label": (f"CUT {prev_beat_id}>{slot.beat.beat_id} {provider}"),
                    }
                )
            if selected:
                specs.append(
                    {
                        "kind": "mid",
                        "chapter_id": ch_id,
                        "beat_id": slot.beat.beat_id,
                        "story_id": slot.beat.story_id or slot.beat.section,
                        "provider": provider,
                        "duration_sec": dur,
                        "timestamp_sec": max(0.0, t_start + dur * 0.5),
                        "is_fallback": is_fallback,
                        "is_long_hold": dur > _LONG_HOLD_SEC,
                        "label": (
                            f"{slot.beat.beat_id} | {ch_id} | {dur:.1f}s | {provider}"
                        ),
                    }
                )
            prev_is_card = is_card
            prev_beat_id = slot.beat.beat_id
    return specs


def _render_sheet(
    tiles: list[tuple[Path, dict[str, object]]],
    output_path: Path,
    *,
    tile_w: int,
    tile_h: int,
    cols: int,
    rows: int,
) -> Path:
    cell_h = tile_h + _LABEL_BAR_H
    sheet = Image.new("RGB", (cols * tile_w, rows * cell_h), (12, 16, 28))
    draw = ImageDraw.Draw(sheet)
    font = _load_label_font(15)

    for idx, (frame_path, meta) in enumerate(tiles):
        col = idx % cols
        row = idx // cols
        x0 = col * tile_w
        y0 = row * cell_h
        if frame_path.is_file():
            with Image.open(frame_path) as img:
                sheet.paste(img.convert("RGB"), (x0, y0))
        border_color = (56, 189, 248)  # cyan for transition
        if meta["kind"] == "mid":
            if meta["is_fallback"]:
                border_color = (255, 210, 63)  # signal yellow
            elif meta["is_long_hold"]:
                border_color = (239, 68, 68)  # red
            else:
                border_color = (34, 197, 94)  # green
        draw.rectangle(
            [x0, y0, x0 + tile_w - 1, y0 + cell_h - 1], outline=border_color, width=3
        )
        draw.rectangle(
            [x0, y0 + tile_h, x0 + tile_w - 1, y0 + cell_h - 1], fill=(12, 23, 71)
        )
        draw.text(
            (x0 + 8, y0 + tile_h + 8),
            str(meta["label"])[:54],
            fill=(255, 255, 255),
            font=font,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG", optimize=True)
    return output_path


def _write_review_digest(
    episode_dir: Path,
    script: EpisodeScript,
    manifest: EpisodeManifest,
    specs: list[dict[str, object]],
    sheet_paths: list[Path],
    output_path: Path,
) -> Path:
    providers = Counter(b.visual_asset.provider for b in manifest.beats)
    fallbacks = [str(s["beat_id"]) for s in specs if s["is_fallback"]]
    long_holds = [
        f"{s['beat_id']} ({float(s['duration_sec']):.2f}s)"
        for s in specs
        if s["is_long_hold"]
    ]
    anomalies = find_audio_anomalies(episode_dir)
    lines = [
        f"# Review Digest — `{episode_dir.name}`",
        "",
        f"- **Preset**: `{manifest.style_preset}` | "
        f"**Duration**: `{manifest.total_duration_sec:.2f}s` | "
        f"**Beats**: `{len(manifest.beats)}` | "
        f"**Tiles**: `{len(specs)}` | **Sheets**: `{len(sheet_paths)}`",
        "- **Providers**: "
        + ", ".join(f"{k}={v}" for k, v in sorted(providers.items())),
        "- **Border legend**: green=photo/entity · yellow=fallback card · "
        "red=hold >5.5s · cyan=card/photo cut",
    ]
    qa_path = episode_dir / "qa_report.json"
    if qa_path.is_file():
        qa = PrePublishQaReport.model_validate_json(qa_path.read_text(encoding="utf-8"))
        lines.append(
            f"- **QA**: passed=`{qa.passed}` | errors=`{len(qa.errors)}` | "
            f"warnings=`{len(qa.warnings)}`"
        )
    if fallbacks:
        lines.append(
            f"- **Fallback cards ({len(fallbacks)})**: " + ", ".join(fallbacks)
        )
    if long_holds:
        lines.append(
            f"- **Long holds >5.5s ({len(long_holds)})**: " + ", ".join(long_holds[:12])
        )
    if anomalies["cps_outliers"]:
        lines.append(
            "- **Audio CPS outliers**: "
            + ", ".join(
                f"{a['beat_id']} ({a['kind']} {a['ratio']}x)"
                for a in anomalies["cps_outliers"][:10]
            )
        )
    lines.append("\n## Contact Sheets")
    per_sheet = max(1, math.ceil(len(specs) / max(1, len(sheet_paths))))
    for idx, sp in enumerate(sheet_paths):
        chunk = specs[idx * per_sheet : (idx + 1) * per_sheet]
        mids = [str(c["beat_id"]) for c in chunk if c["kind"] == "mid"]
        span = f"{mids[0]}..{mids[-1]}" if mids else "transitions"
        lines.append(f"- `{sp.name}`: {span} ({len(chunk)} tiles)")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def generate_review_pack(
    episode_dir: Path,
    cfg: object,
    *,
    only_chapters: Optional[Sequence[str]] = None,
    cols: int = _DEFAULT_COLS,
    rows: int = _DEFAULT_ROWS,
    include_transitions: bool = True,
    ffmpeg_exe: Optional[str] = None,
) -> tuple[list[Path], Path]:
    """Generate contact sheets + ``review_digest.md`` under ``episode_dir/review/``."""
    script_path = episode_dir / "script.json"
    manifest_path = episode_dir / "manifest.json"
    video_path = episode_dir / "final.mp4"
    for req in (script_path, manifest_path, video_path):
        if not req.is_file():
            raise FileNotFoundError(f"Required artifact missing: {req}")

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    manifest = EpisodeManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    chapter_filter = set(only_chapters) if only_chapters else None
    specs = _build_tile_specs(
        script,
        manifest,
        cfg,
        only_chapters=chapter_filter,
        include_transitions=include_transitions,
    )
    if not specs:
        raise ValueError(
            f"No matching beats for chapters={sorted(chapter_filter or [])}"
        )

    is_vertical = manifest.style_preset == "mews_9x16"
    tile_w, tile_h = (270, 480) if is_vertical else (480, 270)
    review_dir = episode_dir / "review"
    frames_dir = review_dir / "_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    exe = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()

    extracted: list[tuple[Path, dict[str, object]]] = []
    for idx, meta in enumerate(specs):
        frame_path = frames_dir / f"tile_{idx:03d}.jpg"
        _extract_frame(
            exe,
            video_path,
            float(meta["timestamp_sec"]),
            frame_path,
            tile_w,
            tile_h,
        )
        extracted.append((frame_path, meta))

    per_sheet = max(1, cols * rows)
    sheet_paths: list[Path] = []
    prefix = "patch_" if chapter_filter else "sheet_"
    for sheet_idx in range(0, len(extracted), per_sheet):
        num = (sheet_idx // per_sheet) + 1
        out_path = review_dir / f"{prefix}{num:02d}.png"
        sheet_paths.append(
            _render_sheet(
                extracted[sheet_idx : sheet_idx + per_sheet],
                out_path,
                tile_w=tile_w,
                tile_h=tile_h,
                cols=cols,
                rows=rows,
            )
        )

    digest_path = review_dir / (
        "patch_digest.md" if chapter_filter else "review_digest.md"
    )
    _write_review_digest(episode_dir, script, manifest, specs, sheet_paths, digest_path)
    for frame_path, _ in extracted:
        frame_path.unlink(missing_ok=True)
    try:
        frames_dir.rmdir()
    except OSError:
        pass
    return sheet_paths, digest_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate beat-level contact sheets & compact review digest"
    )
    parser.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    parser.add_argument("--output-dir", default=None, help="Explicit episode dir")
    parser.add_argument(
        "--only-chapters",
        action="append",
        default=None,
        help="Optional comma-separated/repeatable chapter IDs (e.g. ch_03)",
    )
    parser.add_argument("--cols", type=int, default=_DEFAULT_COLS)
    parser.add_argument("--rows", type=int, default=_DEFAULT_ROWS)
    parser.add_argument("--no-transitions", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for ``python -m src.review_pack``."""
    args = _build_parser().parse_args(argv)
    cfg = load_config()
    if args.output_dir:
        episode_dir = Path(args.output_dir)
    else:
        tz = resolve_timezone(cfg.channel.channel.timezone)
        run_date = (
            date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
        )
        episode_dir = cfg.project_root / "output" / run_date.isoformat()

    only_ch = _parse_csv_arg(args.only_chapters) or None
    sheets, digest = generate_review_pack(
        episode_dir,
        cfg,
        only_chapters=only_ch,
        cols=max(1, args.cols),
        rows=max(1, args.rows),
        include_transitions=not args.no_transitions,
    )
    print(f"[review-pack] Generated {len(sheets)} sheet(s) + {digest}")
    for sp in sheets:
        print(f"  {sp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
