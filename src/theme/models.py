"""Theme, typography, color palette, and brand asset engine for TubeProject.

Loads and validates `config/theme.yaml`, resolves bundled or system fonts for
Pillow rendering, computes WCAG contrast checks, and generates reusable NAFO
channel frames, badges, and visual style previews.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from PIL import ImageFont
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
FontRole = Literal[
    "display", "headline", "body", "emphasis_italic", "mono", "devanagari"
]


def _default_project_root() -> Path:
    """Resolve repository root relative to ``src/theme.py``."""
    return Path(__file__).resolve().parent.parent.parent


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
    repo_root = _default_project_root().resolve()
    root = (project_root or repo_root).resolve()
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
        # Allow temporary project_root (e.g. pytest tmp_path) to reuse bundled repo
        # fonts when callers do not pass explicit system_font_dirs for isolation.
        if system_font_dirs is None and root != repo_root:
            repo_path = repo_root / cand_path
            if repo_path.is_file():
                return repo_path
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
