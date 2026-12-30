"""Per-story social media exporters: Instagram Reels / YouTube Shorts & IG Carousels.

Reuses already-synthesized ``audio/beat_*.wav`` (zero extra Gemini TTS calls)
and resolved stock visuals from ``output/YYYY-MM-DD/manifest.json`` to emit:
  - ``social/shorts/<idx>_<story_id>/final.mp4`` (``1080x1920`` ``mews_9x16``, <= 60s)
  - ``social/posts/<idx>_<story_id>/slide_*.png`` (``1080x1350`` 4:5 carousel PNGs)
  - ``social/social_export.json`` summary manifest
"""

from __future__ import annotations

import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable, Optional

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from src.assembler import assemble_episode
from src.cards import (
    _draw_brand_badge,
    _resolve_active_theme,
    _wrap_text,
    ensure_logo_badge,
    format_stat_value_with_context,
    render_beat_card,
)
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    BeatTiming,
    CardSpec,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VideoEncoder,
    VisualAsset,
    VisualsManifest,
)
from src.scriptwriter import require_approved_script
from src.video_review import require_video_review_signoff
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)
from src.tts import (
    BeatAudioTiming,
    SpeechWindow,
    TtsTimingsReport,
    concat_beat_wavs,
    measure_wav_duration,
    read_wav_pcm,
    write_wav_pcm,
)

_POST_W = 1080
_POST_H = 1350
# Leave 1s safety margin under the 60s YouTube Shorts limit for AAC padding.
_SHORTS_MAX_SEC = 59.0
_SHORTS_LEAD_DELAY_SEC = 0.5
_SHORTS_OUTRO_SEC = 1.8


class StoryShortExport(BaseModel):
    """Exported 9:16 Reels/Shorts bundle for a single episode story."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    output_dir: str
    video_path: str
    captions_path: str
    caption_text_path: str
    duration_sec: float = Field(gt=0.0)


class StoryPostExport(BaseModel):
    """Exported 1080x1350 (4:5) Instagram carousel slides for a single story."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    output_dir: str
    slide_paths: list[str] = Field(min_length=1)
    caption_text_path: str


class SocialExportReport(BaseModel):
    """Aggregated social export manifest written to ``social/social_export.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    social_dir: str
    shorts: list[StoryShortExport] = Field(default_factory=list)
    posts: list[StoryPostExport] = Field(default_factory=list)


def extract_story_groups(
    script: EpisodeScript,
) -> list[tuple[StorySourceRef, list[ScriptBeat]]]:
    """Group non-intro/outro beats by ``story_id`` preserving episode order."""
    refs = {ref.story_id: ref for ref in script.stories_used}
    grouped: dict[str, list[ScriptBeat]] = {}
    order: list[str] = []

    for beat in script.beats:
        if not beat.story_id or beat.section in {"intro", "outro"}:
            continue
        if beat.story_id not in grouped:
            grouped[beat.story_id] = []
            order.append(beat.story_id)
        grouped[beat.story_id].append(beat)

    pairs: list[tuple[StorySourceRef, list[ScriptBeat]]] = []
    for sid in order:
        beats = grouped[sid]
        ref = refs.get(sid)
        if ref is None:
            first = beats[0]
            url_val = first.source_url or "https://example.com"
            ref = StorySourceRef(
                story_id=sid,
                title=first.chapter_title or first.on_screen_text,
                source_name=first.on_screen_source.replace("Source:", "").strip()
                or "NAFO",
                url=url_val,  # type: ignore[arg-type]
            )
        pairs.append((ref, beats))
    return pairs


def _write_story_caption(
    path: Path,
    ref: StorySourceRef,
    beats: list[ScriptBeat],
    *,
    format_label: str,
) -> Path:
    """Write a source-attributed social caption file with up to 4 key bullets."""
    points = []
    for beat in beats:
        txt = (beat.on_screen_text or "").strip()
        if txt and txt not in points:
            points.append(txt)
    bullets = "\n".join(f"• {pt}" for pt in points[:4])
    lines = [
        f"{ref.title}",
        "",
        bullets,
        "",
        f"Source ({ref.source_name}): {ref.url}",
        "",
        f"#NAFO #NewsAndFactsOnly #IndiaNews #{format_label}",
    ]
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    return path


def _select_beats_for_shorts_cap(
    beats: list[ScriptBeat],
    timing_by_id: dict[str, BeatTiming],
    gap_between_beats: float,
    *,
    reserve_sec: float = 0.0,
) -> list[ScriptBeat]:
    """Keep story beats within the 60-second YouTube Shorts cap."""
    budget = max(5.0, _SHORTS_MAX_SEC - max(0.0, reserve_sec))
    selected: list[ScriptBeat] = []
    total = 0.0
    for idx, beat in enumerate(beats):
        bt = timing_by_id.get(beat.beat_id)
        if bt is None:
            continue
        extra = bt.duration_sec + (gap_between_beats if idx > 0 else 0.0)
        # Always keep at least the first beat even if a single clip exceeds budget.
        if selected and total + extra > budget:
            break
        selected.append(beat)
        total += extra
    return selected


def _prepend_silence_to_wav(src_wav: Path, dst_wav: Path, delay_sec: float) -> float:
    """Copy ``src_wav`` to ``dst_wav`` with ``delay_sec`` of leading silence."""
    samples, sample_rate, _ = read_wav_pcm(src_wav)
    pad_count = max(0, int(round(delay_sec * sample_rate)))
    padded = array("h", [0] * pad_count)
    padded.extend(samples)
    write_wav_pcm(dst_wav, padded, sample_rate)
    return measure_wav_duration(dst_wav)


def _write_silence_wav(
    dst_wav: Path, duration_sec: float, sample_rate: int = 24000
) -> float:
    """Write a silent mono 16-bit PCM WAV of ``duration_sec`` seconds."""
    count = max(1, int(round(duration_sec * sample_rate)))
    write_wav_pcm(dst_wav, array("h", [0] * count), sample_rate)
    return measure_wav_duration(dst_wav)


def _build_shorts_outro_beat(cfg: AppConfig) -> ScriptBeat:
    """Create the channel-branded outro end-card beat for a Short."""
    channel = cfg.channel.channel
    sub = "Subscribe for Daily Verified Briefings"
    source_lbl = f"{channel.brand_badge} | {channel.name}"
    narration = (
        f"Verified news ke liye {channel.brand_badge} ko subscribe karein."
        if cfg.channel.audio.language_mode == "hinglish_audio_en_text"
        else f"Subscribe to {channel.name} for daily verified briefings."
    )
    return ScriptBeat(
        beat_id="beat_outro",
        section="outro",
        chapter_title=channel.name,
        category=channel.brand_badge,
        narration=narration,
        tts_text=narration,
        caption_text=narration,
        on_screen_headline=sub,
        visual_type="chapter_card",
        card=CardSpec(headline=sub, source_label=source_lbl),
        on_screen_source=source_lbl,
        motion="static",
    )


def export_story_short(
    story_idx: int,
    ref: StorySourceRef,
    story_beats: list[ScriptBeat],
    parent_script: EpisodeScript,
    parent_manifest: EpisodeManifest,
    parent_timings: Optional[TtsTimingsReport],
    cfg: AppConfig,
    social_dir: Path,
    *,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    assemble_fn: Callable[..., tuple[EpisodeManifest, Path, Path]] = assemble_episode,
) -> StoryShortExport:
    """Export one ``1080x1920`` ``mews_9x16`` MP4 clip for a single story."""
    timing_by_id = {b.beat_id: b for b in parent_manifest.beats}
    reserve_sec = (
        _SHORTS_LEAD_DELAY_SEC
        + _SHORTS_OUTRO_SEC
        + cfg.channel.audio.gap_between_stories_sec
    )
    capped_beats = _select_beats_for_shorts_cap(
        story_beats,
        timing_by_id,
        cfg.channel.audio.gap_between_beats_sec,
        reserve_sec=reserve_sec,
    )
    if not capped_beats:
        raise ValueError(f"No timed beats available for story {ref.story_id!r}")

    story_dir = social_dir / "shorts" / f"{story_idx:02d}_{ref.story_id}"
    audio_dir = story_dir / "audio"
    visuals_dir = story_dir / "visuals"
    audio_dir.mkdir(parents=True, exist_ok=True)
    visuals_dir.mkdir(parents=True, exist_ok=True)

    outro_beat = _build_shorts_outro_beat(cfg)
    short_beats = [*capped_beats, outro_beat]

    story_script = EpisodeScript(
        run_date=parent_script.run_date,
        # Caller already enforced parent script approval (or allow_unapproved).
        approved=True,
        style_preset="mews_9x16",
        language_mode=parent_script.language_mode,
        voice=parent_script.voice,
        episode_title=ref.title,
        stories_used=[ref],
        beats=short_beats,
    )
    story_script_path = story_dir / "script.json"
    story_script_path.write_text(
        story_script.model_dump_json(indent=2), encoding="utf-8"
    )

    story_manifest_beats: list[BeatTiming] = []
    beat_wav_pairs: list[tuple[ScriptBeat, Path]] = []
    shifted_first_dur: Optional[float] = None
    sample_rate = 24000

    for idx, beat in enumerate(capped_beats):
        parent_bt = timing_by_id[beat.beat_id]
        src_wav = Path(parent_bt.audio_path)
        if idx == 0:
            # Prepend brief lead-in silence so frame 1 renders before narration starts.
            wav_path = audio_dir / f"{beat.beat_id}.wav"
            beat_dur = _prepend_silence_to_wav(
                src_wav, wav_path, _SHORTS_LEAD_DELAY_SEC
            )
            _, sample_rate, _ = read_wav_pcm(wav_path)
            shifted_first_dur = beat_dur
        else:
            wav_path = src_wav
            beat_dur = parent_bt.duration_sec
        beat_wav_pairs.append((beat, wav_path))

        visual = parent_bt.visual_asset.model_copy(deep=True)
        if visual.provider == "local_card" or beat.visual_type != "stock_photo":
            # Re-render cards natively at 9:16 instead of cropping 16:9 episode cards.
            card_path = visuals_dir / f"{beat.beat_id}.png"
            w, h = render_beat_card(beat, "mews_9x16", card_path, cfg)
            visual.local_path = str(card_path)
            visual.provider = "local_card"
            visual.license = "Original Branded Card"
            visual.source_url = "local"
            visual.width = w
            visual.height = h
        story_manifest_beats.append(
            BeatTiming(
                beat_id=beat.beat_id,
                audio_path=str(wav_path),
                duration_sec=beat_dur,
                tts_model=parent_bt.tts_model,
                visual_asset=visual,
            )
        )

    outro_wav = audio_dir / f"{outro_beat.beat_id}.wav"
    outro_dur = _write_silence_wav(outro_wav, _SHORTS_OUTRO_SEC, sample_rate)
    outro_card = visuals_dir / f"{outro_beat.beat_id}.png"
    outro_w, outro_h = render_beat_card(outro_beat, "mews_9x16", outro_card, cfg)
    outro_visual = VisualAsset(
        beat_id=outro_beat.beat_id,
        local_path=str(outro_card),
        provider="local_card",
        license="Original Branded Card",
        source_url="local",
        width=outro_w,
        height=outro_h,
    )
    beat_wav_pairs.append((outro_beat, outro_wav))
    story_manifest_beats.append(
        BeatTiming(
            beat_id=outro_beat.beat_id,
            audio_path=str(outro_wav),
            duration_sec=outro_dur,
            tts_model=None,
            visual_asset=outro_visual,
        )
    )

    narration_wav = audio_dir / "narration_full.wav"
    total_dur = concat_beat_wavs(
        beat_wav_pairs,
        narration_wav,
        gap_between_beats_sec=cfg.channel.audio.gap_between_beats_sec,
        gap_between_stories_sec=cfg.channel.audio.gap_between_stories_sec,
    )

    if parent_timings is not None:
        pt_by_id = {b.beat_id: b for b in parent_timings.beats}
        sub_timings: list[BeatAudioTiming] = []
        for idx, beat in enumerate(capped_beats):
            pt = pt_by_id.get(beat.beat_id)
            if pt is None:
                break
            if idx == 0 and shifted_first_dur is not None:
                # Offset speech windows by lead silence so karaoke/caption sync matches.
                shifted_windows = [
                    SpeechWindow(
                        start_sec=round(w.start_sec + _SHORTS_LEAD_DELAY_SEC, 4),
                        end_sec=round(w.end_sec + _SHORTS_LEAD_DELAY_SEC, 4),
                        rms=w.rms,
                    )
                    for w in pt.speech_windows
                ]
                sub_timings.append(
                    pt.model_copy(
                        update={
                            "audio_path": str(audio_dir / f"{beat.beat_id}.wav"),
                            "duration_sec": shifted_first_dur,
                            "speech_windows": shifted_windows,
                        }
                    )
                )
            else:
                sub_timings.append(pt)
        if len(sub_timings) == len(capped_beats):
            sub_timings.append(
                BeatAudioTiming(
                    beat_id=outro_beat.beat_id,
                    story_id=None,
                    audio_path=str(outro_wav),
                    duration_sec=outro_dur,
                    sample_rate=sample_rate,
                    channels=1,
                    tts_model="silence",
                    speech_windows=[],
                )
            )
            report = TtsTimingsReport(
                run_date=parent_script.run_date,
                voice_id=parent_timings.voice_id,
                language_mode=parent_script.language_mode,
                tts_strategy=parent_timings.tts_strategy,
                total_duration_sec=total_dur,
                full_audio_path=str(narration_wav),
                beats=sub_timings,
            )
            (audio_dir / "timings.json").write_text(
                report.model_dump_json(indent=2), encoding="utf-8"
            )

    visuals_manifest = VisualsManifest(
        run_date=parent_script.run_date,
        style_preset="mews_9x16",
        assets=[b.visual_asset for b in story_manifest_beats],
    )
    (visuals_dir / "visuals.json").write_text(
        visuals_manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    story_manifest = EpisodeManifest(
        run_date=parent_script.run_date,
        style_preset="mews_9x16",
        language_mode=parent_script.language_mode,
        voice_id=parent_manifest.voice_id,
        tts_strategy=parent_manifest.tts_strategy,
        encoder=preferred_encoder,
        total_duration_sec=total_dur,
        beats=story_manifest_beats,
    )
    (story_dir / "manifest.json").write_text(
        story_manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    final_manifest, final_mp4, srt_path = assemble_fn(
        story_script_path,
        cfg,
        output_dir=story_dir,
        music_path=music_path,
        preferred_encoder=preferred_encoder,
        allow_unapproved=True,
    )
    cap_txt = _write_story_caption(
        story_dir / "caption.txt",
        ref,
        capped_beats,
        format_label="Shorts #Reels",
    )
    return StoryShortExport(
        story_id=ref.story_id,
        title=ref.title,
        output_dir=str(story_dir),
        video_path=str(final_mp4),
        captions_path=str(srt_path),
        caption_text_path=str(cap_txt),
        duration_sec=final_manifest.total_duration_sec,
    )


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


DEFAULT_SOCIAL_EXPORT_WORKERS = 2


def _parse_story_ids(raw_values: Optional[Iterable[str]]) -> Optional[list[str]]:
    """Flatten repeatable/comma-separated ``--story-ids`` values preserving order."""
    if raw_values is None:
        return None
    ids: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        for part in str(raw).split(","):
            sid = part.strip()
            if sid and sid not in seen:
                seen.add(sid)
                ids.append(sid)
    if not ids:
        raise ValueError("story_ids must contain at least one non-empty story ID")
    return ids


def _merge_social_report(
    report_path: Path,
    run_date: date,
    order_by_id: dict[str, int],
    new_shorts: list[StoryShortExport],
    new_posts: list[StoryPostExport],
) -> tuple[list[StoryShortExport], list[StoryPostExport]]:
    """Merge partial story exports into an existing ``social_export.json`` report."""
    shorts_by_id: dict[str, StoryShortExport] = {}
    posts_by_id: dict[str, StoryPostExport] = {}
    if report_path.is_file():
        existing = SocialExportReport.model_validate_json(
            report_path.read_text(encoding="utf-8")
        )
        if existing.run_date == run_date:
            shorts_by_id = {s.story_id: s for s in existing.shorts}
            posts_by_id = {p.story_id: p for p in existing.posts}
    for s in new_shorts:
        shorts_by_id[s.story_id] = s
    for p in new_posts:
        posts_by_id[p.story_id] = p

    def _rank(sid: str) -> int:
        return order_by_id.get(sid, 10_000)

    merged_shorts = sorted(shorts_by_id.values(), key=lambda x: _rank(x.story_id))
    merged_posts = sorted(posts_by_id.values(), key=lambda x: _rank(x.story_id))
    return merged_shorts, merged_posts


def export_episode_social(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    include_shorts: bool = True,
    include_posts: bool = True,
    story_ids: Optional[Iterable[str]] = None,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    allow_unapproved: bool = False,
    allow_unreviewed: bool = False,
    max_workers: int = DEFAULT_SOCIAL_EXPORT_WORKERS,
    assemble_fn: Callable[..., tuple[EpisodeManifest, Path, Path]] = assemble_episode,
) -> tuple[SocialExportReport, Path]:
    """Export per-story Reels/Shorts MP4s and 4:5 Instagram carousels for an episode."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    ep_dir = output_dir or script_path.parent
    if not allow_unapproved and not allow_unreviewed:
        require_video_review_signoff(ep_dir, require_qa_report=True)
    manifest_path = ep_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Episode manifest not found: {manifest_path}")
    manifest = EpisodeManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )

    timings_path = ep_dir / "audio" / "timings.json"
    timings_report = (
        TtsTimingsReport.model_validate_json(timings_path.read_text(encoding="utf-8"))
        if timings_path.is_file()
        else None
    )

    social_dir = ep_dir / "social"
    social_dir.mkdir(parents=True, exist_ok=True)
    theme = _resolve_active_theme(cfg)
    story_groups = extract_story_groups(script)
    selected_ids = _parse_story_ids(story_ids)
    order_by_id = {ref.story_id: idx for idx, (ref, _) in enumerate(story_groups, 1)}
    if selected_ids is not None:
        unknown = [sid for sid in selected_ids if sid not in order_by_id]
        if unknown:
            raise ValueError(
                f"Unknown story_id(s) for social export: {', '.join(unknown)}"
            )
        selected_set = set(selected_ids)
        indexed_groups = [
            (idx, group)
            for idx, group in enumerate(story_groups, start=1)
            if group[0].story_id in selected_set
        ]
    else:
        indexed_groups = list(enumerate(story_groups, start=1))

    def _export_one_story(
        item: tuple[int, tuple[StorySourceRef, list[ScriptBeat]]],
    ) -> tuple[Optional[StoryShortExport], Optional[StoryPostExport]]:
        idx, (ref, beats) = item
        short_out: Optional[StoryShortExport] = None
        post_out: Optional[StoryPostExport] = None
        if include_shorts:
            short_out = export_story_short(
                idx,
                ref,
                beats,
                script,
                manifest,
                timings_report,
                cfg,
                social_dir,
                music_path=music_path,
                preferred_encoder=preferred_encoder,
                assemble_fn=assemble_fn,
            )
        if include_posts:
            post_out = export_story_carousel(
                idx,
                ref,
                beats,
                manifest,
                cfg,
                social_dir,
                theme=theme,
            )
        return short_out, post_out

    workers = max(1, min(max_workers, len(indexed_groups))) if indexed_groups else 1
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pair_results = list(pool.map(_export_one_story, indexed_groups))
    else:
        pair_results = [_export_one_story(item) for item in indexed_groups]

    shorts = [s for s, _ in pair_results if s is not None]
    posts = [p for _, p in pair_results if p is not None]

    report_path = social_dir / "social_export.json"
    if selected_ids is not None:
        shorts, posts = _merge_social_report(
            report_path, script.run_date, order_by_id, shorts, posts
        )

    report = SocialExportReport(
        run_date=script.run_date,
        social_dir=str(social_dir),
        shorts=shorts,
        posts=posts,
    )
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report, report_path


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for per-story Reels/Shorts & Instagram carousel export."""
    parser = argparse.ArgumentParser(
        description="TubeProject: Per-story Reels/Shorts & Instagram carousel exporter"
    )
    parser.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    parser.add_argument("--shorts-only", action="store_true")
    parser.add_argument("--posts-only", action="store_true")
    parser.add_argument(
        "--encoder",
        choices=("h264_amf", "libx264", "h264_nvenc", "h264_qsv"),
        default="h264_amf",
    )
    parser.add_argument("--music", default=None)
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_SOCIAL_EXPORT_WORKERS,
        help="Concurrent worker threads for per-story exports (default 2)",
    )
    parser.add_argument(
        "--story-ids",
        action="append",
        default=None,
        help="Optional story_id(s) to re-export (comma-separated or repeatable)",
    )
    parser.add_argument("--allow-unapproved", action="store_true")
    parser.add_argument(
        "--allow-unreviewed",
        action="store_true",
        help="Skip qa_report.json and video_review.json gate (dev testing only)",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    ep_dir = cfg.project_root / "output" / run_date.isoformat()
    report, report_path = export_episode_social(
        ep_dir / "script.json",
        cfg,
        output_dir=ep_dir,
        include_shorts=not args.posts_only,
        include_posts=not args.shorts_only,
        story_ids=args.story_ids,
        music_path=Path(args.music) if args.music else None,
        preferred_encoder=args.encoder,  # type: ignore[arg-type]
        allow_unapproved=args.allow_unapproved,
        allow_unreviewed=args.allow_unreviewed,
        max_workers=args.workers,
    )
    print(
        f"[social] exported {len(report.shorts)} shorts, "
        f"{len(report.posts)} carousels -> {report_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
