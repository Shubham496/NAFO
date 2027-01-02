"""Standalone 1080x1350 (4:5) Instagram carousel PNG slide renderer."""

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
from src.social_common import (
    _POST_H,
    _POST_W,
    StoryPostExport,
    write_plain_story_caption,
)
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)

from .models import CarouselDeck, CarouselSlidePlan


def _draw_slide_footer(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    theme: ResolvedTheme,
    source_label: str,
    slide_idx: int,
    total_slides: int,
) -> None:
    """Draw source attribution, ``SLIDE X/Y`` counter, and bottom gradient bar."""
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


def _render_photo_slide(
    slide: CarouselSlidePlan,
    total_slides: int,
    theme: ResolvedTheme,
    out_path: Path,
) -> Path:
    """Render a 1080x1350 slide with top photo zone, headline strip, and body."""
    img = Image.new("RGBA", (_POST_W, _POST_H), theme.rgba("bg_dark", 255))
    photo_h = 700 if slide.body else 740

    photo_path = Path(slide.photo_path) if slide.photo_path else None
    if photo_path is not None and photo_path.is_file():
        with Image.open(photo_path) as src:
            fitted = ImageOps.fit(
                src.convert("RGB"),
                (_POST_W, photo_h),
                method=Image.Resampling.LANCZOS,
            ).convert("RGBA")
        img.paste(fitted, (0, 0))
    else:
        ImageDraw.Draw(img).rectangle(
            [(0, 0), (_POST_W, photo_h)], fill=theme.rgba("bg_stat", 255)
        )

    draw = ImageDraw.Draw(img)
    draw.rectangle(
        [(0, photo_h), (_POST_W, _POST_H)], fill=theme.rgba("bg_lower_third", 255)
    )
    draw.rectangle(
        [(0, photo_h), (_POST_W, photo_h + 5)], fill=theme.rgba("accent_primary", 255)
    )
    _draw_brand_badge(draw, theme, 60, photo_h + 32, slide.kicker)

    hl_size = 46 if slide.body else 48
    hl_font = theme.font("headline", hl_size)
    max_hl_lines = 3 if slide.body else 4
    lines = _wrap_text(
        draw, slide.headline.upper(), hl_font, _POST_W - 140, max_lines=max_hl_lines
    )
    bar_rgb = theme.rgb("highlight_bar")
    fg_rgb = hex_to_rgb(
        best_contrast_text(
            theme.palette.highlight_bar,
            theme.palette.text_primary,
            theme.palette.text_on_light,
        )
    )
    cy = photo_h + 106
    strip_h = 64 if slide.body else 70
    for line in lines:
        lw = int(draw.textlength(line, font=hl_font)) + 32
        draw.rectangle([(60, cy), (60 + lw, cy + strip_h)], fill=(*bar_rgb, 255))
        draw.text(
            (76, cy + strip_h // 2),
            line,
            font=hl_font,
            fill=(*fg_rgb, 255),
            anchor="lm",
        )
        cy += strip_h + 12

    if slide.body:
        body_font = theme.font("body", 32)
        body_lines = _wrap_text(draw, slide.body, body_font, _POST_W - 120, max_lines=4)
        cy += 16
        for bline in body_lines:
            if cy > _POST_H - 120:
                break
            draw.text(
                (60, cy),
                bline,
                font=body_font,
                fill=theme.rgba("text_primary", 240),
                anchor="lt",
            )
            cy += 44

    _draw_slide_footer(
        img, draw, theme, slide.source_label, slide.slide_index, total_slides
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def _render_stat_slide(
    slide: CarouselSlidePlan,
    total_slides: int,
    theme: ResolvedTheme,
    out_path: Path,
) -> Path:
    """Render a 1080x1350 framed statistic slide for ``stat`` slides."""
    img = Image.new("RGBA", (_POST_W, _POST_H), theme.rgba("bg_stat", 255))
    draw = ImageDraw.Draw(img)
    pad = 64
    draw.rectangle(
        [(pad, 64), (_POST_W - pad, _POST_H - 110)],
        fill=theme.rgba("bg_stat", 255),
        outline=theme.rgba("accent_primary", 255),
        width=4,
    )
    _draw_brand_badge(draw, theme, pad + 36, 104, slide.kicker or "KEY FACT")

    raw_stat = (slide.stat_value or slide.headline or "KEY FACT").strip()
    stat_val = (
        format_stat_value_with_context(raw_stat, slide.stat_label)
        if slide.stat_value
        else raw_stat
    )
    val_font = theme.font("display", 112)
    vy = 320
    for vline in _wrap_text(
        draw, stat_val, val_font, (_POST_W - pad * 2) - 80, max_lines=2
    ):
        draw.text(
            (_POST_W // 2, vy),
            vline,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
            anchor="mt",
        )
        vy += 126

    lbl = (slide.stat_label or slide.headline or "").strip()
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

    note = (slide.stat_note or slide.body or "").strip()
    if note:
        note_font = theme.font("emphasis_italic", 30)
        for nline in _wrap_text(
            draw, note, note_font, (_POST_W - pad * 2) - 96, max_lines=3
        ):
            draw.text(
                (_POST_W // 2, vy + 40),
                nline,
                font=note_font,
                fill=theme.rgba("text_muted", 255),
                anchor="mt",
            )
            vy += 42

    _draw_slide_footer(
        img, draw, theme, slide.source_label, slide.slide_index, total_slides
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def _render_sources_slide(
    deck: CarouselDeck,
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
    for line in _wrap_text(
        draw, deck.source_name, src_font, _POST_W - 140, max_lines=2
    ):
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
    for line in _wrap_text(draw, deck.title, title_font, _POST_W - 160, max_lines=4):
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
        img,
        draw,
        theme,
        f"Source: {deck.source_name}",
        total_slides,
        total_slides,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def render_carousel_deck(
    deck: CarouselDeck,
    post_dir: Path,
    cfg: AppConfig,
    *,
    theme: Optional[ResolvedTheme] = None,
) -> StoryPostExport:
    """Render all 4:5 PNG slides plus clean IG ``caption.txt`` for one deck."""
    active_theme = theme or _resolve_active_theme(cfg)
    post_dir.mkdir(parents=True, exist_ok=True)
    total_slides = len(deck.slides) + 1
    slide_paths: list[str] = []

    for slide in deck.slides:
        if slide.slide_type == "cover":
            out_slide = post_dir / "slide_01_cover.png"
        else:
            out_slide = post_dir / f"slide_{slide.slide_index:02d}.png"
        if slide.slide_type == "stat":
            _render_stat_slide(slide, total_slides, active_theme, out_slide)
        else:
            _render_photo_slide(slide, total_slides, active_theme, out_slide)
        slide_paths.append(str(out_slide))

    sources_path = _render_sources_slide(
        deck,
        total_slides,
        active_theme,
        cfg.project_root,
        post_dir / f"slide_{total_slides:02d}_sources.png",
    )
    slide_paths.append(str(sources_path))

    summary_lines = (
        [deck.caption_summary]
        if deck.caption_summary
        else [s.body or s.headline for s in deck.slides[1:]]
    )
    cap_txt = write_plain_story_caption(
        post_dir / "caption.txt",
        title=deck.title,
        summary_lines=summary_lines,
        source_name=deck.source_name,
        category=deck.category,
        format_label="carousel",
    )
    return StoryPostExport(
        story_id=deck.story_id,
        title=deck.title,
        output_dir=str(post_dir),
        slide_paths=slide_paths,
        caption_text_path=str(cap_txt),
    )
