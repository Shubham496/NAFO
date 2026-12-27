"""Pillow RGBA overlay renderers for lower-thirds, split panels & English strips."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from src.assembler.captions import _WHITESPACE_RE
from src.cards import (
    _draw_brand_badge,
    _draw_highlight_strips,
    _wrap_text,
    format_stat_value_with_context,
)
from src.schemas import ScriptBeat, StylePreset
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)


def _draw_english_caption_strip(
    draw: ImageDraw.ImageDraw,
    text: str,
    theme: ResolvedTheme,
    *,
    x_left: int,
    x_right: int,
    y_top: int,
    y_bottom: int,
    font_size: int,
    step_idx: int = 0,
    step_total: int = 1,
    bg_alpha: int = 232,
) -> None:
    """Draw a high-contrast one-line English reading box with yellow accent bar."""
    cleaned = _WHITESPACE_RE.sub(" ", text or "").strip()
    if not cleaned:
        return
    box_w = max(120, x_right - x_left)
    pad_x = max(18, int(round(box_w * 0.028)))
    pad_y = max(14, int(round((y_bottom - y_top) * 0.12)))
    accent_w = 7
    inner_x = x_left + accent_w + pad_x
    max_text_w = max(80, x_right - inner_x - pad_x)

    f_size = font_size
    font = theme.font("body", f_size)
    max_lines = 5
    box_inner_h = max(60, (y_bottom - y_top) - pad_y * 2)
    lines = _wrap_text(draw, cleaned, font, max_text_w, max_lines=max_lines)
    line_h = int(f_size * 1.24)
    while (len(lines) * line_h > box_inner_h or len(lines) > 4) and f_size > 26:
        f_size -= 2
        font = theme.font("body", f_size)
        line_h = int(f_size * 1.24)
        lines = _wrap_text(draw, cleaned, font, max_text_w, max_lines=max_lines)

    dot_h = 18 if step_total > 1 else 0
    text_h = len(lines) * line_h
    needed_h = text_h + pad_y * 2 + (14 + dot_h if dot_h else 0)
    actual_h = min(max(76, needed_h), max(76, y_bottom - y_top))
    box_top = y_top + max(0, (y_bottom - y_top - actual_h) // 2)
    box_bottom = box_top + actual_h

    draw.rectangle(
        [(x_left, box_top), (x_right, box_bottom)],
        fill=theme.rgba("bg_stat", bg_alpha),
        outline=theme.rgba("accent_secondary", 160),
        width=2,
    )
    draw.rectangle(
        [(x_left, box_top), (x_left + accent_w, box_bottom)],
        fill=theme.rgba("accent_primary", 255),
    )

    ty = box_top + pad_y
    for line in lines:
        draw.text(
            (inner_x, ty),
            line,
            font=font,
            fill=theme.rgba("text_primary", 255),
        )
        ty += line_h

    if step_total > 1:
        dot_r = 6
        dot_gap = 20
        dot_y = box_bottom - pad_y - dot_r + 2
        dot_x = inner_x + dot_r
        for d_i in range(step_total):
            fill = (
                theme.rgba("accent_primary", 255)
                if d_i == step_idx
                else theme.rgba("text_primary", 90)
            )
            draw.ellipse(
                [(dot_x - dot_r, dot_y - dot_r), (dot_x + dot_r, dot_y + dot_r)],
                fill=fill,
            )
            dot_x += dot_gap


def _render_card_english_overlay(
    text: str,
    style_preset: StylePreset,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    step_idx: int = 0,
    step_total: int = 1,
) -> Path:
    """Render transparent RGBA English-line strip above the source bar on full cards."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    is_portrait = height > width
    if is_portrait or style_preset == "mews_9x16":
        sx = width / 1080.0
        sy = height / 1920.0
        _draw_english_caption_strip(
            draw,
            text,
            theme,
            x_left=int(round(80 * sx)),
            x_right=width - int(round(80 * sx)),
            y_top=int(round(1070 * sy)),
            y_bottom=int(round(1360 * sy)),
            font_size=max(28, int(round(44 * sy))),
            step_idx=step_idx,
            step_total=step_total,
            bg_alpha=245,
        )
    else:
        sx = width / 1920.0
        sy = height / 1080.0
        _draw_english_caption_strip(
            draw,
            text,
            theme,
            x_left=int(round(80 * sx)),
            x_right=width - int(round(80 * sx)),
            y_top=int(round(636 * sy)),
            y_bottom=int(round(846 * sy)),
            font_size=max(28, int(round(44 * sy))),
            step_idx=step_idx,
            step_total=step_total,
            bg_alpha=245,
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_lower_third_overlay(
    beat: ScriptBeat,
    style_preset: StylePreset,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    english_line: Optional[str] = None,
    step_idx: int = 0,
    step_total: int = 1,
    visual_zone_h: int = 920,
) -> Path:
    """Render transparent RGBA lower-third PNG for ``stock_photo`` beats."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if style_preset == "mews_9x16":
        scale = theme.typography.scale_9x16
        # Leave bottom 440px solid navy with no text so YT Shorts / IG Reels
        # channel name, caption, and video bar never cover any copy.
        panel_top = max(600, min(visual_zone_h, 1080))
        draw.rectangle(
            [(0, panel_top), (width, 1906)], fill=theme.rgba("bg_lower_third", 255)
        )
        draw.rectangle(
            [(0, panel_top), (width, panel_top + 4)],
            fill=theme.rgba("accent_primary", 255),
        )
        _draw_horizontal_gradient(
            img,
            (0, 1906, width, height),
            theme.rgb("gradient_start"),
            theme.rgb("gradient_mid"),
            theme.rgb("gradient_end"),
        )
        draw.rectangle(
            [(56, panel_top + 28), (196, panel_top + 80)],
            fill=theme.rgba("badge_bg", 255),
            outline=theme.rgba("badge_border", 255),
            width=3,
        )
        draw.text(
            (126, panel_top + 54),
            theme.brand.badge_text,
            font=theme.font("display", 30),
            fill=theme.rgba("accent_primary", 255),
            anchor="mm",
        )
        draw.text(
            (218, panel_top + 54),
            (beat.category or theme.brand.tagline).upper(),
            font=theme.font("mono", 22),
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )
        headline = (beat.on_screen_text or beat.chapter_title or "").strip().upper()
        hl_size = 44 if english_line else scale.headline
        hl_font = theme.font("headline", hl_size)
        lines = _wrap_text(
            draw, headline, hl_font, width - 140, max_lines=2 if english_line else 3
        )
        bar_rgb = theme.rgb("highlight_bar")
        fg_rgb = hex_to_rgb(
            best_contrast_text(
                theme.palette.highlight_bar,
                theme.palette.text_primary,
                theme.palette.text_on_light,
            )
        )
        cy = panel_top + (102 if english_line else 114)
        strip_h = 56 if english_line else 72
        strip_step = 64 if english_line else 84
        for line in lines:
            lw = int(draw.textlength(line, font=hl_font)) + 28
            draw.rectangle([(56, cy), (56 + lw, cy + strip_h)], fill=(*bar_rgb, 255))
            draw.text(
                (70, cy + strip_h // 2),
                line,
                font=hl_font,
                fill=(*fg_rgb, 255),
                anchor="lm",
            )
            cy += strip_step
        if english_line:
            _draw_english_caption_strip(
                draw,
                english_line,
                theme,
                x_left=56,
                x_right=width - 56,
                y_top=max(cy + 16, panel_top + 240),
                y_bottom=1416,
                font_size=40,
                step_idx=step_idx,
                step_total=step_total,
                bg_alpha=245,
            )
        draw.text(
            (56, 1442),
            beat.on_screen_source.upper(),
            font=theme.font("mono", scale.source_tag),
            fill=theme.rgba("text_muted", 255),
        )
    else:
        scale = theme.typography.scale_16x9
        # Lift 16:9 lower-third text above YouTube's bottom player bar (~130px).
        draw.rectangle([(0, 796), (width, 1068)], fill=theme.palette.lower_third_rgba)
        draw.rectangle([(0, 796), (width, 800)], fill=theme.rgba("accent_primary", 240))
        _draw_horizontal_gradient(
            img,
            (0, 1068, width, height),
            theme.rgb("gradient_start"),
            theme.rgb("gradient_mid"),
            theme.rgb("gradient_end"),
        )
        draw.rectangle(
            [(64, 818), (204, 868)],
            fill=theme.rgba("badge_bg", 255),
            outline=theme.rgba("badge_border", 255),
            width=3,
        )
        draw.text(
            (134, 843),
            theme.brand.badge_text,
            font=theme.font("display", 30),
            fill=theme.rgba("accent_primary", 255),
            anchor="mm",
        )
        if beat.category and beat.chapter_title:
            kicker = f"{beat.category.upper()} · {beat.chapter_title.upper()}"
        else:
            raw_kicker = beat.category or beat.chapter_title or "VERIFIED BRIEFING"
            kicker = raw_kicker.upper()
        draw.text(
            (226, 843),
            kicker,
            font=theme.font("mono", 22),
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )
        headline = (beat.on_screen_text or beat.chapter_title or "").strip()
        hl_font = theme.font("headline", scale.headline - 4)
        lines = _wrap_text(draw, headline, hl_font, width - 170, max_lines=1)
        if lines:
            bar_rgb = theme.rgb("highlight_bar")
            fg_rgb = hex_to_rgb(
                best_contrast_text(
                    theme.palette.highlight_bar,
                    theme.palette.text_primary,
                    theme.palette.text_on_light,
                )
            )
            box_w = int(draw.textlength(lines[0], font=hl_font)) + 34
            draw.rectangle([(64, 880), (64 + box_w, 950)], fill=(*bar_rgb, 255))
            draw.text(
                (81, 915),
                lines[0],
                font=hl_font,
                fill=(*fg_rgb, 255),
                anchor="lm",
            )
        draw.text(
            (width - 64, 843),
            beat.on_screen_source.upper(),
            font=theme.font("mono", scale.source_tag),
            fill=theme.rgba("text_muted", 255),
            anchor="rm",
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_split_left_overlay(
    beat: ScriptBeat,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    english_line: Optional[str] = None,
    step_idx: int = 0,
    step_total: int = 1,
) -> Path:
    """Render 16:9 50/50 split RGBA overlay: text on left half, transparent right."""
    sx = width / 1920.0
    sy = height / 1080.0
    half_w = width // 2
    bar_h = max(8, int(round(12 * sy)))
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    is_stat = beat.visual_type == "stat_card" or bool(beat.stat_value)
    bg_token = "bg_stat" if is_stat else "bg_dark"
    draw.rectangle([(0, 0), (half_w, height - bar_h)], fill=theme.rgba(bg_token, 255))
    div_w = max(2, int(round(4 * sx)))
    draw.rectangle(
        [(half_w - div_w, 0), (half_w, height - bar_h)],
        fill=theme.rgba("accent_primary", 255),
    )

    pad = max(36, int(round(72 * sx)))
    max_text_w = half_w - pad * 2 - 12
    badge_y = max(32, int(round(60 * sy)))
    badge_h = max(34, int(round(52 * sy)))
    _draw_brand_badge(
        draw,
        theme,
        pad,
        badge_y,
        (beat.category or "NEWS").upper(),
        badge_h=badge_h,
    )

    # High-contrast white source strip anchored above bottom accent bar.
    src_font_size = max(18, int(round(30 * sy)))
    src_font = theme.font("headline", src_font_size)
    src_pad_v = max(10, int(round(16 * sy)))
    src_pad_h = max(14, int(round(22 * sx)))
    src_box_h = (
        draw.textbbox((0, 0), "Ag", font=src_font)[3]
        - draw.textbbox((0, 0), "Ag", font=src_font)[1]
    ) + src_pad_v * 2
    # Keep source strip above YouTube's bottom player progress bar (~136px).
    src_bottom = height - bar_h - max(72, int(round(124 * sy)))
    src_top = src_bottom - src_box_h
    draw.rectangle(
        [(pad, src_top), (half_w - pad - div_w, src_bottom)],
        fill=theme.rgba("highlight_bar", 255),
    )
    draw.text(
        (pad + src_pad_h, src_top + src_box_h // 2),
        beat.on_screen_source.strip(),
        font=src_font,
        fill=theme.rgba("text_on_light", 255),
        anchor="lm",
    )

    avail_top = badge_y + badge_h + max(32, int(round(56 * sy)))
    avail_bottom = src_top - max(32, int(round(56 * sy)))
    avail_h = max(120, avail_bottom - avail_top)

    has_numeric_stat = bool(
        beat.stat_value and any(c.isdigit() for c in beat.stat_value)
    )
    if is_stat and has_numeric_stat and beat.stat_value:
        display_stat = format_stat_value_with_context(
            beat.stat_value, beat.stat_label
        ).upper()
        val_size = max(72, int(round(148 * sy)))
        val_font = theme.font("display", val_size)
        while (
            val_size > 56 and draw.textlength(display_stat, font=val_font) > max_text_w
        ):
            val_size -= 6
            val_font = theme.font("display", val_size)
        lbl_size = max(28, int(round(50 * sy)))
        lbl_font = theme.font("headline", lbl_size)
        lbl_lines = (
            _wrap_text(draw, beat.stat_label.strip(), lbl_font, max_text_w, max_lines=3)
            if beat.stat_label
            else []
        )
        note_text = (beat.stat_note or "").strip()
        note_size = max(22, int(round(34 * sy)))
        note_font = theme.font("body", note_size)
        note_lines = (
            _wrap_text(draw, note_text, note_font, max_text_w, max_lines=3)
            if note_text
            else []
        )
        block_h = (
            int(val_size * 1.12)
            + (len(lbl_lines) * int(lbl_size * 1.18) + 20 if lbl_lines else 0)
            + (len(note_lines) * int(note_size * 1.24) + 18 if note_lines else 0)
        )
        y_cursor = avail_top + max(0, (avail_h - block_h) // 2)
        draw.text(
            (pad, y_cursor),
            display_stat,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
        )
        y_cursor += int(val_size * 1.12) + (20 if lbl_lines else 0)
        for line in lbl_lines:
            draw.text(
                (pad, y_cursor),
                line,
                font=lbl_font,
                fill=theme.rgba("text_primary", 255),
            )
            y_cursor += int(lbl_size * 1.18)
        if note_lines:
            y_cursor += 18
            for line in note_lines:
                draw.text(
                    (pad, y_cursor),
                    line,
                    font=note_font,
                    fill=theme.rgba("text_muted", 255),
                )
                y_cursor += int(note_size * 1.24)
    else:
        hl_text = (beat.on_screen_text or beat.chapter_title or "").strip().upper()
        hl_size = max(28, int(round((42 if english_line else 58) * sy)))
        hl_font = theme.font("headline", hl_size)
        hl_lines = _wrap_text(
            draw, hl_text, hl_font, max_text_w - 28, max_lines=3 if english_line else 4
        )
        bar_rgb = theme.rgb("highlight_bar")
        fg_rgb = hex_to_rgb(
            best_contrast_text(
                theme.palette.highlight_bar,
                theme.palette.text_primary,
                theme.palette.text_on_light,
            )
        )
        hl_pad_y = max(6, int(round((9 if english_line else 12) * sy)))
        hl_gap = max(8, int(round((12 if english_line else 16) * sy)))
        sample_box = draw.textbbox((0, 0), "Ag", font=hl_font)
        hl_line_h = max(24, (sample_box[3] - sample_box[1]) + hl_pad_y * 2)
        hl_block_h = len(hl_lines) * (hl_line_h + hl_gap) - hl_gap if hl_lines else 0

        # Show one useful distinct fact from stat_note only (never repeat chapter).
        fact_text = "" if english_line else (beat.stat_note or "").strip()
        show_fact = bool(
            fact_text
            and fact_text.lower() != hl_text.lower()
            and fact_text.lower() != (beat.chapter_title or "").strip().lower()
        )
        fact_size = max(22, int(round(36 * sy)))
        fact_font = theme.font("body", fact_size)
        fact_lines = (
            _wrap_text(draw, fact_text, fact_font, max_text_w, max_lines=3)
            if show_fact
            else []
        )
        eng_reserve = max(210, int(round(340 * sy))) if english_line else 0
        fact_block_h = (
            (28 + len(fact_lines) * int(fact_size * 1.24)) if fact_lines else 0
        )
        y_cursor = avail_top + max(
            0, (avail_h - (hl_block_h + fact_block_h + eng_reserve)) // 2
        )
        y_cursor = _draw_highlight_strips(
            draw,
            hl_lines,
            pad,
            y_cursor,
            hl_font,
            bar_rgb,
            fg_rgb,
            pad_x=max(12, int(round(20 * sx))),
            pad_y=hl_pad_y,
            gap=hl_gap,
        )
        if english_line:
            eng_top = min(
                avail_bottom - eng_reserve + 10, y_cursor + max(28, int(round(42 * sy)))
            )
            _draw_english_caption_strip(
                draw,
                english_line,
                theme,
                x_left=pad,
                x_right=half_w - pad - div_w,
                y_top=eng_top,
                y_bottom=avail_bottom,
                font_size=max(24, int(round(38 * sy))),
                step_idx=step_idx,
                step_total=step_total,
                bg_alpha=245,
            )
        elif fact_lines:
            y_cursor += 16
            for line in fact_lines:
                draw.text(
                    (pad, y_cursor),
                    line,
                    font=fact_font,
                    fill=theme.rgba("text_primary", 235),
                )
                y_cursor += int(fact_size * 1.24)

    _draw_horizontal_gradient(
        img,
        (0, height - bar_h, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_stat_accent_bar(
    theme: ResolvedTheme, width: int, output_path: Path
) -> Path:
    """Create a crisp horizontal accent bar PNG for stat-card reveal animation."""
    bar_w = max(240, int(width * 0.56))
    bar = Image.new("RGBA", (bar_w, 8), theme.rgba("accent_primary", 255))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bar.save(output_path, format="PNG")
    return output_path
