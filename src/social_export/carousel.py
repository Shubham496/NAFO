"""Per-story 1080x1350 (4:5) Instagram multi-slide carousel renderer."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageOps

from src.cards import (
    _draw_brand_badge,
    _resolve_active_theme,
    _wrap_text,
    ensure_logo_badge,
    format_stat_value_with_context,
)
from src.config_loader import AppConfig
from src.schemas import EpisodeManifest, ScriptBeat, StorySourceRef
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)

from .models import _POST_H, _POST_W, StoryPostExport, _write_story_caption


def _draw_slide_footer(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    source_label: str,
    slide_idx: int,
    total_slides: int,
) -> None:
    """Draw source tag, ``SLIDE X/Y`` counter, and bottom gradient accent bar."""
    draw.text(
        (60, _POST_H - 64),
        source_label.upper(),
        font=theme.font("mono", 20),
        fill=theme.rgba("text_muted", 255),
        anchor="lm",
    )
    draw.text(
        (_POST_W - 60, _POST_H - 64),
        f"SLIDE {slide_idx}/{total_slides}",
        font=theme.font("mono", 20),
        fill=theme.rgba("accent_primary", 255),
        anchor="rm",
    )
    _draw_horizontal_gradient(
        img,
        (0, _POST_H - 14, _POST_W, _POST_H),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )


def _render_photo_carousel_slide(
    photo_path: Optional[Path],
    headline: str,
    kicker: str,
    source_label: str,
    slide_idx: int,
    total_slides: int,
    theme: ResolvedTheme,
    out_path: Path,
) -> Path:
    """Render a 1080x1350 carousel slide with top photo zone and headline strips."""
    img = Image.new("RGBA", (_POST_W, _POST_H), theme.rgba("bg_dark", 255))
    photo_h = 740

    if photo_path is not None and photo_path.is_file():
        with Image.open(photo_path) as src:
            fitted = ImageOps.fit(
                src.convert("RGB"),
                (_POST_W, photo_h),
                method=Image.Resampling.LANCZOS,
            ).convert("RGBA")
        img.paste(fitted, (0, 0))
    else:
        draw_bg = ImageDraw.Draw(img)
        draw_bg.rectangle([(0, 0), (_POST_W, photo_h)], fill=theme.rgba("bg_stat", 255))

    draw = ImageDraw.Draw(img)
    draw.rectangle(
        [(0, photo_h), (_POST_W, _POST_H)], fill=theme.rgba("bg_lower_third", 255)
    )
    draw.rectangle(
        [(0, photo_h), (_POST_W, photo_h + 5)], fill=theme.rgba("accent_primary", 255)
    )
    _draw_brand_badge(draw, theme, 60, photo_h + 34, kicker)

    hl_font = theme.font("headline", 48)
    lines = _wrap_text(draw, headline.upper(), hl_font, _POST_W - 140, max_lines=4)
    bar_rgb = theme.rgb("highlight_bar")
    fg_rgb = hex_to_rgb(
        best_contrast_text(
            theme.palette.highlight_bar,
            theme.palette.text_primary,
            theme.palette.text_on_light,
        )
    )
    cy = photo_h + 114
    for line in lines:
        lw = int(draw.textlength(line, font=hl_font)) + 32
        draw.rectangle([(60, cy), (60 + lw, cy + 70)], fill=(*bar_rgb, 255))
        draw.text((76, cy + 35), line, font=hl_font, fill=(*fg_rgb, 255), anchor="lm")
        cy += 82

    _draw_slide_footer(img, draw, theme, source_label, slide_idx, total_slides)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def _render_stat_carousel_slide(
    beat: ScriptBeat,
    slide_idx: int,
    total_slides: int,
    theme: ResolvedTheme,
    out_path: Path,
) -> Path:
    """Render a 1080x1350 framed statistic slide for ``stat_card`` beats."""
    img = Image.new("RGBA", (_POST_W, _POST_H), theme.rgba("bg_stat", 255))
    draw = ImageDraw.Draw(img)
    pad = 64
    draw.rectangle(
        [(pad, 64), (_POST_W - pad, _POST_H - 110)],
        fill=theme.rgba("bg_stat", 255),
        outline=theme.rgba("accent_primary", 255),
        width=4,
    )
    _draw_brand_badge(
        draw, theme, pad + 36, 104, beat.category or "KEY FACT & STATISTIC"
    )

    raw_stat = (beat.stat_value or beat.on_screen_text or "KEY FACT").strip()
    stat_val = (
        format_stat_value_with_context(raw_stat, beat.stat_label)
        if beat.stat_value
        else raw_stat
    )
    val_font = theme.font("display", 112)
    val_lines = _wrap_text(
        draw, stat_val, val_font, (_POST_W - pad * 2) - 80, max_lines=2
    )
    vy = 320
    for vline in val_lines:
        draw.text(
            (_POST_W // 2, vy),
            vline,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
            anchor="mt",
        )
        vy += 126

    lbl = (beat.stat_label or beat.on_screen_text or "").strip()
    if lbl and lbl.lower() != stat_val.lower():
        lbl_font = theme.font("headline", 44)
        for lline in _wrap_text(
            draw, lbl, lbl_font, (_POST_W - pad * 2) - 96, max_lines=3
        ):
            draw.text(
                (_POST_W // 2, vy + 24),
                lline,
                font=lbl_font,
                fill=theme.rgba("text_primary", 255),
                anchor="mt",
            )
            vy += 58

    if beat.stat_note:
        note_font = theme.font("emphasis_italic", 30)
        for nline in _wrap_text(
            draw,
            beat.stat_note.strip(),
            note_font,
            (_POST_W - pad * 2) - 96,
            max_lines=3,
        ):
            draw.text(
                (_POST_W // 2, vy + 40),
                nline,
                font=note_font,
                fill=theme.rgba("text_muted", 255),
                anchor="mt",
            )
            vy += 42

    _draw_slide_footer(img, draw, theme, beat.on_screen_source, slide_idx, total_slides)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def _render_sources_carousel_slide(
    ref: StorySourceRef,
    slide_idx: int,
    total_slides: int,
    theme: ResolvedTheme,
    project_root: Path,
    out_path: Path,
) -> Path:
    """Render the closing source-attribution and follow-CTA carousel slide."""
    img = Image.new("RGBA", (_POST_W, _POST_H), theme.rgba("bg_dark", 255))
    logo_path = ensure_logo_badge(project_root, theme)
    with Image.open(logo_path) as logo:
        badge = logo.convert("RGBA").resize((240, 240), Image.Resampling.LANCZOS)
    img.paste(badge, ((_POST_W - 240) // 2, 160), badge)

    draw = ImageDraw.Draw(img)
    draw.rectangle(
        [(_POST_W // 2 - 140, 444), (_POST_W // 2 + 140, 450)],
        fill=theme.rgba("accent_primary", 255),
    )
    draw.text(
        (_POST_W // 2, 500),
        "VERIFIED SOURCE",
        font=theme.font("mono", 28),
        fill=theme.rgba("accent_primary", 255),
        anchor="mt",
    )
    src_font = theme.font("headline", 48)
    cy = 570
    for line in _wrap_text(draw, ref.source_name, src_font, _POST_W - 140, max_lines=2):
        draw.text(
            (_POST_W // 2, cy),
            line,
            font=src_font,
            fill=theme.rgba("text_primary", 255),
            anchor="mt",
        )
        cy += 64

    title_font = theme.font("body", 32)
    cy += 24
    for line in _wrap_text(draw, ref.title, title_font, _POST_W - 160, max_lines=4):
        draw.text(
            (_POST_W // 2, cy),
            line,
            font=title_font,
            fill=theme.rgba("text_muted", 255),
            anchor="mt",
        )
        cy += 44

    draw.text(
        (_POST_W // 2, 1060),
        f"Follow {theme.brand.channel_name} for daily fact-checked news",
        font=theme.font("headline", 32),
        fill=theme.rgba("accent_primary", 255),
        anchor="mt",
    )
    _draw_slide_footer(
        img, draw, theme, f"Source: {ref.source_name}", slide_idx, total_slides
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def export_story_carousel(
    story_idx: int,
    ref: StorySourceRef,
    story_beats: list[ScriptBeat],
    parent_manifest: EpisodeManifest,
    cfg: AppConfig,
    social_dir: Path,
    *,
    theme: Optional[ResolvedTheme] = None,
) -> StoryPostExport:
    """Export ``1080x1350`` (4:5) Instagram multi-slide PNG carousel for one story."""
    active_theme = theme or _resolve_active_theme(cfg)
    timing_by_id = {b.beat_id: b for b in parent_manifest.beats}
    post_dir = social_dir / "posts" / f"{story_idx:02d}_{ref.story_id}"
    post_dir.mkdir(parents=True, exist_ok=True)

    # Pick first real stock photo in story for the cover slide, if any.
    cover_photo: Optional[Path] = None
    for beat in story_beats:
        bt = timing_by_id.get(beat.beat_id)
        if bt and bt.visual_asset.provider != "local_card":
            cand = Path(bt.visual_asset.local_path)
            if cand.is_file():
                cover_photo = cand
                break

    detail_beats = story_beats[:4]
    total_slides = 1 + len(detail_beats) + 1
    slide_paths: list[str] = []

    first_cat = story_beats[0].category or "DAILY BRIEFING"
    cover_path = _render_photo_carousel_slide(
        cover_photo,
        ref.title,
        first_cat,
        f"Source: {ref.source_name}",
        1,
        total_slides,
        active_theme,
        post_dir / "slide_01_cover.png",
    )
    slide_paths.append(str(cover_path))

    for idx, beat in enumerate(detail_beats, start=2):
        out_slide = post_dir / f"slide_{idx:02d}_{beat.beat_id}.png"
        if beat.visual_type == "stat_card":
            _render_stat_carousel_slide(
                beat, idx, total_slides, active_theme, out_slide
            )
        else:
            bt = timing_by_id.get(beat.beat_id)
            beat_photo = (
                Path(bt.visual_asset.local_path)
                if bt and bt.visual_asset.provider != "local_card"
                else cover_photo
            )
            _render_photo_carousel_slide(
                beat_photo,
                beat.on_screen_text or beat.chapter_title,
                beat.category or first_cat,
                beat.on_screen_source,
                idx,
                total_slides,
                active_theme,
                out_slide,
            )
        slide_paths.append(str(out_slide))

    sources_path = _render_sources_carousel_slide(
        ref,
        total_slides,
        total_slides,
        active_theme,
        cfg.project_root,
        post_dir / f"slide_{total_slides:02d}_sources.png",
    )
    slide_paths.append(str(sources_path))

    cap_txt = _write_story_caption(
        post_dir / "caption.txt",
        ref,
        story_beats,
        format_label="InstagramPost #NewsCarousel",
    )
    return StoryPostExport(
        story_id=ref.story_id,
        title=ref.title,
        output_dir=str(post_dir),
        slide_paths=slide_paths,
        caption_text_path=str(cap_txt),
    )
