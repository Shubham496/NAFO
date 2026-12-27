"""Single-preset typography & color swatch preview card renderer."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from src.theme.brand import _draw_horizontal_gradient
from src.theme.models import (
    ThemeConfig,
    best_contrast_text,
    hex_to_rgb,
    resolve_theme,
)


def render_theme_preview(
    theme_cfg: ThemeConfig,
    output_path: Path,
    project_root: Optional[Path] = None,
) -> Path:
    """Render a 1920x1080 visual spec sheet showing fonts, cards, and palettes."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    active = resolve_theme(theme_cfg, project_root=project_root)
    width, height = 1920, 1080
    img = Image.new("RGBA", (width, height), active.rgba("bg_dark", 255))
    draw = ImageDraw.Draw(img)

    # Top header banner
    draw.rectangle([(0, 0), (width, 132)], fill=active.rgba("bg_chapter", 255))
    _draw_horizontal_gradient(
        img,
        (0, 126, width, 132),
        active.rgb("gradient_start"),
        active.rgb("gradient_mid"),
        active.rgb("gradient_end"),
    )
    draw.rectangle(
        [(48, 28), (196, 98)],
        fill=active.rgb("badge_bg"),
        outline=active.rgb("badge_border"),
        width=3,
    )
    draw.text(
        (122, 63),
        active.brand.badge_text,
        font=active.font("display", 42),
        fill=active.rgb("accent_primary"),
        anchor="mm",
    )
    draw.text(
        (224, 52),
        active.brand.channel_name,
        font=active.font("headline", 38),
        fill=active.rgb("text_primary"),
        anchor="lm",
    )
    draw.text(
        (224, 92),
        f"ACTIVE THEME: {active.preset.display_name}  |  {active.brand.tagline}",
        font=active.font("mono", 20),
        fill=active.rgb("accent_primary"),
        anchor="lm",
    )

    # Left column: 3 Color Combination Cards
    y_cursor = 172
    draw.text(
        (48, y_cursor),
        "COLOR COMBINATIONS",
        font=active.font("mono", 24),
        fill=active.rgb("text_muted"),
    )
    y_cursor += 40
    swatch_keys = [
        "bg_dark",
        "bg_stat",
        "accent_primary",
        "accent_secondary",
        "accent_alert",
        "text_primary",
    ]
    for slug, preset in theme_cfg.themes.items():
        card_h = 150
        card_box = (48, y_cursor, 930, y_cursor + card_h)
        border = (
            active.rgb("accent_primary")
            if slug == active.name
            else active.rgb("text_muted")
        )
        draw.rectangle(
            card_box,
            fill=hex_to_rgb(preset.palette.bg_chapter),
            outline=border,
            width=3 if slug == active.name else 1,
        )
        draw.text(
            (68, y_cursor + 14),
            preset.display_name,
            font=active.font("headline", 22),
            fill=hex_to_rgb(preset.palette.text_primary),
        )
        draw.text(
            (68, y_cursor + 44),
            preset.description,
            font=active.font("body", 15),
            fill=hex_to_rgb(preset.palette.text_muted),
        )
        sx = 68
        for key in swatch_keys:
            hex_val = getattr(preset.palette, key)
            draw.rectangle(
                [(sx, y_cursor + 74), (sx + 124, y_cursor + 114)],
                fill=hex_to_rgb(hex_val),
                outline=(255, 255, 255),
                width=1,
            )
            draw.text(
                (sx + 62, y_cursor + 121),
                hex_val,
                font=active.font("mono", 14),
                fill=hex_to_rgb(preset.palette.text_muted),
                anchor="mt",
            )
            sx += 138
        y_cursor += 164

    # Right column: Typography Specimens + Maroon Stat Card + Lower-Third Mockup
    rx = 980
    draw.text(
        (rx, 172),
        "TYPOGRAPHY ROLES & BROADCAST CARDS",
        font=active.font("mono", 24),
        fill=active.rgb("text_muted"),
    )

    # Typography box
    draw.rectangle(
        [(rx, 212), (1872, 540)],
        fill=active.rgb("bg_chapter"),
        outline=active.rgb("text_muted"),
        width=1,
    )
    samples = [
        ("DISPLAY", "display", 30, "INDIA-EU FTA SIGNED AT BRUSSELS", "accent_primary"),
        ("HEADLINE", "headline", 30, "Fact-Checked Daily Briefing", "text_primary"),
        ("BODY", "body", 24, "Verified reporting with zero speculation.", "text_muted"),
        (
            "EMPHASIS",
            "emphasis_italic",
            30,
            '"Mother of all deals" — Key quote',
            "accent_primary",
        ),
        (
            "MONO",
            "mono",
            22,
            "UTC 18:00  |  -14.0 LUFS  |  SOURCE: THE HINDU",
            "text_primary",
        ),
    ]
    sy = 236
    for label, role, fsize, text_val, color_tok in samples:
        draw.text(
            (rx + 24, sy + 14),
            label,
            font=active.font("mono", 16),
            fill=active.rgb("accent_secondary"),
        )
        draw.text(
            (rx + 150, sy),
            text_val,
            font=active.font(role, fsize),  # type: ignore[arg-type]
            fill=active.rgb(color_tok),
        )
        sy += 58

    # Maroon Stat Callout Card Mockup
    draw.rectangle(
        [(rx, 568), (1872, 796)],
        fill=active.rgb("bg_stat"),
        outline=active.rgb("accent_primary"),
        width=3,
    )
    draw.text(
        (rx + 36, 616),
        "2 BILLION PEOPLE · 25% GLOBAL GDP",
        font=active.font("display", 38),
        fill=active.rgb("accent_primary"),
    )
    draw.text(
        (rx + 36, 694),
        "Verified scale in NAFO stat callout card",
        font=active.font("emphasis_italic", 26),
        fill=active.rgb("text_primary"),
    )
    draw.text(
        (rx + 36, 748),
        "SOURCE: THE HINDU  |  VERIFIED LAST 24H",
        font=active.font("mono", 18),
        fill=active.rgb("text_muted"),
    )

    # Lower-Third White Highlight-Strip Headline Mockup + Magenta Karaoke Pill
    draw.rectangle(
        [(rx, 824), (1872, 1020)],
        fill=active.rgb("bg_lower_third"),
        outline=active.rgb("text_muted"),
        width=1,
    )
    # Magenta karaoke pill preview
    draw.rounded_rectangle(
        [(rx + 36, 848), (rx + 320, 898)],
        radius=12,
        fill=active.rgb("accent_secondary"),
    )
    pill_fg = best_contrast_text(
        active.palette.accent_secondary,
        active.palette.text_primary,
        active.palette.text_on_light,
    )
    draw.text(
        (rx + 178, 873),
        "FACT-CHECKED",
        font=active.font("headline", 28),
        fill=hex_to_rgb(pill_fg),
        anchor="mm",
    )
    draw.text(
        (rx + 340, 873),
        "DAILY BRIEFING",
        font=active.font("headline", 28),
        fill=active.rgb("text_primary"),
        anchor="lm",
    )
    # White bar headline
    draw.rectangle(
        [(rx + 36, 924), (rx + 790, 984)],
        fill=active.rgb("highlight_bar"),
    )
    draw.text(
        (rx + 52, 954),
        "NAFO - NEWS AND FACTS ONLY",
        font=active.font("headline", 36),
        fill=active.rgb("text_on_light"),
        anchor="lm",
    )

    # Subtle bottom gradient strip on preview
    _draw_horizontal_gradient(
        img,
        (0, height - 12, width, height),
        active.rgb("gradient_start"),
        active.rgb("gradient_mid"),
        active.rgb("gradient_end"),
    )
    img.convert("RGB").save(output_path, format="PNG")
    return output_path
