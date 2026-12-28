"""Unit tests for NAFO theme, font resolution, color contrast, and brand assets."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from src.config_loader import default_project_root, load_config
from src.theme import (
    FontRoleSpec,
    ThemeConfig,
    best_contrast_text,
    generate_brand_assets,
    hex_to_rgb,
    load_theme_config,
    render_theme_samples,
    resolve_font_path,
    resolve_theme,
    wcag_contrast_ratio,
)


def test_nafo_channel_and_theme_configs_validate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repo channel and theme configs validate NAFO branding and contrast."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    mock_env = tmp_path / ".env"
    mock_env.write_text("GEMINI_API_KEY=dummy-key\n", encoding="utf-8")

    root = default_project_root()
    cfg = load_config(project_root=root, env_file=mock_env)

    assert cfg.channel.channel.name == "NAFO - NewsAndFactsOnly"
    assert cfg.channel.channel.brand_badge == "NAFO"
    assert cfg.channel.channel.theme == "nafo_cobalt_redesign"
    assert cfg.theme is not None
    assert cfg.theme.active_theme == "nafo_cobalt_redesign"
    assert cfg.theme.brand.channel_name == "NAFO - NewsAndFactsOnly"
    assert cfg.theme.brand.badge_text == "NAFO"
    assert len(cfg.theme.themes) >= 5

    for preset_name, preset in cfg.theme.themes.items():
        p = preset.palette
        assert wcag_contrast_ratio(p.text_primary, p.bg_dark) >= 12.0, preset_name
        assert wcag_contrast_ratio(p.text_primary, p.bg_stat) >= 8.0, preset_name
        assert wcag_contrast_ratio(p.text_on_light, p.highlight_bar) >= 12.0
        assert wcag_contrast_ratio(p.accent_primary, p.bg_chapter) >= 6.0
        pill_fg = best_contrast_text(
            p.accent_secondary, p.text_primary, p.text_on_light
        )
        assert wcag_contrast_ratio(pill_fg, p.accent_secondary) >= 4.5, preset_name


def test_theme_validation_rejects_bad_hex_rgba_or_missing_active() -> None:
    """Invalid hex colors, out-of-range RGBA, or missing active theme fail."""
    root = default_project_root()
    raw = (root / "config" / "theme.yaml").read_text(encoding="utf-8")
    import yaml

    base = yaml.safe_load(raw)

    bad_hex = yaml.safe_load(raw)
    bad_hex["themes"]["nafo_midnight_gold"]["palette"]["accent_primary"] = "gold"
    with pytest.raises(ValidationError):
        ThemeConfig.model_validate(bad_hex)

    bad_rgba = yaml.safe_load(raw)
    bad_rgba["themes"]["nafo_midnight_gold"]["palette"]["lower_third_rgba"] = [
        10,
        10,
        10,
        300,
    ]
    with pytest.raises(ValidationError):
        ThemeConfig.model_validate(bad_rgba)

    bad_active = yaml.safe_load(yaml.safe_dump(base))
    bad_active["active_theme"] = "does_not_exist"
    with pytest.raises(ValidationError):
        ThemeConfig.model_validate(bad_active)


def test_resolve_font_path_prefers_project_assets_before_system(
    tmp_path: Path,
) -> None:
    """Project-bundled fonts under assets/fonts take priority over system dirs."""
    custom_font = tmp_path / "assets" / "fonts" / "CustomDisplay.ttf"
    custom_font.parent.mkdir(parents=True)
    custom_font.write_bytes(b"fake-ttf-1")

    sys_dir = tmp_path / "sys_fonts"
    sys_dir.mkdir()
    (sys_dir / "CustomDisplay.ttf").write_bytes(b"fake-ttf-2")
    (sys_dir / "Fallback.ttf").write_bytes(b"fake-ttf-3")

    spec = FontRoleSpec(candidates=["assets/fonts/CustomDisplay.ttf", "Fallback.ttf"])
    resolved = resolve_font_path(
        spec, project_root=tmp_path, system_font_dirs=[sys_dir]
    )
    assert resolved == custom_font

    missing_spec = FontRoleSpec(candidates=["NonExistentFont.ttf"])
    with pytest.raises(FileNotFoundError):
        resolve_font_path(
            missing_spec, project_root=tmp_path, system_font_dirs=[sys_dir]
        )


def test_generate_brand_assets_creates_expected_dimensions(tmp_path: Path) -> None:
    """generate_brand_assets renders badge, 16:9/9:16 frames, and preview PNG."""
    root = default_project_root()
    theme_cfg = load_theme_config(root / "config" / "theme.yaml")
    resolved = resolve_theme(theme_cfg, project_root=root)
    assert resolved.name == "nafo_cobalt_redesign"
    assert hex_to_rgb(resolved.palette.accent_primary) == (255, 210, 63)

    outputs = generate_brand_assets(theme_cfg, project_root=tmp_path)
    assert set(outputs) == {
        "logo",
        "logo_light",
        "logo_navy",
        "logo_transparent_white",
        "logo_transparent_dark",
        "logo_badge",
        "frame_16x9",
        "frame_9x16",
        "theme_preview",
    }
    for path in outputs.values():
        assert path.is_file()

    with Image.open(outputs["logo"]) as im_logo:
        assert im_logo.size == (640, 200)
        assert im_logo.mode == "RGBA"
    with Image.open(outputs["logo_transparent_dark"]) as im_td:
        assert im_td.size == (640, 200)
        assert im_td.getpixel((0, 0))[3] == 0
    with Image.open(outputs["frame_16x9"]) as im_16:
        assert im_16.size == (1920, 1080)
        assert im_16.mode == "RGBA"
    with Image.open(outputs["frame_9x16"]) as im_9:
        assert im_9.size == (1080, 1920)
        assert im_9.mode == "RGBA"
    with Image.open(outputs["theme_preview"]) as im_prev:
        assert im_prev.size == (1920, 1080)
        assert im_prev.mode == "RGB"


def test_render_theme_samples_creates_all_presets_and_grid(tmp_path: Path) -> None:
    """render_theme_samples produces one 16:9 sample per preset plus a grid."""
    root = default_project_root()
    theme_cfg = load_theme_config(root / "config" / "theme.yaml")
    out_dir = tmp_path / "theme_samples"
    outputs = render_theme_samples(theme_cfg, out_dir, project_root=root)

    assert "comparison_grid" in outputs
    for slug in theme_cfg.themes:
        assert slug in outputs
        assert outputs[slug].is_file()
        with Image.open(outputs[slug]) as sample_im:
            assert sample_im.size == (1920, 1080)

    with Image.open(outputs["comparison_grid"]) as grid_im:
        assert grid_im.size == (1920, 1080)


def test_all_theme_presets_resolve_bundled_fonts_without_system_dirs(
    tmp_path: Path,
) -> None:
    """Task 10.10: active roles resolve from bundled OFL fonts with zero OS fonts."""
    root = default_project_root()
    bundled_dir = (root / "assets" / "fonts").resolve()
    theme_cfg = load_theme_config(root / "config" / "theme.yaml")
    active_roles = ("display", "headline", "body", "emphasis_italic", "mono")

    for slug, preset in theme_cfg.themes.items():
        for role in active_roles:
            spec = preset.font_overrides.get(role) or theme_cfg.fonts.for_role(role)
            resolved = resolve_font_path(spec, project_root=root, system_font_dirs=[])
            assert resolved.is_file(), f"{slug}.{role} missing: {resolved}"
            assert (
                resolved.resolve().parent == bundled_dir
            ), f"{slug}.{role} escaped bundled fonts dir: {resolved}"

    # Temp project_root without copied fonts must still resolve bundled repo fonts.
    tmp_theme = resolve_theme(theme_cfg, project_root=tmp_path)
    for role in active_roles:
        resolved = tmp_theme.font_path(role)
        assert resolved.resolve().parent == bundled_dir
