"""Brand logos, badges, and 16:9 / 9:16 news frame generators."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from src.theme.models import (
    ResolvedTheme,
    ThemeConfig,
    _default_project_root,
    hex_to_rgba,
    resolve_theme,
)


def _draw_horizontal_gradient(
    img: Image.Image,
    box: tuple[int, int, int, int],
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    c3: tuple[int, int, int],
    alpha: int = 255,
) -> None:
    """Paint a 3-stop horizontal RGB gradient bar across ``box``."""
    x0, y0, x1, y1 = box
    width = max(1, x1 - x0)
    draw = ImageDraw.Draw(img)
    for x in range(x0, x1):
        t = (x - x0) / max(1, width - 1)
        if t <= 0.5:
            u = t * 2.0
            rgb = tuple(int(c1[i] + (c2[i] - c1[i]) * u) for i in range(3))
        else:
            u = (t - 0.5) * 2.0
            rgb = tuple(int(c2[i] + (c3[i] - c2[i]) * u) for i in range(3))
        draw.line([(x, y0), (x, y1 - 1)], fill=(*rgb, alpha))


def render_wordmark_logo(
    theme: ResolvedTheme,
    output_path: Path,
    *,
    width: int = 640,
    height: int = 200,
    font_size: int = 112,
    bg_hex: Optional[str] = None,
    text_hex: Optional[str] = None,
    square_hex: Optional[str] = None,
) -> Path:
    """Render flat ``NAFO ■`` wordmark logo matching ``docs/DESIGN_GUIDE.md``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bg = hex_to_rgba(bg_hex, 255) if bg_hex else (0, 0, 0, 0)
    fg = hex_to_rgba(text_hex, 255) if text_hex else theme.rgba("text_primary", 255)
    sq = (
        hex_to_rgba(square_hex, 255)
        if square_hex
        else theme.rgba("accent_primary", 255)
    )
    img = Image.new("RGBA", (width, height), bg)
    draw = ImageDraw.Draw(img)

    wordmark = theme.brand.badge_text
    font = theme.font("display", font_size)
    sq_size = max(8, font_size // 2)
    gap = max(4, font_size // 4)
    text_box = draw.textbbox((0, 0), wordmark, font=font, anchor="lm")
    text_w = text_box[2] - text_box[0]
    total_w = text_w + gap + sq_size
    start_x = (width - total_w) // 2 - text_box[0]
    mid_y = height // 2
    draw.text((start_x, mid_y), wordmark, font=font, fill=fg, anchor="lm")
    sq_x = start_x + text_box[2] + gap
    sq_y = (height - sq_size) // 2
    draw.rectangle([(sq_x, sq_y), (sq_x + sq_size, sq_y + sq_size)], fill=sq)
    img.save(output_path, format="PNG")
    return output_path


def render_logo_variants(theme: ResolvedTheme, brand_dir: Path) -> dict[str, Path]:
    """Render solid and transparent NAFO wordmark PNG variants into ``brand_dir``."""
    dark_text = theme.palette.text_on_light
    primary_bg = theme.palette.accent_secondary
    navy_bg = theme.palette.bg_dark
    accent_sq = theme.palette.accent_primary
    return {
        "logo": render_wordmark_logo(
            theme,
            brand_dir / "logo.png",
            bg_hex=primary_bg,
            text_hex=theme.palette.text_primary,
            square_hex=accent_sq,
        ),
        "logo_light": render_wordmark_logo(
            theme,
            brand_dir / "logo_light.png",
            bg_hex=theme.palette.text_primary,
            text_hex=dark_text,
            square_hex=accent_sq,
        ),
        "logo_navy": render_wordmark_logo(
            theme,
            brand_dir / "logo_navy.png",
            bg_hex=navy_bg,
            text_hex=theme.palette.text_primary,
            square_hex=accent_sq,
        ),
        "logo_transparent_white": render_wordmark_logo(
            theme,
            brand_dir / "logo_transparent_white.png",
            bg_hex=None,
            text_hex=theme.palette.text_primary,
            square_hex=accent_sq,
        ),
        "logo_transparent_dark": render_wordmark_logo(
            theme,
            brand_dir / "logo_transparent_dark.png",
            bg_hex=None,
            text_hex=dark_text,
            square_hex=accent_sq,
        ),
    }


def render_logo_badge(theme: ResolvedTheme, output_path: Path) -> Path:
    """Render flat NAFO wordmark + signal yellow square badge PNG (transparent)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 560, 120
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Flat Cobalt block with bold NAFO wordmark + half-height yellow square
    draw.rectangle([(0, 0), (width, height)], fill=theme.rgba("badge_bg", 255))
    badge_font = theme.font("display", 72)
    text_x = 40
    draw.text(
        (text_x, height // 2),
        theme.brand.badge_text,
        font=badge_font,
        fill=theme.rgba("text_primary", 255),
        anchor="lm",
    )
    bbox = draw.textbbox(
        (text_x, height // 2), theme.brand.badge_text, font=badge_font, anchor="lm"
    )
    sq_size = 36
    sq_x = bbox[2] + 18
    sq_y = (height - sq_size) // 2
    draw.rectangle(
        [(sq_x, sq_y), (sq_x + sq_size, sq_y + sq_size)],
        fill=theme.rgba("accent_primary", 255),
    )

    # Clean divider + tagline
    sub_font = theme.font("headline", 20)
    draw.text(
        (sq_x + sq_size + 26, height // 2),
        "NEWS AND\nFACTS ONLY",
        font=sub_font,
        fill=theme.rgba("text_primary", 235),
        anchor="lm",
        spacing=4,
    )
    img.save(output_path, format="PNG")
    return output_path


def render_news_frame_16x9(theme: ResolvedTheme, output_path: Path) -> Path:
    """Render transparent 1920x1080 broadcast frame overlay for briefing_16x9."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1920, 1080
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Lower-third dark translucent band + bottom accent bar
    draw.rectangle(
        [(0, 916), (width, 1068)],
        fill=theme.palette.lower_third_rgba,
    )
    draw.rectangle(
        [(0, 916), (width, 919)],
        fill=theme.rgba("accent_primary", 230),
    )
    _draw_horizontal_gradient(
        img,
        (0, 1068, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )

    # Top-left flat NAFO wordmark + signal yellow square (redesign mark)
    mark_bg = theme.rgba("badge_bg", 245)
    draw.rectangle([(48, 36), (236, 92)], fill=mark_bg)
    badge_font = theme.font("display", 38)
    draw.text(
        (68, 64),
        theme.brand.badge_text,
        font=badge_font,
        fill=theme.rgba("text_primary", 255),
        anchor="lm",
    )
    bbox = draw.textbbox((68, 64), theme.brand.badge_text, font=badge_font, anchor="lm")
    sq_size = 19
    sq_x = bbox[2] + 10
    draw.rectangle(
        [(sq_x, 64 - sq_size // 2), (sq_x + sq_size, 64 + sq_size // 2)],
        fill=theme.rgba("accent_primary", 255),
    )

    img.save(output_path, format="PNG")
    return output_path


def render_news_frame_9x16(theme: ResolvedTheme, output_path: Path) -> Path:
    """Render transparent 1080x1920 Shorts frame overlay for mews_9x16."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1080, 1920
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Solid black/obsidian lower-third zone (y = 1240..1906)
    draw.rectangle(
        [(0, 1240), (width, 1906)],
        fill=theme.rgba("bg_lower_third", 255),
    )
    draw.rectangle(
        [(0, 1240), (width, 1244)],
        fill=theme.rgba("accent_primary", 255),
    )
    _draw_horizontal_gradient(
        img,
        (0, 1906, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )

    # Flat NAFO wordmark + yellow square at top of lower-third
    badge_font = theme.font("display", 48)
    draw.text(
        (80, 1296),
        theme.brand.badge_text,
        font=badge_font,
        fill=theme.rgba("text_primary", 255),
        anchor="lm",
    )
    bbox = draw.textbbox(
        (80, 1296), theme.brand.badge_text, font=badge_font, anchor="lm"
    )
    sq_size = 24
    sq_x = bbox[2] + 12
    draw.rectangle(
        [(sq_x, 1296 - sq_size // 2), (sq_x + sq_size, 1296 + sq_size // 2)],
        fill=theme.rgba("accent_primary", 255),
    )

    img.save(output_path, format="PNG")
    return output_path


def generate_brand_assets(
    theme_cfg: ThemeConfig,
    project_root: Optional[Path] = None,
    theme_name: Optional[str] = None,
    preview_path: Optional[Path] = None,
) -> dict[str, Path]:
    """Generate NAFO logo badge, 16:9/9:16 frame overlays, and theme preview."""
    from src.theme.preview_card import render_theme_preview

    root = (project_root or _default_project_root()).resolve()
    resolved = resolve_theme(theme_cfg, theme_name=theme_name, project_root=root)

    brand_dir = root / "assets" / "brand"
    frames_dir = brand_dir / "frames"
    outputs = {
        **render_logo_variants(resolved, brand_dir),
        "logo_badge": render_logo_badge(resolved, brand_dir / "logo_badge.png"),
        "frame_16x9": render_news_frame_16x9(
            resolved, frames_dir / "frame_news_16x9.png"
        ),
        "frame_9x16": render_news_frame_9x16(
            resolved, frames_dir / "frame_news_9x16.png"
        ),
        "theme_preview": render_theme_preview(
            theme_cfg,
            preview_path or (brand_dir / "theme_preview.png"),
            project_root=root,
        ),
    }
    return outputs
