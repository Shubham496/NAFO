"""Stage 5/6 (Task 5.3): High-contrast 1280x720 episode thumbnail generator.

Generates broadcast-grade ``1280x720`` PNG thumbnails into
``output/YYYY-MM-DD/thumbnail.png`` using only verified local episode visuals
(copyright-safe stock photos or rendered cards from ``manifest.json``) and the
active NAFO theme from ``src/theme.py``.

Supports two high-contrast layouts:
  - ``collage``: 4-panel ``2x2`` visual grid with centered high-contrast dark
    banner, category kicker, and story-count/date subtitle (ideal for
    ``briefing_16x9`` multi-story episodes).
  - ``hero``: Full-bleed darkened hero image with top ``[NAFO]`` brand badge,
    category/date kicker, and bold per-line white highlight-strip headline
    (ideal for ``mews_9x16`` shorts or episodes with fewer than 4 distinct
    visuals).
"""

from __future__ import annotations

import argparse
import re
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

from PIL import Image, ImageDraw, ImageFont

from src.cards import (
    _draw_brand_badge,
    _draw_grid_backdrop,
    _draw_highlight_strips,
    _resolve_active_theme,
    _wrap_text,
)
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import EpisodeManifest, EpisodeScript, ScriptBeat
from src.scriptwriter import require_approved_script
from src.theme import (
    FontRole,
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)

THUMBNAIL_WIDTH = 1280
THUMBNAIL_HEIGHT = 720
ThumbnailLayout = Literal["auto", "collage", "hero"]

_CATEGORY_SEP_RE = re.compile(r"[·•|/,-]+")
_NON_ALNUM_RE = re.compile(r"[^A-Za-z0-9&+\- ]+")


def _fit_cover(image: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center-crop and resize ``image`` cleanly to fill ``(target_w, target_h)``."""
    src = image.convert("RGBA")
    src_w, src_h = src.size
    if src_w <= 0 or src_h <= 0:
        raise ValueError(f"Invalid image dimensions: {src.size}")

    target_ratio = target_w / target_h
    src_ratio = src_w / src_h
    if src_ratio > target_ratio:
        new_w = max(1, int(round(src_h * target_ratio)))
        left = (src_w - new_w) // 2
        box = (left, 0, left + new_w, src_h)
    else:
        new_h = max(1, int(round(src_w / target_ratio)))
        top = (src_h - new_h) // 2
        box = (0, top, src_w, top + new_h)

    cropped = src.crop(box)
    return cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _fit_font_to_width(
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    role: FontRole,
    text: str,
    start_size: int,
    max_width: int,
    min_size: int = 22,
) -> ImageFont.FreeTypeFont:
    """Shrink font size step-by-step until ``text`` fits within ``max_width``."""
    size = start_size
    while size > min_size:
        font = theme.font(role, size)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return theme.font(role, min_size)


def _apply_vertical_scrim(
    canvas: Image.Image,
    top_rgb: tuple[int, int, int],
    *,
    y_start: int,
    y_end: int,
    alpha_start: int,
    alpha_end: int,
) -> None:
    """Overlay a smooth vertical alpha scrim across ``y_start..y_end``."""
    width, height = canvas.size
    y0 = max(0, y_start)
    y1 = min(height, y_end)
    span = max(1, y1 - y0)
    scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    for y in range(y0, y1):
        t = (y - y0) / max(1, span - 1)
        alpha = int(round(alpha_start + (alpha_end - alpha_start) * t))
        draw.line([(0, y), (width - 1, y)], fill=(*top_rgb, alpha))
    canvas.alpha_composite(scrim)


def _resolve_existing_visual_path(
    raw_path: str, project_root: Path, episode_dir: Path
) -> Optional[Path]:
    """Resolve an existing visual asset path cleanly."""
    candidate = Path(raw_path)
    if candidate.is_file():
        return candidate
    for base in (episode_dir, project_root):
        joined = base / candidate
        if joined.is_file():
            return joined
    return None


def select_thumbnail_visuals(
    script: EpisodeScript,
    manifest: Optional[EpisodeManifest],
    *,
    project_root: Path,
    episode_dir: Path,
    max_panels: int = 4,
) -> list[tuple[ScriptBeat, Path]]:
    """Select distinct local visuals from ``manifest.json``, preferring stock photos."""
    beat_by_id = {b.beat_id: b for b in script.beats}
    candidates: list[tuple[ScriptBeat, Path, int]] = []

    if manifest is not None:
        for timing in manifest.beats:
            beat = beat_by_id.get(timing.beat_id)
            if beat is None:
                continue
            path = _resolve_existing_visual_path(
                timing.visual_asset.local_path, project_root, episode_dir
            )
            if path is None:
                continue
            priority = 0 if beat.visual_type == "stock_photo" else 1
            # Demote failed-closed local_card fallbacks below real stock photos.
            if timing.visual_asset.provider == "local_card" and priority == 0:
                priority = 1
            candidates.append((beat, path, priority))
    else:
        visuals_dir = episode_dir / "visuals"
        if visuals_dir.is_dir():
            for beat in script.beats:
                for ext in (".jpg", ".jpeg", ".png", ".webp"):
                    probe = visuals_dir / f"{beat.beat_id}{ext}"
                    if probe.is_file():
                        priority = 0 if beat.visual_type == "stock_photo" else 1
                        candidates.append((beat, probe, priority))
                        break

    candidates.sort(key=lambda item: item[2])

    selected: list[tuple[ScriptBeat, Path]] = []
    seen_paths: set[str] = set()
    seen_stories: set[str] = set()

    # Pass 1: maximize story diversity across panels.
    for beat, path, _ in candidates:
        key = str(path.resolve())
        story_key = beat.story_id or beat.beat_id
        if key in seen_paths or story_key in seen_stories:
            continue
        seen_paths.add(key)
        seen_stories.add(story_key)
        selected.append((beat, path))
        if len(selected) >= max_panels:
            return selected

    # Pass 2: fill any remaining slots with distinct image files.
    for beat, path, _ in candidates:
        key = str(path.resolve())
        if key in seen_paths:
            continue
        seen_paths.add(key)
        selected.append((beat, path))
        if len(selected) >= max_panels:
            break

    return selected


def _short_topic_token(beat: ScriptBeat) -> str:
    """Extract a 1-2 word uppercase topic chip from a beat's metadata."""
    if beat.category:
        raw = _CATEGORY_SEP_RE.split(beat.category.strip())[0].strip()
        cleaned = _NON_ALNUM_RE.sub("", raw).strip()
        if cleaned:
            words = cleaned.split()
            return " ".join(words[:2]).upper()

    fallback = (beat.chapter_title or beat.on_screen_text or "").strip()
    cleaned = _NON_ALNUM_RE.sub("", fallback).strip()
    words = [w for w in cleaned.split() if len(w) > 2]
    if not words:
        words = cleaned.split()
    return " ".join(words[:2]).upper() if words else "NEWS"


def build_thumbnail_kicker(
    script: EpisodeScript,
    selected: list[tuple[ScriptBeat, Path]],
    override: Optional[str] = None,
) -> str:
    """Build concise uppercase kicker text (e.g., ``INFRA · AI · EV · CYBER``)."""
    if override and override.strip():
        return override.strip().upper()

    tokens: list[str] = []
    seen: set[str] = set()
    for beat, _ in selected:
        tok = _short_topic_token(beat)
        if tok and tok not in seen:
            seen.add(tok)
            tokens.append(tok)
        if len(tokens) >= 4:
            break

    if len(tokens) < 2:
        for beat in script.beats:
            if beat.section not in {"story", "context"}:
                continue
            tok = _short_topic_token(beat)
            if tok and tok not in seen:
                seen.add(tok)
                tokens.append(tok)
            if len(tokens) >= 4:
                break

    if tokens:
        return " · ".join(tokens)
    return script.episode_title.strip().upper()


def build_hero_headline(
    script: EpisodeScript,
    selected: list[tuple[ScriptBeat, Path]],
    override: Optional[str] = None,
) -> str:
    """Select concise high-impact English headline text for hero thumbnails."""
    if override and override.strip():
        return override.strip()
    for beat, _ in selected:
        if beat.on_screen_text and beat.on_screen_text.strip():
            return beat.on_screen_text.strip()
    for beat in script.beats:
        if beat.section == "story" and beat.on_screen_text:
            return beat.on_screen_text.strip()
    return script.episode_title.strip()


def _build_collage_subtitle(
    script: EpisodeScript,
    theme: ResolvedTheme,
    override: Optional[str] = None,
) -> str:
    """Format crisp subtitle bar for 4-panel briefing thumbnails."""
    if override and override.strip():
        return override.strip().upper()
    story_count = len(script.stories_used)
    story_word = "STORY" if story_count == 1 else "STORIES"
    date_label = script.run_date.strftime("%b %d, %Y").upper()
    return f"{story_count} {story_word} · {date_label} · {theme.brand.badge_text}"


def render_collage_thumbnail(
    panel_paths: list[Path],
    kicker: str,
    subtitle: str,
    theme: ResolvedTheme,
    *,
    width: int = THUMBNAIL_WIDTH,
    height: int = THUMBNAIL_HEIGHT,
) -> Image.Image:
    """Render a 1280x720 4-panel high-contrast collage thumbnail."""
    if len(panel_paths) < 4:
        raise ValueError(
            f"Collage thumbnail requires 4 visual panels, got {len(panel_paths)}"
        )

    canvas = Image.new("RGBA", (width, height), theme.rgba("bg_dark", 255))
    half_w = width // 2
    half_h = height // 2
    quadrants = [
        (0, 0, half_w, half_h),
        (half_w, 0, width - half_w, half_h),
        (0, half_h, half_w, height - half_h),
        (half_w, half_h, width - half_w, height - half_h),
    ]
    for path, (qx, qy, qw, qh) in zip(panel_paths[:4], quadrants):
        with Image.open(path) as src:
            tile = _fit_cover(src, qw, qh)
        canvas.paste(tile, (qx, qy))

    # Subtle darkening across middle band so the central banner never fights glare.
    _apply_vertical_scrim(
        canvas,
        theme.rgb("bg_dark"),
        y_start=0,
        y_end=int(height * 0.24),
        alpha_start=185,
        alpha_end=15,
    )
    _apply_vertical_scrim(
        canvas,
        theme.rgb("bg_dark"),
        y_start=int(height * 0.30),
        y_end=int(height * 0.72),
        alpha_start=90,
        alpha_end=115,
    )

    draw = ImageDraw.Draw(canvas)
    grid_color = theme.rgba("accent_primary", 255)
    divider_px = 6
    draw.line([(half_w, 0), (half_w, height)], fill=grid_color, width=divider_px)
    draw.line([(0, half_h), (width, half_h)], fill=grid_color, width=divider_px)

    # Top-left compact [NAFO] badge.
    _draw_brand_badge(draw, theme, 36, 26, "", badge_h=44)

    # Centered high-contrast banner box.
    banner_margin_x = 84
    banner_top = int(height * 0.34)
    banner_bottom = int(height * 0.67)
    banner_box = [
        (banner_margin_x, banner_top),
        (width - banner_margin_x, banner_bottom),
    ]
    draw.rectangle(
        banner_box,
        fill=theme.rgba("bg_dark", 240),
        outline=grid_color,
        width=4,
    )

    inner_max_w = (width - banner_margin_x * 2) - 56
    scale = theme.typography.scale_16x9
    kicker_font = _fit_font_to_width(
        draw,
        theme,
        "display",
        kicker,
        scale.thumbnail_kicker + 10,
        inner_max_w,
        min_size=26,
    )
    sub_font = _fit_font_to_width(
        draw,
        theme,
        "headline",
        subtitle,
        scale.thumbnail_title - 4,
        inner_max_w,
        min_size=22,
    )

    mid_y = banner_top + int((banner_bottom - banner_top) * 0.54)
    draw.line(
        [(banner_margin_x + 28, mid_y), (width - banner_margin_x - 28, mid_y)],
        fill=theme.rgba("text_muted", 75),
        width=2,
    )
    draw.text(
        (width // 2, banner_top + (mid_y - banner_top) // 2),
        kicker,
        font=kicker_font,
        fill=theme.rgba("accent_primary", 255),
        anchor="mm",
    )
    draw.text(
        (width // 2, mid_y + (banner_bottom - mid_y) // 2),
        subtitle,
        font=sub_font,
        fill=theme.rgba("text_primary", 255),
        anchor="mm",
    )

    _draw_horizontal_gradient(
        canvas,
        (0, height - 10, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    return canvas


def render_hero_thumbnail(
    hero_path: Optional[Path],
    kicker: str,
    headline: str,
    theme: ResolvedTheme,
    *,
    width: int = THUMBNAIL_WIDTH,
    height: int = THUMBNAIL_HEIGHT,
) -> Image.Image:
    """Render a 1280x720 high-contrast single-hero thumbnail with white strips."""
    if hero_path is not None and hero_path.is_file():
        with Image.open(hero_path) as src:
            canvas = _fit_cover(src, width, height)
    else:
        canvas = _draw_grid_backdrop(
            width,
            height,
            theme.rgba("bg_dark", 255),
            theme.rgba("text_muted", 24),
            theme.rgba("bg_stat", 130),
        )

    # Strong top & lower-half scrims so badge, kicker, and strips stay sharp.
    _apply_vertical_scrim(
        canvas,
        theme.rgb("bg_dark"),
        y_start=0,
        y_end=int(height * 0.28),
        alpha_start=205,
        alpha_end=35,
    )
    _apply_vertical_scrim(
        canvas,
        theme.rgb("bg_dark"),
        y_start=int(height * 0.40),
        y_end=height,
        alpha_start=55,
        alpha_end=235,
    )

    draw = ImageDraw.Draw(canvas)
    pad = 56
    _draw_brand_badge(draw, theme, pad, 38, kicker, badge_h=50)

    scale = theme.typography.scale_16x9
    hl_font = theme.font("headline", scale.thumbnail_kicker + 4)
    lines = _wrap_text(
        draw, headline.upper(), hl_font, width - pad * 2 - 44, max_lines=3
    )
    if not lines:
        lines = [theme.brand.channel_name.upper()]

    bar_rgb = theme.rgb("highlight_bar")
    fg_hex = best_contrast_text(
        theme.palette.highlight_bar,
        theme.palette.text_primary,
        theme.palette.text_on_light,
    )
    fg_rgb = hex_to_rgb(fg_hex)

    sample_box = draw.textbbox((0, 0), "Ag", font=hl_font)
    line_h = max(36, (sample_box[3] - sample_box[1]) + 20)
    total_h = len(lines) * line_h + max(0, len(lines) - 1) * 12
    start_y = height - 48 - total_h
    _draw_highlight_strips(
        draw,
        lines,
        pad,
        start_y,
        hl_font,
        bar_rgb,
        fg_rgb,
        pad_x=20,
        pad_y=10,
        gap=12,
    )

    _draw_horizontal_gradient(
        canvas,
        (0, height - 12, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    return canvas


def generate_episode_thumbnail(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    output_path: Optional[Path] = None,
    kicker_override: Optional[str] = None,
    title_override: Optional[str] = None,
    layout: ThumbnailLayout = "auto",
    allow_unapproved: bool = False,
) -> tuple[Path, Optional[EpisodeManifest]]:
    """Generate ``1280x720`` ``thumbnail.png`` and update ``manifest.json``."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    target_dir = output_dir or script_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = output_path or (target_dir / "thumbnail.png")

    manifest_path = target_dir / "manifest.json"
    manifest: Optional[EpisodeManifest] = None
    if manifest_path.is_file():
        manifest = EpisodeManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )

    theme = _resolve_active_theme(cfg)
    selected = select_thumbnail_visuals(
        script,
        manifest,
        project_root=cfg.project_root,
        episode_dir=target_dir,
        max_panels=4,
    )

    # Keep auto collage strictly for 16:9 episodes with at least 4 distinct assets.
    use_collage = layout == "collage" or (
        layout == "auto"
        and script.style_preset == "briefing_16x9"
        and len(selected) >= 4
    )

    if use_collage:
        if len(selected) < 4:
            raise ValueError(
                "Collage thumbnail requested, but fewer than 4 distinct "
                f"visuals were found ({len(selected)})"
            )
        kicker = build_thumbnail_kicker(script, selected, override=kicker_override)
        subtitle = _build_collage_subtitle(script, theme, override=title_override)
        img = render_collage_thumbnail(
            [path for _, path in selected[:4]],
            kicker,
            subtitle,
            theme,
        )
    else:
        hero_path = selected[0][1] if selected else None
        date_str = script.run_date.strftime("%b %d, %Y").upper()
        topic = _short_topic_token(selected[0][0]) if selected else "BRIEF"
        hero_kicker = (
            kicker_override.strip().upper()
            if kicker_override and kicker_override.strip()
            else f"{topic} · {date_str}"
        )
        headline = build_hero_headline(script, selected, override=title_override)
        img = render_hero_thumbnail(hero_path, hero_kicker, headline, theme)

    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(thumb_path, format="PNG")

    if manifest is not None:
        # Persist thumbnail_path back into manifest.json for QA and upload stages.
        manifest = manifest.model_copy(update={"thumbnail_path": str(thumb_path)})
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

    return thumb_path, manifest


def main() -> None:
    """CLI entrypoint for Task 5.3 high-contrast 1280x720 thumbnail generation."""
    parser = argparse.ArgumentParser(
        description="TubeProject: 1280x720 high-contrast thumbnail generator"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--layout",
        choices=("auto", "collage", "hero"),
        default="auto",
        help="Thumbnail layout: auto (4-panel collage for 16:9, hero for 9:16)",
    )
    parser.add_argument(
        "--kicker",
        default=None,
        help="Optional override for thumbnail kicker text",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Optional override for subtitle (collage) or headline (hero)",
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
    thumb_path, _ = generate_episode_thumbnail(
        script_path=episode_dir / "script.json",
        cfg=cfg,
        output_dir=episode_dir,
        kicker_override=args.kicker,
        title_override=args.title,
        layout=args.layout,  # type: ignore[arg-type]
        allow_unapproved=args.allow_unapproved,
    )
    print(f"Generated {thumb_path} ({THUMBNAIL_WIDTH}x{THUMBNAIL_HEIGHT})")


if __name__ == "__main__":
    main()
