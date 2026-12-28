"""Theme, typography, color palette, and brand asset package for TubeProject."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.theme.brand import (
    _draw_horizontal_gradient,
    generate_brand_assets,
    render_logo_badge,
    render_logo_variants,
    render_news_frame_16x9,
    render_news_frame_9x16,
    render_wordmark_logo,
)
from src.theme.models import (
    BrandIdentity,
    ColorPalette,
    FontRole,
    FontRoleSpec,
    FontStackConfig,
    ResolvedTheme,
    ThemeConfig,
    ThemePreset,
    TypographyConfig,
    TypographyScale,
    _cached_truetype,
    _default_project_root,
    _default_system_font_dirs,
    _relative_luminance,
    best_contrast_text,
    hex_to_rgb,
    hex_to_rgba,
    load_theme_config,
    resolve_font_path,
    resolve_theme,
    wcag_contrast_ratio,
)
from src.theme.preview_card import render_theme_preview
from src.theme.samples import (
    _build_sample_backdrop,
    _fit_cover_image,
    render_theme_comparison_grid,
    render_theme_sample_frame,
    render_theme_samples,
)

__all__ = [
    "BrandIdentity",
    "ColorPalette",
    "FontRole",
    "FontRoleSpec",
    "FontStackConfig",
    "ResolvedTheme",
    "ThemeConfig",
    "ThemePreset",
    "TypographyConfig",
    "TypographyScale",
    "_build_sample_backdrop",
    "_cached_truetype",
    "_default_project_root",
    "_default_system_font_dirs",
    "_draw_horizontal_gradient",
    "_fit_cover_image",
    "_relative_luminance",
    "best_contrast_text",
    "generate_brand_assets",
    "hex_to_rgb",
    "hex_to_rgba",
    "load_theme_config",
    "main",
    "render_logo_badge",
    "render_logo_variants",
    "render_news_frame_16x9",
    "render_news_frame_9x16",
    "render_theme_comparison_grid",
    "render_theme_preview",
    "render_theme_sample_frame",
    "render_theme_samples",
    "render_wordmark_logo",
    "resolve_font_path",
    "resolve_theme",
    "wcag_contrast_ratio",
]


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
