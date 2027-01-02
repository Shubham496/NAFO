"""Stage 4 (Task 4.2): Pillow-based branded card and reusable template renderer.

Renders crisp, broadcast-ready ``16:9`` (``1920x1080``) and ``9:16``
(``1080x1920``) PNG cards for ``chapter_card``, ``headline_card``,
``stat_card`` (dark maroon emphasis cards), ``quote_card``, and timeline/split
cards using ``assets/templates/``, ``assets/brand/frames/``, and the active
NAFO theme from ``src/theme.py``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import yaml
from PIL import Image, ImageDraw, ImageFont

from src.config_loader import AppConfig
from src.schemas import ScriptBeat, StylePreset
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    render_logo_badge,
    render_news_frame_16x9,
    render_news_frame_9x16,
    resolve_theme,
)

_TIMELINE_SPLIT_RE = re.compile(r"\s*(?:->|→|\bvs\.?\b|\|)\s*", re.IGNORECASE)
_BARE_NUMBER_RE = re.compile(r"^[\d,]+(?:\.\d+)?$")
_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")


def format_stat_value_with_context(
    stat_value: str, stat_label: Optional[str] = None
) -> str:
    """Attach unit context to bare numeric stat values (e.g. ``17`` -> ``17 YEARS``)."""
    val = stat_value.strip()
    if not val or not _BARE_NUMBER_RE.match(val) or not stat_label:
        return val
    words = [w.strip(".,:;!?()[]{}") for w in stat_label.strip().split()]
    words = [w for w in words if w]
    if not words:
        return val
    # Handle bare numbers like "17" using stat_label's leading noun as unit context.
    first = words[0].lower()
    if first == "age":
        return f"AGE {val}"
    if first not in {"total", "number", "count", "share", "value", "figure"}:
        return f"{val} {words[0].upper()}"
    return val


def load_template_spec(project_root: Path, style_preset: StylePreset) -> dict[str, Any]:
    """Load reusable template metadata from ``assets/templates/`` if present."""
    candidate = project_root / "assets" / "templates" / f"{style_preset}.yaml"
    if candidate.is_file():
        data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    if style_preset == "briefing_16x9":
        return {"canvas": {"width": 1920, "height": 1080, "fps": 30}}
    return {"canvas": {"width": 1080, "height": 1920, "fps": 30}}


def ensure_brand_frame(
    project_root: Path,
    style_preset: StylePreset,
    theme: ResolvedTheme,
) -> Path:
    """Return path to reusable broadcast frame PNG, creating it if missing."""
    frames_dir = project_root / "assets" / "brand" / "frames"
    if style_preset == "briefing_16x9":
        frame_path = frames_dir / "frame_news_16x9.png"
        if not frame_path.is_file():
            render_news_frame_16x9(theme, frame_path)
        return frame_path
    frame_path = frames_dir / "frame_news_9x16.png"
    if not frame_path.is_file():
        render_news_frame_9x16(theme, frame_path)
    return frame_path


def ensure_logo_badge(project_root: Path, theme: ResolvedTheme) -> Path:
    """Return path to reusable channel logo badge PNG, creating it if missing."""
    logo_path = project_root / "assets" / "brand" / "logo_badge.png"
    if not logo_path.is_file():
        render_logo_badge(theme, logo_path)
    return logo_path


def _resolve_active_theme(cfg: AppConfig) -> ResolvedTheme:
    """Resolve the active NAFO theme from ``AppConfig``."""
    if cfg.theme is not None:
        return resolve_theme(
            cfg.theme,
            theme_name=cfg.channel.channel.theme,
            project_root=cfg.project_root,
        )
    theme_path = cfg.project_root / "config" / "theme.yaml"
    from src.theme import load_theme_config

    return resolve_theme(
        load_theme_config(theme_path),
        theme_name=cfg.channel.channel.theme,
        project_root=cfg.project_root,
    )


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 4,
) -> list[str]:
    """Word-wrap text to fit within ``max_width`` pixels, clamping to ``max_lines``."""
    words = " ".join(text.split()).split(" ")
    if not words or words == [""]:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
    elif current and len(lines) == max_lines:
        # Ellipsize the final line in place so cards never overflow vertically.
        last = lines[-1]
        while last and draw.textlength(f"{last}...", font=font) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = f"{last}..." if last else "..."
    return lines


def _draw_grid_backdrop(
    width: int,
    height: int,
    bg_rgba: tuple[int, int, int, int],
    grid_rgba: tuple[int, int, int, int],
    glow_rgba: tuple[int, int, int, int],
) -> Image.Image:
    """Create a sleek dark broadcast studio backdrop with soft radial glow."""
    del grid_rgba  # Kept in signature for compatibility; no check/grid lines.
    canvas = Image.new("RGBA", (width, height), bg_rgba)
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    soft_alpha = min(55, max(18, glow_rgba[3] // 3))
    glow_draw.ellipse(
        [
            (int(width * 0.45), -int(height * 0.25)),
            (int(width * 1.15), int(height * 0.80)),
        ],
        fill=(glow_rgba[0], glow_rgba[1], glow_rgba[2], soft_alpha),
    )
    return Image.alpha_composite(canvas, glow_layer)


def _draw_brand_badge(
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    x: int,
    y: int,
    kicker: str,
    badge_h: int = 56,
    *,
    on_light: bool = False,
) -> None:
    """Draw flat ``NAFO ■`` wordmark + signal yellow square (no border/box)."""
    wordmark_size = max(32, int(badge_h))
    mark_font = theme.font("display", wordmark_size)
    text_tok = "text_on_light" if on_light else "text_primary"
    label = theme.brand.badge_text.strip().upper()
    draw.text(
        (x, y + wordmark_size // 2),
        label,
        font=mark_font,
        fill=theme.rgba(text_tok, 255),
        anchor="lm",
    )
    bbox = draw.textbbox(
        (x, y + wordmark_size // 2), label, font=mark_font, anchor="lm"
    )
    sq_size = max(12, wordmark_size // 2)
    sq_gap = max(8, wordmark_size // 4)
    sq_x = bbox[2] + sq_gap
    sq_y = y + (wordmark_size - sq_size) // 2
    draw.rectangle(
        [(sq_x, sq_y), (sq_x + sq_size, sq_y + sq_size)],
        fill=theme.rgba("accent_primary", 255),
    )
    if kicker.strip():
        kicker_font = theme.font("headline", max(18, int(wordmark_size * 0.38)))
        draw.text(
            (sq_x + sq_size + 24, y + wordmark_size // 2),
            kicker.strip().upper(),
            font=kicker_font,
            fill=theme.rgba(text_tok, 220),
            anchor="lm",
        )


def _draw_source_strip(
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    left_text: str,
    width: int,
    bottom_y: int,
    pad_x: int,
    *,
    right_text: str = "",
    is_portrait: bool = False,
) -> int:
    """Draw high-contrast white rectangular source bar with deep navy bold text."""
    font_size = 34 if is_portrait else 28
    pad_v = 28 if is_portrait else 18
    pad_h = 32 if is_portrait else 28
    strip_font = theme.font("headline", font_size)
    bbox = draw.textbbox((0, 0), "Ag", font=strip_font)
    strip_h = (bbox[3] - bbox[1]) + pad_v * 2
    top_y = bottom_y - strip_h
    draw.rectangle(
        [(pad_x, top_y), (width - pad_x, bottom_y)],
        fill=theme.rgba("highlight_bar", 255),
    )
    mid_y = top_y + strip_h // 2
    source_label = left_text.strip()
    if source_label:
        draw.text(
            (pad_x + pad_h, mid_y),
            source_label,
            font=strip_font,
            fill=theme.rgba("text_on_light", 255),
            anchor="lm",
        )
    if right_text.strip():
        draw.text(
            (width - pad_x - pad_h, mid_y),
            right_text.strip(),
            font=strip_font,
            fill=theme.rgba("text_on_light", 255),
            anchor="rm",
        )
    return top_y


def _safe_margins(is_portrait: bool) -> tuple[int, int, int]:
    """Return ``(pad_x, top_y, bottom_pad)`` clear of player & social UI bars."""
    if is_portrait:
        # Clear IG Reels / YT Shorts top bar (220px) and bottom UI/bar (440px).
        return 80, 220, 440
    # Clear YouTube 16:9 video progress bar & player controls (~136px).
    return 96, 64, 136


def _draw_highlight_strips(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    x: int,
    y: int,
    font: ImageFont.FreeTypeFont,
    bar_rgb: tuple[int, int, int],
    text_rgb: tuple[int, int, int],
    *,
    pad_x: int = 18,
    pad_y: int = 10,
    gap: int = 12,
    center_x: Optional[int] = None,
) -> int:
    """Draw tight per-line white highlight strips behind bold headline text."""
    cursor_y = y
    sample_box = draw.textbbox((0, 0), "Ag", font=font)
    line_h = max(24, (sample_box[3] - sample_box[1]) + pad_y * 2)
    for line in lines:
        text_w = int(draw.textlength(line, font=font))
        box_w = text_w + pad_x * 2
        left = (center_x - box_w // 2) if center_x is not None else x
        draw.rectangle(
            [(left, cursor_y), (left + box_w, cursor_y + line_h)],
            fill=(*bar_rgb, 255),
        )
        draw.text(
            (left + pad_x, cursor_y + line_h // 2),
            line,
            font=font,
            fill=(*text_rgb, 255),
            anchor="lm",
        )
        cursor_y += line_h + gap
    return cursor_y


def _split_timeline_parts(beat: ScriptBeat) -> Optional[tuple[str, str]]:
    """Detect ``A -> B``, ``A vs B``, or ``A | B`` payloads for split cards."""
    for text in (beat.stat_note or "", beat.on_screen_text or ""):
        cleaned = text.strip()
        if not cleaned:
            continue
        parts = _TIMELINE_SPLIT_RE.split(cleaned, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            return parts[0].strip(), parts[1].strip()
    return None


def _extract_key_points(beat: ScriptBeat) -> Optional[list[str]]:
    """Extract 3 concise points from ``stat_note`` or ``on_screen_text`` if present."""
    for raw in (beat.stat_note or "", beat.on_screen_text or ""):
        cleaned = raw.strip()
        if not cleaned:
            continue
        if "\n" in cleaned:
            items = [_BULLET_PREFIX_RE.sub("", p).strip() for p in cleaned.splitlines()]
        elif ";" in cleaned:
            items = [_BULLET_PREFIX_RE.sub("", p).strip() for p in cleaned.split(";")]
        else:
            continue
        items = [p for p in items if p]
        if len(items) == 3:
            return items
    return None


def render_key_points_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    points: list[str],
) -> Image.Image:
    """Render a clean 3-key-points summary card aligned with DESIGN_GUIDE.md."""
    is_portrait = height > width
    pad_x, top_y, bottom_pad = _safe_margins(is_portrait)
    badge_h = 64 if is_portrait else 48
    img = Image.new("RGBA", (width, height), theme.rgba("accent_secondary", 255))
    draw = ImageDraw.Draw(img)

    _draw_brand_badge(
        draw, theme, pad_x, top_y, beat.category or "3 KEY POINTS", badge_h=badge_h
    )
    bottom_y = height - bottom_pad
    strip_top = _draw_source_strip(
        draw,
        theme,
        beat.on_screen_source,
        width,
        bottom_y,
        pad_x,
        is_portrait=is_portrait,
    )

    header = (beat.chapter_title or "3 Key Points").strip()
    h_size = 76 if is_portrait else 58
    h_font = theme.font("display", h_size)
    hy = top_y + badge_h + (72 if is_portrait else 42)
    h_lines = _wrap_text(draw, header, h_font, width - pad_x * 2, max_lines=2)
    for line in h_lines:
        draw.text((pad_x, hy), line, font=h_font, fill=theme.rgba("text_primary", 255))
        hy += int(h_size * 1.04)

    avail_top = hy + (48 if is_portrait else 32)
    avail_bottom = strip_top - (40 if is_portrait else 28)
    row_gap = 28 if is_portrait else 20
    row_h = max(120, (avail_bottom - avail_top - row_gap * 2) // 3)
    num_font = theme.font("display", 84 if is_portrait else 64)
    pt_size = 48 if is_portrait else 38
    pt_font = theme.font("headline", pt_size)

    for idx, point in enumerate(points[:3]):
        ry = avail_top + idx * (row_h + row_gap)
        draw.rectangle(
            [(pad_x, ry), (width - pad_x, ry + row_h)],
            fill=theme.rgba("bg_dark", 255),
        )
        draw.text(
            (pad_x + 36, ry + row_h // 2),
            str(idx + 1),
            font=num_font,
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )
        text_x = pad_x + (120 if is_portrait else 104)
        p_lines = _wrap_text(
            draw, point, pt_font, (width - pad_x) - text_x - 36, max_lines=2
        )
        block_h = len(p_lines) * int(pt_size * 1.12)
        py = ry + (row_h - block_h) // 2
        for pline in p_lines:
            draw.text(
                (text_x, py), pline, font=pt_font, fill=theme.rgba("text_primary", 255)
            )
            py += int(pt_size * 1.12)

    return img


def render_timeline_split_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    parts: tuple[str, str],
) -> Image.Image:
    """Render a flat before-vs-after comparison card aligned with DESIGN_GUIDE.md."""
    is_portrait = height > width
    pad_x, top_y, bottom_pad = _safe_margins(is_portrait)
    badge_h = 64 if is_portrait else 48
    img = Image.new("RGBA", (width, height), theme.rgba("bg_chapter", 255))
    draw = ImageDraw.Draw(img)
    _draw_brand_badge(
        draw, theme, pad_x, top_y, beat.category or "BEFORE VS AFTER", badge_h=badge_h
    )
    bottom_y = height - bottom_pad
    strip_top = _draw_source_strip(
        draw,
        theme,
        beat.on_screen_source,
        width,
        bottom_y,
        pad_x,
        is_portrait=is_portrait,
    )

    header = (beat.chapter_title or beat.on_screen_text or "Before vs After").strip()
    h_size = 76 if is_portrait else 58
    h_font = theme.font("display", h_size)
    h_lines = _wrap_text(draw, header, h_font, width - pad_x * 2, max_lines=2)
    hy = top_y + badge_h + (64 if is_portrait else 40)
    for line in h_lines:
        draw.text((pad_x, hy), line, font=h_font, fill=theme.rgba("text_primary", 255))
        hy += int(h_size * 1.04)

    left_text, right_text = parts
    body_size = 52 if is_portrait else 44
    body_font = theme.font("headline", body_size)
    label_font = theme.font("display", 32 if is_portrait else 26)
    zone_top = hy + (48 if is_portrait else 36)
    zone_bottom = strip_top - (44 if is_portrait else 32)

    if is_portrait:
        gap = 36
        box_h = max(220, (zone_bottom - zone_top - gap) // 2)
        boxes = [
            (
                pad_x,
                zone_top,
                width - pad_x,
                zone_top + box_h,
                "BEFORE",
                left_text,
                "bg_dark",
                True,
            ),
            (
                pad_x,
                zone_top + box_h + gap,
                width - pad_x,
                zone_top + box_h * 2 + gap,
                "AFTER",
                right_text,
                "accent_secondary",
                False,
            ),
        ]
    else:
        gap = 48
        col_w = (width - pad_x * 2 - gap) // 2
        boxes = [
            (
                pad_x,
                zone_top,
                pad_x + col_w,
                zone_bottom,
                "BEFORE",
                left_text,
                "bg_dark",
                True,
            ),
            (
                pad_x + col_w + gap,
                zone_top,
                width - pad_x,
                zone_bottom,
                "AFTER",
                right_text,
                "accent_secondary",
                False,
            ),
        ]

    for x0, y0, x1, y1, tag, content, bg_tok, outlined in boxes:
        draw.rectangle(
            [(x0, y0), (x1, y1)],
            fill=theme.rgba(bg_tok, 255),
            outline=theme.rgba("text_primary", 90) if outlined else None,
            width=3 if outlined else 0,
        )
        draw.text(
            (x0 + 40, y0 + 36),
            tag,
            font=label_font,
            fill=theme.rgba("accent_primary", 255),
        )
        wrapped = _wrap_text(draw, content, body_font, (x1 - x0) - 80, max_lines=4)
        ty = y0 + (108 if is_portrait else 96)
        for line in wrapped:
            draw.text(
                (x0 + 40, ty),
                line,
                font=body_font,
                fill=theme.rgba("text_primary", 255),
            )
            ty += int(body_size * 1.12)

    return img


def _render_intro_welcome_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    project_root: Path,
) -> Image.Image:
    """Render a branded intro welcome screen featuring the channel logo."""
    is_portrait = height > width
    scale = theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    img = _draw_grid_backdrop(
        width,
        height,
        theme.rgba("bg_chapter", 255),
        theme.rgba("text_muted", 24),
        theme.rgba("bg_stat", 135),
    )

    logo_path = ensure_logo_badge(project_root, theme)
    with Image.open(logo_path) as raw_logo:
        logo_rgba = raw_logo.convert("RGBA")
        target_logo_w = 780 if is_portrait else 880
        ratio = target_logo_w / max(1, logo_rgba.width)
        target_logo_h = max(1, int(round(logo_rgba.height * ratio)))
        resized_logo = logo_rgba.resize(
            (target_logo_w, target_logo_h), Image.Resampling.LANCZOS
        )

    logo_x = (width - resized_logo.width) // 2
    logo_y = int(height * (0.28 if is_portrait else 0.22))
    img.alpha_composite(resized_logo, (logo_x, logo_y))

    draw = ImageDraw.Draw(img)
    bar_w = 240 if is_portrait else 300
    bar_y = logo_y + resized_logo.height + (52 if is_portrait else 44)
    draw.rectangle(
        [((width - bar_w) // 2, bar_y), ((width + bar_w) // 2, bar_y + 6)],
        fill=theme.rgba("accent_primary", 255),
    )

    welcome_title = (
        beat.chapter_title or f"WELCOME TO {theme.brand.badge_text}"
    ).strip()
    title_font = theme.font("display", scale.chapter_title + 8)
    lines = _wrap_text(
        draw, welcome_title.upper(), title_font, width - 160, max_lines=2
    )
    ty = bar_y + 44
    for line in lines:
        draw.text(
            (width // 2, ty),
            line,
            font=title_font,
            fill=theme.rgba("text_primary", 255),
            anchor="mt",
        )
        ty += int((scale.chapter_title + 8) * 1.18)

    sub = (beat.on_screen_text or "").strip()
    if sub and sub.lower() != welcome_title.lower():
        sub_font = theme.font("headline", scale.headline)
        sub_lines = _wrap_text(draw, sub, sub_font, width - 180, max_lines=2)
        sy = ty + 14
        for sline in sub_lines:
            draw.text(
                (width // 2, sy),
                sline,
                font=sub_font,
                fill=theme.rgba("accent_primary", 255),
                anchor="mt",
            )
            sy += int(scale.headline * 1.25)

    draw.text(
        (width // 2, height - 136),
        beat.on_screen_source,
        font=theme.font("mono", scale.source_tag),
        fill=theme.rgba("text_muted", 255),
        anchor="mm",
    )
    _draw_horizontal_gradient(
        img,
        (0, height - 14, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    return img


def _render_chapter_card(
    beat: ScriptBeat, theme: ResolvedTheme, width: int, height: int
) -> Image.Image:
    """Render full-bleed Cobalt opening/chapter frame per docs/DESIGN_GUIDE.md."""
    is_portrait = height > width
    pad_x, top_y, bottom_pad = _safe_margins(is_portrait)
    badge_h = 64 if is_portrait else 48
    img = Image.new("RGBA", (width, height), theme.rgba("accent_secondary", 255))
    draw = ImageDraw.Draw(img)

    _draw_brand_badge(draw, theme, pad_x, top_y, beat.category or "", badge_h=badge_h)
    strip_top = _draw_source_strip(
        draw,
        theme,
        beat.on_screen_source,
        width,
        height - bottom_pad,
        pad_x,
        is_portrait=is_portrait,
    )

    headline = (beat.chapter_title or beat.on_screen_text or beat.visual_query).strip()
    h_size = 116 if is_portrait else 88
    title_font = theme.font("display", h_size)
    lines = _wrap_text(draw, headline, title_font, width - pad_x * 2, max_lines=4)
    line_step = int(h_size * 1.04)

    sub_text = (beat.on_screen_text or "").strip()
    show_sub = bool(sub_text and sub_text.lower() != headline.lower())
    sub_size = 56 if is_portrait else 44
    sub_font = theme.font("headline", sub_size)
    sub_lines = (
        _wrap_text(draw, sub_text, sub_font, width - pad_x * 2, max_lines=2)
        if show_sub
        else []
    )
    total_h = len(lines) * line_step + (
        (32 + len(sub_lines) * int(sub_size * 1.08)) if sub_lines else 0
    )
    avail_top = top_y + badge_h + 40
    start_y = avail_top + max(0, (strip_top - avail_top - total_h) // 2)
    for line in lines:
        draw.text(
            (pad_x, start_y),
            line,
            font=title_font,
            fill=theme.rgba("text_primary", 255),
        )
        start_y += line_step

    if sub_lines:
        sy = start_y + 32
        for sline in sub_lines:
            draw.text(
                (pad_x, sy),
                sline,
                font=sub_font,
                fill=theme.rgba("accent_primary", 255),
            )
            sy += int(sub_size * 1.08)

    return img


def _fit_hero_stat_font(
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    text: str,
    max_width: int,
    start_size: int,
    min_size: int = 88,
) -> tuple[ImageFont.FreeTypeFont, int]:
    """Scale hero stat font down cleanly so numbers stay on a single punchy line."""
    size = start_size
    while size > min_size:
        font = theme.font("display", size)
        if draw.textlength(text, font=font) <= max_width:
            return font, size
        size -= 12
    return theme.font("display", min_size), min_size


def _render_maroon_stat_card(
    beat: ScriptBeat, theme: ResolvedTheme, width: int, height: int
) -> Image.Image:
    """Render full-bleed Deep Navy hero-number frame per docs/DESIGN_GUIDE.md."""
    is_portrait = height > width
    pad_x, top_y, bottom_pad = _safe_margins(is_portrait)
    badge_h = 64 if is_portrait else 48
    img = Image.new("RGBA", (width, height), theme.rgba("bg_stat", 255))
    draw = ImageDraw.Draw(img)

    _draw_brand_badge(draw, theme, pad_x, top_y, beat.category or "", badge_h=badge_h)
    strip_top = _draw_source_strip(
        draw,
        theme,
        beat.on_screen_source,
        width,
        height - bottom_pad,
        pad_x,
        is_portrait=is_portrait,
    )

    # Reserve bottom reading space only when the assembler will overlay english_text.
    has_eng = bool((beat.english_text or "").strip())
    eng_reserve = (340 if is_portrait else 220) if has_eng else 0
    content_bottom = strip_top - eng_reserve

    raw_stat = (beat.stat_value or beat.on_screen_text or "KEY FACT").strip()
    stat_val = (
        format_stat_value_with_context(raw_stat, beat.stat_label)
        if beat.stat_value
        else raw_stat
    )
    max_w = width - pad_x * 2
    max_val_size = (
        (200 if is_portrait else 148) if has_eng else (340 if is_portrait else 220)
    )
    val_font, val_size = _fit_hero_stat_font(draw, theme, stat_val, max_w, max_val_size)
    val_lines = _wrap_text(draw, stat_val, val_font, max_w, max_lines=2)

    label_text = (beat.stat_label or beat.on_screen_text or "").strip()
    lbl_size = (58 if is_portrait else 46) if has_eng else (84 if is_portrait else 64)
    lbl_font = theme.font("display", lbl_size)
    lbl_lines = (
        _wrap_text(draw, label_text, lbl_font, max_w, max_lines=2)
        if (label_text and label_text.lower() != stat_val.lower())
        else []
    )
    note = (beat.stat_note or "").strip()
    note_size = (34 if is_portrait else 28) if has_eng else (44 if is_portrait else 36)
    note_font = theme.font("body", note_size)
    note_lines = _wrap_text(draw, note, note_font, max_w, max_lines=2) if note else []

    gap_lbl = 20 if has_eng else 28
    gap_note = 22 if has_eng else 36
    total_h = (
        len(val_lines) * int(val_size * 1.04)
        + ((gap_lbl + len(lbl_lines) * int(lbl_size * 1.04)) if lbl_lines else 0)
        + ((gap_note + len(note_lines) * int(note_size * 1.18)) if note_lines else 0)
    )
    avail_top = top_y + badge_h + (28 if has_eng else 40)
    vy = avail_top + max(0, (content_bottom - avail_top - total_h) // 2)
    for vline in val_lines:
        draw.text(
            (pad_x, vy),
            vline,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
        )
        vy += int(val_size * 1.04)

    if lbl_lines:
        vy += gap_lbl
        for lline in lbl_lines:
            draw.text(
                (pad_x, vy),
                lline,
                font=lbl_font,
                fill=theme.rgba("text_primary", 255),
            )
            vy += int(lbl_size * 1.04)

    if note_lines:
        vy += gap_note
        for nline in note_lines:
            draw.text(
                (pad_x, vy),
                nline,
                font=note_font,
                fill=theme.rgba("text_primary", 230),
            )
            vy += int(note_size * 1.18)

    return img


def _render_headline_or_quote_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    *,
    is_quote: bool,
) -> Image.Image:
    """Render full-bleed headline (Cobalt) or quote (Navy) frame."""
    is_portrait = height > width
    pad_x, top_y, bottom_pad = _safe_margins(is_portrait)
    badge_h = 64 if is_portrait else 48
    # Use deep broadcast navy (bg_stat) instead of loud flat bright-blue fallback.
    img = Image.new("RGBA", (width, height), theme.rgba("bg_stat", 255))
    draw = ImageDraw.Draw(img)

    _draw_brand_badge(
        draw,
        theme,
        pad_x,
        top_y,
        beat.category or ("QUOTE" if is_quote else ""),
        badge_h=badge_h,
    )
    strip_top = _draw_source_strip(
        draw,
        theme,
        beat.on_screen_source,
        width,
        height - bottom_pad,
        pad_x,
        is_portrait=is_portrait,
    )

    # Shrink headline/quote sizes when english_text shares the lower safe area.
    has_eng = bool((beat.english_text or "").strip())
    eng_reserve = (340 if is_portrait else 220) if has_eng else 0
    content_bottom = strip_top - eng_reserve

    main_text = (beat.on_screen_text or beat.chapter_title or beat.visual_query).strip()
    max_w = width - pad_x * 2
    avail_top = top_y + badge_h + (32 if has_eng else 48)
    if is_quote:
        q_size = (48 if is_portrait else 42) if has_eng else (64 if is_portrait else 52)
        q_font = theme.font("emphasis_italic", q_size)
        q_lines = _wrap_text(draw, main_text, q_font, max_w, max_lines=5)
        total_h = 92 + len(q_lines) * int(q_size * 1.16)
        qy = avail_top + max(0, (content_bottom - avail_top - total_h) // 2)
        draw.text(
            (pad_x, qy - 24),
            "“",
            font=theme.font("display", 110 if has_eng else 140),
            fill=theme.rgba("accent_primary", 255),
        )
        qy += 78 if has_eng else 96
        for qline in q_lines:
            draw.text(
                (pad_x, qy), qline, font=q_font, fill=theme.rgba("text_primary", 255)
            )
            qy += int(q_size * 1.16)
    else:
        hl_size = (
            (72 if is_portrait else 58) if has_eng else (104 if is_portrait else 80)
        )
        hl_font = theme.font("display", hl_size)
        hl_lines = _wrap_text(draw, main_text, hl_font, max_w, max_lines=4)
        sub_text = (beat.stat_note or "").strip()
        show_sub = bool(sub_text and sub_text.lower() != main_text.lower())
        sub_size = (
            (36 if is_portrait else 30) if has_eng else (48 if is_portrait else 40)
        )
        sub_font = theme.font("headline", sub_size)
        sub_lines = (
            _wrap_text(draw, sub_text, sub_font, max_w, max_lines=2) if show_sub else []
        )
        total_h = len(hl_lines) * int(hl_size * 1.04) + (
            (28 + len(sub_lines) * int(sub_size * 1.08)) if sub_lines else 0
        )
        hy = avail_top + max(0, (content_bottom - avail_top - total_h) // 2)
        for hline in hl_lines:
            draw.text(
                (pad_x, hy), hline, font=hl_font, fill=theme.rgba("text_primary", 255)
            )
            hy += int(hl_size * 1.04)
        if sub_lines:
            sy = hy + 32
            for sline in sub_lines:
                draw.text(
                    (pad_x, sy),
                    sline,
                    font=sub_font,
                    fill=theme.rgba("accent_primary", 255),
                )
                sy += int(sub_size * 1.08)

    return img


def render_beat_card(
    beat: ScriptBeat,
    style_preset: StylePreset,
    output_path: Path,
    cfg: AppConfig,
    *,
    theme: Optional[ResolvedTheme] = None,
) -> tuple[int, int]:
    """Render a branded Pillow PNG card for any non-photo or fallback beat."""
    active_theme = theme or _resolve_active_theme(cfg)
    template = load_template_spec(cfg.project_root, style_preset)
    canvas_spec = template.get("canvas") or {}
    if style_preset == "briefing_16x9":
        width = int(canvas_spec.get("width", cfg.channel.video.long_form_width))
        height = int(canvas_spec.get("height", cfg.channel.video.long_form_height))
    else:
        width = cfg.channel.video.width
        height = cfg.channel.video.height

    ensure_brand_frame(cfg.project_root, style_preset, active_theme)

    # Dispatch specialized layouts (3 points / before-vs-after) before generic cards.
    split_parts = _split_timeline_parts(beat)
    key_points = _extract_key_points(beat)
    if key_points and beat.visual_type in {"stat_card", "headline_card"}:
        img = render_key_points_card(beat, active_theme, width, height, key_points)
    elif split_parts and beat.visual_type in {
        "stat_card",
        "quote_card",
        "headline_card",
    }:
        img = render_timeline_split_card(beat, active_theme, width, height, split_parts)
    elif beat.visual_type == "chapter_card" and beat.section in {"intro", "outro"}:
        img = _render_intro_welcome_card(
            beat, active_theme, width, height, cfg.project_root
        )
    elif beat.visual_type == "chapter_card":
        img = _render_chapter_card(beat, active_theme, width, height)
    elif beat.visual_type == "stat_card" and re.search(r"\d", beat.stat_value or ""):
        # Require at least one digit so non-numeric stat cards fall back cleanly.
        img = _render_maroon_stat_card(beat, active_theme, width, height)
    elif beat.visual_type == "quote_card":
        img = _render_headline_or_quote_card(
            beat, active_theme, width, height, is_quote=True
        )
    else:
        img = _render_headline_or_quote_card(
            beat, active_theme, width, height, is_quote=False
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(output_path, format="PNG")
    return width, height
