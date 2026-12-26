"""Theme, typography, color palette, and brand asset engine for TubeProject.

Loads and validates `config/theme.yaml`, resolves bundled or system fonts for
Pillow rendering, computes WCAG contrast checks, and generates reusable NAFO
channel frames, badges, and visual style previews.
"""

from __future__ import annotations

import argparse
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
FontRole = Literal[
    "display", "headline", "body", "emphasis_italic", "mono", "devanagari"
]


def _default_project_root() -> Path:
    """Resolve repository root relative to ``src/theme.py``."""
    return Path(__file__).resolve().parent.parent


def _default_system_font_dirs() -> list[Path]:
    """Return existing OS font directories searched after repo-local font paths."""
    dirs: list[Path] = []
    win_dir = os.environ.get("WINDIR")
    if win_dir:
        dirs.append(Path(win_dir) / "Fonts")
    dirs.extend(
        [
            Path("C:/Windows/Fonts"),
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
        ]
    )
    return [d for d in dirs if d.is_dir()]


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    """Convert a `#RRGGBB` hex string to an `(R, G, B)` tuple."""
    cleaned = value.strip()
    if not _HEX_COLOR_RE.match(cleaned):
        raise ValueError(f"Expected #RRGGBB hex color, got {value!r}")
    return (int(cleaned[1:3], 16), int(cleaned[3:5], 16), int(cleaned[5:7], 16))


def hex_to_rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    """Convert a `#RRGGBB` hex string and 0..255 alpha into `(R, G, B, A)`."""
    if not 0 <= alpha <= 255:
        raise ValueError(f"Alpha must be in 0..255, got {alpha}")
    r, g, b = hex_to_rgb(value)
    return (r, g, b, alpha)


def _relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance (0.0 black .. 1.0 white) for sRGB hex."""

    def _channel(c: int) -> float:
        srgb = c / 255.0
        return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4

    r, g, b = hex_to_rgb(hex_color)
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio (1.0 to 21.0) between two hex colors."""
    lum1 = _relative_luminance(fg_hex)
    lum2 = _relative_luminance(bg_hex)
    bright, dark = max(lum1, lum2), min(lum1, lum2)
    return round((bright + 0.05) / (dark + 0.05), 2)


def best_contrast_text(
    bg_hex: str, light_hex: str = "#FFFFFF", dark_hex: str = "#0A0D14"
) -> str:
    """Return whichever of `light_hex` or `dark_hex` has higher WCAG contrast."""
    if wcag_contrast_ratio(dark_hex, bg_hex) > wcag_contrast_ratio(light_hex, bg_hex):
        return dark_hex
    return light_hex


class BrandIdentity(BaseModel):
    """Channel branding strings rendered into badges, watermarks, and frames."""

    model_config = ConfigDict(extra="forbid")

    channel_name: str = Field(min_length=1)
    badge_text: str = Field(min_length=1, max_length=10)
    tagline: str = Field(min_length=1)
    watermark_text: str = Field(min_length=1)


class FontRoleSpec(BaseModel):
    """Ordered list of candidate font paths or filenames for a visual role."""

    model_config = ConfigDict(extra="forbid")

    candidates: list[str] = Field(min_length=1)


class FontStackConfig(BaseModel):
    """Complete typography role mapping."""

    model_config = ConfigDict(extra="forbid")

    display: FontRoleSpec
    headline: FontRoleSpec
    body: FontRoleSpec
    emphasis_italic: FontRoleSpec
    mono: FontRoleSpec
    devanagari: FontRoleSpec

    def for_role(self, role: FontRole) -> FontRoleSpec:
        """Return candidate font spec for the requested semantic role."""
        return getattr(self, role)


class TypographyScale(BaseModel):
    """Pixel font sizes for a target canvas aspect ratio."""

    model_config = ConfigDict(extra="forbid")

    channel_badge: int = Field(ge=12, le=120)
    chapter_kicker: int = Field(ge=12, le=120)
    chapter_title: int = Field(ge=20, le=160)
    headline: int = Field(ge=20, le=140)
    stat_value: int = Field(ge=32, le=240)
    stat_label: int = Field(ge=16, le=120)
    caption: int = Field(ge=16, le=120)
    source_tag: int = Field(ge=12, le=80)
    thumbnail_kicker: int = Field(ge=20, le=140)
    thumbnail_title: int = Field(ge=20, le=140)


class TypographyConfig(BaseModel):
    """Responsive typography scales for 16:9 and 9:16 renders."""

    model_config = ConfigDict(extra="forbid")

    scale_16x9: TypographyScale
    scale_9x16: TypographyScale


class ColorPalette(BaseModel):
    """Validated `#RRGGBB` color combination for a channel theme preset."""

    model_config = ConfigDict(extra="forbid")

    bg_dark: str
    bg_chapter: str
    bg_stat: str
    bg_lower_third: str
    accent_primary: str
    accent_secondary: str
    accent_alert: str
    text_primary: str
    text_muted: str
    text_on_light: str
    highlight_bar: str
    badge_bg: str
    badge_border: str
    gradient_start: str
    gradient_mid: str
    gradient_end: str
    lower_third_rgba: tuple[int, int, int, int]

    @field_validator(
        "bg_dark",
        "bg_chapter",
        "bg_stat",
        "bg_lower_third",
        "accent_primary",
        "accent_secondary",
        "accent_alert",
        "text_primary",
        "text_muted",
        "text_on_light",
        "highlight_bar",
        "badge_bg",
        "badge_border",
        "gradient_start",
        "gradient_mid",
        "gradient_end",
    )
    @classmethod
    def _validate_hex(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not _HEX_COLOR_RE.match(cleaned):
            raise ValueError(f"Expected #RRGGBB hex color, got {value!r}")
        return cleaned

    @field_validator("lower_third_rgba")
    @classmethod
    def _validate_rgba(
        cls, value: tuple[int, int, int, int]
    ) -> tuple[int, int, int, int]:
        if any(not 0 <= channel <= 255 for channel in value):
            raise ValueError(f"RGBA channels must be in 0..255, got {value!r}")
        return value


class ThemePreset(BaseModel):
    """Named color theme combination with optional font stack overrides."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    palette: ColorPalette
    font_overrides: dict[FontRole, FontRoleSpec] = Field(default_factory=dict)


class ThemeConfig(BaseModel):
    """Top-level schema for `config/theme.yaml`."""

    model_config = ConfigDict(extra="forbid")

    active_theme: str = Field(min_length=1)
    brand: BrandIdentity
    fonts: FontStackConfig
    typography: TypographyConfig
    themes: dict[str, ThemePreset] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_active_theme(self) -> ThemeConfig:
        if self.active_theme not in self.themes:
            raise ValueError(
                f"active_theme {self.active_theme!r} not found in themes: "
                f"{sorted(self.themes)}"
            )
        return self


class ResolvedTheme:
    """Runtime accessor pairing a selected ThemePreset with font loading."""

    def __init__(
        self,
        name: str,
        preset: ThemePreset,
        brand: BrandIdentity,
        fonts: FontStackConfig,
        typography: TypographyConfig,
        project_root: Optional[Path] = None,
    ) -> None:
        self.name = name
        self.preset = preset
        self.palette = preset.palette
        self.brand = brand
        self.fonts = fonts
        self.typography = typography
        self.project_root = (project_root or _default_project_root()).resolve()

    def rgb(self, token: str) -> tuple[int, int, int]:
        """Return `(R, G, B)` for a named palette color token."""
        return hex_to_rgb(getattr(self.palette, token))

    def rgba(self, token: str, alpha: int = 255) -> tuple[int, int, int, int]:
        """Return `(R, G, B, A)` for a named palette color token."""
        return hex_to_rgba(getattr(self.palette, token), alpha=alpha)

    # Check preset-specific font overrides before falling back to shared font stack.
    def font_path(self, role: FontRole) -> Path:
        """Resolve the active font file path, checking preset overrides first."""
        spec = self.preset.font_overrides.get(role) or self.fonts.for_role(role)
        return resolve_font_path(spec, project_root=self.project_root)

    def font(self, role: FontRole, size: int) -> ImageFont.FreeTypeFont:
        """Load a Pillow FreeTypeFont for the requested role and pixel size."""
        path = self.font_path(role)
        return _cached_truetype(str(path), size)


@lru_cache(maxsize=128)
def _cached_truetype(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    """Cache loaded Pillow TrueType fonts to avoid repeated disk reads per card."""
    return ImageFont.truetype(font_path, size=size)


def resolve_font_path(
    role_spec: FontRoleSpec,
    project_root: Optional[Path] = None,
    system_font_dirs: Optional[list[Path]] = None,
) -> Path:
    """Resolve the first existing font file from project assets or system dirs."""
    root = (project_root or _default_project_root()).resolve()
    search_dirs = (
        system_font_dirs
        if system_font_dirs is not None
        else _default_system_font_dirs()
    )

    for candidate in role_spec.candidates:
        cand_path = Path(candidate)
        if cand_path.is_absolute() and cand_path.is_file():
            return cand_path
        rel_path = root / cand_path
        if rel_path.is_file():
            return rel_path
        for font_dir in search_dirs:
            sys_path = font_dir / cand_path.name
            if sys_path.is_file():
                return sys_path

    raise FileNotFoundError(
        f"No font found from candidates {role_spec.candidates!r} under {root}"
    )


def load_theme_config(path: Path) -> ThemeConfig:
    """Load and validate `config/theme.yaml`."""
    if not path.is_file():
        raise FileNotFoundError(f"Theme config file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data: Any = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping at root of {path}")
    return ThemeConfig.model_validate(data)


def resolve_theme(
    theme_cfg: ThemeConfig,
    theme_name: Optional[str] = None,
    project_root: Optional[Path] = None,
) -> ResolvedTheme:
    """Select an active ThemePreset by name or config default."""
    selected = theme_name or theme_cfg.active_theme
    if selected not in theme_cfg.themes:
        raise ValueError(
            f"Unknown theme {selected!r}; available: {sorted(theme_cfg.themes)}"
        )
    return ResolvedTheme(
        name=selected,
        preset=theme_cfg.themes[selected],
        brand=theme_cfg.brand,
        fonts=theme_cfg.fonts,
        typography=theme_cfg.typography,
        project_root=project_root,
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


def generate_brand_assets(
    theme_cfg: ThemeConfig,
    project_root: Optional[Path] = None,
    theme_name: Optional[str] = None,
    preview_path: Optional[Path] = None,
) -> dict[str, Path]:
    """Generate NAFO logo badge, 16:9/9:16 frame overlays, and theme preview."""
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


def main() -> None:
    """CLI entrypoint to validate, inspect, and render NAFO theme assets."""
    parser = argparse.ArgumentParser(
        description="NAFO - NewsAndFactsOnly theme & brand asset generator"
    )
    parser.add_argument(
        "--theme",
        default=None,
        help="Optional theme override (defaults to config/theme.yaml active_theme)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available themes and resolved font paths without rendering",
    )
    parser.add_argument(
        "--samples",
        action="store_true",
        help="Render 1920x1080 sample frames for all themes to output/samples/themes",
    )
    parser.add_argument(
        "--preview-out",
        default=None,
        help="Optional custom output path for theme_preview.png",
    )
    args = parser.parse_args()

    root = _default_project_root()
    cfg = load_theme_config(root / "config" / "theme.yaml")
    resolved = resolve_theme(cfg, theme_name=args.theme, project_root=root)

    if args.list:
        print(f"Channel: {resolved.brand.channel_name} [{resolved.brand.badge_text}]")
        print(f"Active theme: {resolved.name} ({resolved.preset.display_name})")
        for name, preset in cfg.themes.items():
            print(f"  - {name}: {preset.display_name}")
        roles: tuple[FontRole, ...] = (
            "display",
            "headline",
            "body",
            "emphasis_italic",
            "mono",
            "devanagari",
        )
        for role in roles:
            print(f"  font[{role}] -> {resolved.font_path(role)}")
        return

    if args.samples:
        samples_dir = root / "output" / "samples" / "themes"
        sample_outputs = render_theme_samples(cfg, samples_dir, project_root=root)
        for key, path in sample_outputs.items():
            print(f"{key}: {path}")
        return

    preview = Path(args.preview_out) if args.preview_out else None
    generated = generate_brand_assets(
        cfg, project_root=root, theme_name=args.theme, preview_path=preview
    )
    for key, path in generated.items():
        print(f"{key}: {path}")


if __name__ == "__main__":
    main()
