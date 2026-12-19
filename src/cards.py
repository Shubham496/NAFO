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
    best_contrast_text,
    hex_to_rgb,
    render_logo_badge,
    render_news_frame_16x9,
    render_news_frame_9x16,
    resolve_theme,
)

_TIMELINE_SPLIT_RE = re.compile(r"\s*(?:->|→|\bvs\.?\b|\|)\s*", re.IGNORECASE)
_BARE_NUMBER_RE = re.compile(r"^[\d,]+(?:\.\d+)?$")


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
    first = words[0].lower()
    if first == "age":
        return f"AGE {val}"
    if first not in {"total", "number", "count", "share", "value", "figure"}:
        return f"{val} {words[0].upper()}"
    return val


def load_template_spec(
    project_root: Path, style_preset: StylePreset
) -> dict[str, Any]:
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
    badge_h: int = 50,
) -> None:
    """Draw compact ``[NAFO]`` badge paired with an uppercase category kicker."""
    badge_w = 136
    draw.rectangle(
        [(x, y), (x + badge_w, y + badge_h)],
        fill=theme.rgba("badge_bg", 255),
        outline=theme.rgba("badge_border", 255),
        width=3,
    )
    draw.text(
        (x + badge_w // 2, y + badge_h // 2),
        theme.brand.badge_text,
        font=theme.font("display", max(22, int(badge_h * 0.58))),
        fill=theme.rgba("accent_primary", 255),
        anchor="mm",
    )
    if kicker.strip():
        kicker_font = theme.font("mono", max(18, int(badge_h * 0.42)))
        draw.text(
            (x + badge_w + 22, y + badge_h // 2),
            kicker.strip().upper(),
            font=kicker_font,
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )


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


def render_timeline_split_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    parts: tuple[str, str],
) -> Image.Image:
    """Render a 2-column timeline / before-vs-after split comparison card."""
    is_portrait = height > width
    scale = (
        theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    )
    img = _draw_grid_backdrop(
        width,
        height,
        theme.rgba("bg_chapter", 255),
        theme.rgba("text_muted", 24),
        theme.rgba("bg_stat", 115),
    )
    draw = ImageDraw.Draw(img)
    pad = 72 if is_portrait else 110
    _draw_brand_badge(
        draw, theme, pad, 64, beat.category or "TIMELINE & COMPARISON"
    )

    header = (beat.chapter_title or beat.on_screen_text or "Key Comparison").strip()
    h_font = theme.font("headline", scale.chapter_title)
    h_lines = _wrap_text(draw, header, h_font, width - pad * 2, max_lines=2)
    hy = 156
    for line in h_lines:
        draw.text((pad, hy), line, font=h_font, fill=theme.rgba("text_primary", 255))
        hy += int(scale.chapter_title * 1.18)

    left_text, right_text = parts
    body_font = theme.font("body", scale.headline)
    label_font = theme.font("mono", scale.source_tag + 4)

    if is_portrait:
        zone_top = hy + 36
        box_h = 340
        boxes = [
            (
                pad,
                zone_top,
                width - pad,
                zone_top + box_h,
                "BEFORE / BASELINE",
                left_text,
                "bg_dark",
            ),
            (
                pad,
                zone_top + box_h + 44,
                width - pad,
                zone_top + box_h * 2 + 44,
                "NOW / IMPACT",
                right_text,
                "bg_stat",
            ),
        ]
    else:
        zone_top = hy + 48
        box_h = 430
        col_gap = 64
        col_w = (width - pad * 2 - col_gap) // 2
        boxes = [
            (
                pad,
                zone_top,
                pad + col_w,
                zone_top + box_h,
                "STAGE 1 / BEFORE",
                left_text,
                "bg_dark",
            ),
            (
                pad + col_w + col_gap,
                zone_top,
                width - pad,
                zone_top + box_h,
                "STAGE 2 / IMPACT",
                right_text,
                "bg_stat",
            ),
        ]

    for x0, y0, x1, y1, tag, content, bg_tok in boxes:
        draw.rectangle(
            [(x0, y0), (x1, y1)],
            fill=theme.rgba(bg_tok, 245),
            outline=theme.rgba("accent_primary", 230),
            width=3,
        )
        draw.text(
            (x0 + 36, y0 + 34),
            tag,
            font=label_font,
            fill=theme.rgba("accent_primary", 255),
        )
        wrapped = _wrap_text(draw, content, body_font, (x1 - x0) - 72, max_lines=4)
        ty = y0 + 96
        for line in wrapped:
            draw.text(
                (x0 + 36, ty),
                line,
                font=body_font,
                fill=theme.rgba("text_primary", 255),
            )
            ty += int(scale.headline * 1.25)

    draw.text(
        (pad, height - 76),
        beat.on_screen_source,
        font=theme.font("mono", scale.source_tag),
        fill=theme.rgba("text_muted", 255),
    )
    _draw_horizontal_gradient(
        img,
        (0, height - 14, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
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
    scale = (
        theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    )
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
        (width // 2, height - 74),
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
    is_portrait = height > width
    scale = (
        theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    )
    img = _draw_grid_backdrop(
        width,
        height,
        theme.rgba("bg_chapter", 255),
        theme.rgba("text_muted", 24),
        theme.rgba("bg_stat", 125),
    )
    draw = ImageDraw.Draw(img)
    pad = 72 if is_portrait else 120

    _draw_brand_badge(
        draw, theme, pad, 72, beat.category or theme.brand.tagline
    )
    draw.rectangle(
        [(pad, 152), (pad + 180, 158)],
        fill=theme.rgba("accent_primary", 255),
    )

    headline = (beat.chapter_title or beat.on_screen_text or beat.visual_query).strip()
    title_font = theme.font("display", scale.chapter_title + 12)
    lines = _wrap_text(draw, headline.upper(), title_font, width - pad * 2, max_lines=4)
    line_step = int((scale.chapter_title + 12) * 1.18)
    start_y = (height // 2) - (len(lines) * line_step) // 2 - 40
    for line in lines:
        draw.text(
            (pad, start_y),
            line,
            font=title_font,
            fill=theme.rgba("text_primary", 255),
        )
        start_y += line_step

    if beat.on_screen_text and beat.on_screen_text.strip().lower() != headline.lower():
        sub_font = theme.font("emphasis_italic", scale.headline)
        sub_lines = _wrap_text(
            draw, beat.on_screen_text.strip(), sub_font, width - pad * 2, max_lines=2
        )
        sy = start_y + 18
        for sline in sub_lines:
            draw.text(
                (pad, sy),
                sline,
                font=sub_font,
                fill=theme.rgba("accent_primary", 255),
            )
            sy += int(scale.headline * 1.25)

    draw.text(
        (pad, height - 80),
        beat.on_screen_source,
        font=theme.font("mono", scale.source_tag),
        fill=theme.rgba("text_muted", 255),
    )
    _draw_horizontal_gradient(
        img,
        (0, height - 14, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    return img


def _render_maroon_stat_card(
    beat: ScriptBeat, theme: ResolvedTheme, width: int, height: int
) -> Image.Image:
    is_portrait = height > width
    scale = (
        theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    )
    img = Image.new("RGBA", (width, height), theme.rgba("bg_stat", 255))
    draw = ImageDraw.Draw(img)

    pad = 64 if is_portrait else 110
    card_bottom = 1200 if is_portrait else height - 96
    draw.rectangle(
        [(pad, 64), (width - pad, card_bottom)],
        fill=theme.rgba("bg_stat", 255),
        outline=theme.rgba("accent_primary", 255),
        width=4,
    )
    _draw_brand_badge(
        draw, theme, pad + 36, 100, beat.category or "KEY FACT & STATISTIC"
    )

    raw_stat = (beat.stat_value or beat.on_screen_text or "KEY FACT").strip()
    stat_val = (
        format_stat_value_with_context(raw_stat, beat.stat_label)
        if beat.stat_value
        else raw_stat
    )
    val_font = theme.font("display", scale.stat_value)
    val_lines = _wrap_text(
        draw, stat_val, val_font, (width - pad * 2) - 80, max_lines=2
    )
    vy = 250 if is_portrait else 270
    for vline in val_lines:
        draw.text(
            (width // 2, vy),
            vline,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
            anchor="mt",
        )
        vy += int(scale.stat_value * 1.15)

    label_text = (beat.stat_label or beat.on_screen_text or "").strip()
    if label_text and label_text.lower() != stat_val.lower():
        lbl_font = theme.font("headline", scale.stat_label)
        lbl_lines = _wrap_text(
            draw, label_text, lbl_font, (width - pad * 2) - 96, max_lines=3
        )
        vy += 24
        for lline in lbl_lines:
            draw.text(
                (width // 2, vy),
                lline,
                font=lbl_font,
                fill=theme.rgba("text_primary", 255),
                anchor="mt",
            )
            vy += int(scale.stat_label * 1.25)

    note = (beat.stat_note or "").strip()
    if note:
        note_font = theme.font("emphasis_italic", scale.caption)
        n_lines = _wrap_text(
            draw, note, note_font, (width - pad * 2) - 96, max_lines=2
        )
        vy += 20
        for nline in n_lines:
            draw.text(
                (width // 2, vy),
                nline,
                font=note_font,
                fill=theme.rgba("text_muted", 255),
                anchor="mt",
            )
            vy += int(scale.caption * 1.25)

    draw.text(
        (width // 2, card_bottom - 52),
        beat.on_screen_source.upper(),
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


def _render_headline_or_quote_card(
    beat: ScriptBeat,
    theme: ResolvedTheme,
    width: int,
    height: int,
    *,
    is_quote: bool,
) -> Image.Image:
    is_portrait = height > width
    scale = (
        theme.typography.scale_9x16 if is_portrait else theme.typography.scale_16x9
    )
    bg_tok = "bg_stat" if is_quote else "bg_dark"
    img = _draw_grid_backdrop(
        width,
        height,
        theme.rgba(bg_tok, 255),
        theme.rgba("text_muted", 20),
        theme.rgba("accent_primary", 35),
    )
    draw = ImageDraw.Draw(img)
    pad = 64 if is_portrait else 110

    _draw_brand_badge(
        draw,
        theme,
        pad,
        72,
        beat.category or ("VERIFIED QUOTE" if is_quote else "HEADLINE BRIEF"),
    )

    main_text = (beat.on_screen_text or beat.chapter_title or beat.visual_query).strip()
    if is_quote:
        draw.text(
            (pad, 200),
            "“",
            font=theme.font("display", 140),
            fill=theme.rgba("accent_primary", 255),
        )
        q_font = theme.font("emphasis_italic", scale.headline + 8)
        q_lines = _wrap_text(draw, main_text, q_font, width - pad * 2, max_lines=5)
        qy = 330 if is_portrait else 310
        for qline in q_lines:
            draw.text(
                (pad, qy),
                qline,
                font=q_font,
                fill=theme.rgba("text_primary", 255),
            )
            qy += int((scale.headline + 8) * 1.28)
    else:
        hl_font = theme.font("headline", scale.headline + 6)
        hl_lines = _wrap_text(
            draw,
            main_text.upper(),
            hl_font,
            width - pad * 2 - 40,
            max_lines=4,
        )
        bar_rgb = theme.rgb("highlight_bar")
        fg_hex = best_contrast_text(
            theme.palette.highlight_bar,
            theme.palette.text_primary,
            theme.palette.text_on_light,
        )
        fg_rgb = hex_to_rgb(fg_hex)
        start_y = 320 if not is_portrait else 380
        next_y = _draw_highlight_strips(
            draw, hl_lines, pad, start_y, hl_font, bar_rgb, fg_rgb
        )
        if beat.chapter_title and beat.chapter_title.lower() != main_text.lower():
            draw.text(
                (pad, next_y + 20),
                beat.chapter_title.strip(),
                font=theme.font("body", scale.caption),
                fill=theme.rgba("text_muted", 255),
            )

    draw.text(
        (pad, height - 76),
        beat.on_screen_source,
        font=theme.font("mono", scale.source_tag),
        fill=theme.rgba("text_muted", 255),
    )
    _draw_horizontal_gradient(
        img,
        (0, height - 14, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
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

    split_parts = _split_timeline_parts(beat)
    if split_parts and beat.visual_type in {"stat_card", "quote_card", "headline_card"}:
        img = render_timeline_split_card(beat, active_theme, width, height, split_parts)
    elif beat.visual_type == "chapter_card" and beat.section in {"intro", "outro"}:
        img = _render_intro_welcome_card(
            beat, active_theme, width, height, cfg.project_root
        )
    elif beat.visual_type == "chapter_card":
        img = _render_chapter_card(beat, active_theme, width, height)
    elif beat.visual_type == "stat_card":
        img = _render_maroon_stat_card(beat, active_theme, width, height)
    elif beat.visual_type == "quote_card":
        img = _render_headline_or_quote_card(
            beat, active_theme, width, height, is_quote=True
        )
    else:
        img = _render_headline_or_quote_card(
            beat, active_theme, width, height, is_quote=False
        )

    # Composite reusable frame overlay on 9:16 cards for consistent lower-third.
    if style_preset == "mews_9x16" and beat.visual_type in {
        "headline_card",
        "stat_card",
    }:
        frame_path = ensure_brand_frame(cfg.project_root, style_preset, active_theme)
        with Image.open(frame_path) as frame_img:
            frame_rgba = frame_img.convert("RGBA").resize(
                (width, height), Image.Resampling.LANCZOS
            )
            if beat.visual_type == "stat_card":
                # Keep maroon card clean above y=1240; apply lower-third zone only.
                lower_crop = frame_rgba.crop((0, 1240, width, height))
                img.paste(lower_crop, (0, 1240), lower_crop)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(output_path, format="PNG")
    return width, height
