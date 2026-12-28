"""Multi-preset sample frame & side-by-side comparison grid renderers."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from src.theme.brand import _draw_horizontal_gradient
from src.theme.models import (
    ResolvedTheme,
    ThemeConfig,
    _default_project_root,
    best_contrast_text,
    hex_to_rgb,
    hex_to_rgba,
    resolve_theme,
)


def _fit_cover_image(photo_path: Path, width: int, height: int) -> Image.Image:
    """Resize and center-crop a photo to cover `(width, height)` cleanly."""
    with Image.open(photo_path) as src:
        rgb = src.convert("RGB")
        sw, sh = rgb.size
        scale = max(width / sw, height / sh)
        nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
        left = max(0, (nw - width) // 2)
        top = max(0, (nh - height) // 2)
        return resized.crop((left, top, left + width, top + height))


def _build_sample_backdrop(
    theme: ResolvedTheme,
    width: int,
    height: int,
    sample_photo_path: Optional[Path] = None,
) -> Image.Image:
    """Create a realistic newsroom backdrop for theme sample frames."""
    if sample_photo_path and sample_photo_path.is_file():
        base = _fit_cover_image(sample_photo_path, width, height).convert("RGBA")
        tint = Image.new("RGBA", (width, height), theme.rgba("bg_dark", 115))
        return Image.alpha_composite(base, tint)

    canvas = Image.new("RGBA", (width, height), theme.rgba("bg_dark", 255))
    draw = ImageDraw.Draw(canvas)
    for x in range(0, width, 96):
        draw.line([(x, 0), (x, height)], fill=theme.rgba("text_muted", 22), width=1)
    for y in range(0, height, 96):
        draw.line([(0, y), (width, y)], fill=theme.rgba("text_muted", 22), width=1)
    draw.ellipse(
        [(980, -140), (2060, 940)],
        fill=theme.rgba("bg_stat", 130),
    )
    return canvas


def render_theme_sample_frame(
    theme: ResolvedTheme,
    output_path: Path,
    sample_photo_path: Optional[Path] = None,
) -> Path:
    """Render a realistic 1920x1080 NAFO broadcast sample frame for a theme."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1920, 1080
    img = _build_sample_backdrop(theme, width, height, sample_photo_path)
    draw = ImageDraw.Draw(img)

    # Top-left NAFO corner pill
    draw.rectangle(
        [(188, 38), (504, 92)],
        fill=theme.rgba("bg_dark", 225),
        outline=theme.rgba("text_muted", 120),
        width=2,
    )
    draw.rectangle(
        [(48, 38), (188, 92)],
        fill=theme.rgba("badge_bg", 248),
        outline=theme.rgba("badge_border", 255),
        width=3,
    )
    draw.text(
        (118, 65),
        theme.brand.badge_text,
        font=theme.font("display", 32),
        fill=theme.rgba("accent_primary", 255),
        anchor="mm",
    )
    draw.text(
        (206, 65),
        theme.brand.tagline,
        font=theme.font("mono", 20),
        fill=theme.rgba("text_primary", 245),
        anchor="lm",
    )

    # Top-right theme identity pill so samples are easy to tell apart
    disp_name = theme.font_path("display").stem
    head_name = theme.font_path("headline").stem
    meta_label = f"{theme.name} | {disp_name} + {head_name}"
    draw.rectangle(
        [(1180, 38), (1872, 92)],
        fill=theme.rgba("bg_chapter", 230),
        outline=theme.rgba("accent_primary", 255),
        width=2,
    )
    draw.text(
        (1526, 65),
        meta_label,
        font=theme.font("mono", 18),
        fill=theme.rgba("accent_primary", 255),
        anchor="mm",
    )

    # Center-left Story Chapter Badge + Stat Callout Card (right)
    draw.rectangle(
        [(48, 160), (960, 470)],
        fill=theme.rgba("bg_chapter", 220),
        outline=theme.rgba("text_muted", 120),
        width=2,
    )
    draw.text(
        (84, 212),
        "INFRASTRUCTURE · ECONOMY · INDIA",
        font=theme.font("mono", 22),
        fill=theme.rgba("accent_primary", 255),
    )
    draw.text(
        (84, 268),
        "INDIA-EU TRADE DEAL",
        font=theme.font("display", 66),
        fill=theme.rgba("text_primary", 255),
    )
    draw.text(
        (84, 356),
        "SIGNED AT BRUSSELS",
        font=theme.font("display", 58),
        fill=theme.rgba("accent_primary", 255),
    )
    draw.text(
        (84, 424),
        theme.preset.description,
        font=theme.font("body", 17),
        fill=theme.rgba("text_muted", 240),
    )

    # Right stat callout card
    draw.rectangle(
        [(1020, 160), (1872, 540)],
        fill=theme.rgba("bg_stat", 244),
        outline=theme.rgba("accent_primary", 255),
        width=4,
    )
    draw.text(
        (1060, 216),
        "2 BILLION PEOPLE",
        font=theme.font("display", 68),
        fill=theme.rgba("accent_primary", 255),
    )
    draw.text(
        (1060, 304),
        "25% OF GLOBAL GDP",
        font=theme.font("display", 58),
        fill=theme.rgba("text_primary", 255),
    )
    draw.text(
        (1060, 392),
        '"A historic turning point" — Joint Summit',
        font=theme.font("emphasis_italic", 28),
        fill=theme.rgba("accent_primary", 255),
    )
    draw.text(
        (1060, 476),
        "SOURCE: THE HINDU  |  VERIFIED LAST 24H",
        font=theme.font("mono", 20),
        fill=theme.rgba("text_muted", 255),
    )

    # Karaoke caption pill above lower-third
    draw.rounded_rectangle(
        [(48, 756), (344, 816)],
        radius=14,
        fill=theme.rgba("accent_secondary", 255),
    )
    pill_fg = best_contrast_text(
        theme.palette.accent_secondary,
        theme.palette.text_primary,
        theme.palette.text_on_light,
    )
    draw.text(
        (196, 786),
        "FACT-CHECKED",
        font=theme.font("headline", 30),
        fill=hex_to_rgba(pill_fg, 255),
        anchor="mm",
    )
    draw.text(
        (366, 786),
        "HINDI VOICEOVER + ENGLISH CARDS",
        font=theme.font("headline", 30),
        fill=theme.rgba("text_primary", 255),
        anchor="lm",
    )

    # Lower-third band + auto-sized white highlight-strip headline + palette swatches
    draw.rectangle([(0, 846), (width, 1066)], fill=theme.palette.lower_third_rgba)
    draw.rectangle([(0, 846), (width, 850)], fill=theme.rgba("accent_primary", 255))
    hl_lines = [
        ("INDIA & EU SIGN FREE TRADE PACT", 878, 944, 36),
        ("TARIFFS CUT ACROSS KEY SECTORS", 958, 1024, 36),
    ]
    for line_txt, y0, y1, fsize in hl_lines:
        hl_font = theme.font("headline", fsize)
        bbox = draw.textbbox((68, (y0 + y1) // 2), line_txt, font=hl_font, anchor="lm")
        bar_right = min(1164, bbox[2] + 24)
        draw.rectangle(
            [(48, y0), (bar_right, y1)], fill=theme.rgba("highlight_bar", 255)
        )
        draw.text(
            (68, (y0 + y1) // 2),
            line_txt,
            font=hl_font,
            fill=theme.rgba("text_on_light", 255),
            anchor="lm",
        )

    # Bottom-right mini swatch bar inside lower-third
    sw_keys = (
        "bg_dark",
        "bg_stat",
        "accent_primary",
        "accent_secondary",
        "accent_alert",
        "text_primary",
    )
    sx = 1200
    for key in sw_keys:
        hex_val = getattr(theme.palette, key)
        draw.rectangle(
            [(sx, 886), (sx + 96, 964)],
            fill=hex_to_rgba(hex_val, 255),
            outline=(255, 255, 255, 220),
            width=2,
        )
        draw.text(
            (sx + 48, 976),
            hex_val,
            font=theme.font("mono", 15),
            fill=theme.rgba("text_muted", 255),
            anchor="mt",
        )
        sx += 110

    _draw_horizontal_gradient(
        img,
        (0, 1066, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    img.convert("RGB").save(output_path, format="PNG")
    return output_path


def render_theme_samples(
    theme_cfg: ThemeConfig,
    output_dir: Path,
    project_root: Optional[Path] = None,
    sample_photo_path: Optional[Path] = None,
) -> dict[str, Path]:
    """Render 1920x1080 sample frames for all themes plus a comparison grid."""
    root = (project_root or _default_project_root()).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    photo = sample_photo_path
    if photo is None:
        stock_dir = root / "assets" / "stock"
        if stock_dir.is_dir():
            candidates = sorted(stock_dir.rglob("*.jpg"))
            if candidates:
                photo = candidates[0]

    outputs: dict[str, Path] = {}
    for slug in theme_cfg.themes:
        resolved = resolve_theme(theme_cfg, theme_name=slug, project_root=root)
        sample_path = output_dir / f"sample_{slug}.png"
        render_theme_sample_frame(resolved, sample_path, sample_photo_path=photo)
        outputs[slug] = sample_path

    grid_path = output_dir / "nafo_theme_comparison.png"
    render_theme_comparison_grid(
        theme_cfg, grid_path, sample_paths=outputs, project_root=root
    )
    outputs["comparison_grid"] = grid_path
    return outputs


def render_theme_comparison_grid(
    theme_cfg: ThemeConfig,
    output_path: Path,
    sample_paths: dict[str, Path],
    project_root: Optional[Path] = None,
) -> Path:
    """Arrange all rendered theme sample frames into a 1920x1080 selection grid."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    active = resolve_theme(theme_cfg, project_root=project_root)
    width, height = 1920, 1080
    grid = Image.new("RGB", (width, height), active.rgb("bg_dark"))
    draw = ImageDraw.Draw(grid)

    draw.rectangle([(0, 0), (width, 96)], fill=active.rgb("bg_chapter"))
    draw.text(
        (48, 48),
        f"{active.brand.channel_name} — THEME & FONT COMPARISON GALLERY",
        font=active.font("headline", 34),
        fill=active.rgb("accent_primary"),
        anchor="lm",
    )
    draw.text(
        (1872, 48),
        "Select preset name for config/theme.yaml",
        font=active.font("mono", 20),
        fill=active.rgb("text_muted"),
        anchor="rm",
    )

    cols, cell_w, cell_h = 3, 592, 333
    margin_x, start_y, gap_x, gap_y = 48, 126, 24, 96
    for idx, (slug, preset) in enumerate(theme_cfg.themes.items()):
        col = idx % cols
        row = idx // cols
        x0 = margin_x + col * (cell_w + gap_x)
        y0 = start_y + row * (cell_h + gap_y)
        with Image.open(sample_paths[slug]) as tile_src:
            tile = tile_src.convert("RGB").resize(
                (cell_w, cell_h), Image.Resampling.LANCZOS
            )
        grid.paste(tile, (x0, y0))
        border_color = (
            hex_to_rgb(preset.palette.accent_primary)
            if slug == active.name
            else (110, 118, 129)
        )
        draw.rectangle(
            [(x0, y0), (x0 + cell_w, y0 + cell_h)],
            outline=border_color,
            width=3 if slug == active.name else 2,
        )
        draw.text(
            (x0, y0 + cell_h + 10),
            preset.display_name,
            font=active.font("headline", 22),
            fill=hex_to_rgb(preset.palette.accent_primary),
        )
        draw.text(
            (x0, y0 + cell_h + 40),
            f"slug: {slug}",
            font=active.font("mono", 16),
            fill=active.rgb("text_muted"),
        )

    grid.save(output_path, format="PNG")
    return output_path
