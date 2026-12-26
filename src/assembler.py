"""Stage 5 (Tasks 5.1 & 5.2): ffmpeg-native GPU assembler, animations & audio mix.

Builds per-chapter video segments using native C-level ``ffmpeg`` filters
(``zoompan`` / ``crop`` Ken Burns motion, ``xfade`` transitions, slide-in
lower-third overlays, and animated stat accent ramps), encodes with ``h264_amf``
(automatic ``libx264`` fallback), concatenates chapters via fast ``-c copy``,
mixes optional background music ducked ``-22 dB`` under speech with ``-14 LUFS``
``loudnorm``, exports ``captions.srt``, and outputs ``output/YYYY-MM-DD/final.mp4``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import imageio_ffmpeg
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from src.cards import (
    _draw_brand_badge,
    _draw_highlight_strips,
    _resolve_active_theme,
    _wrap_text,
    format_stat_value_with_context,
    load_template_spec,
)
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StylePreset,
    VideoEncoder,
    VisualsManifest,
)
from src.scriptwriter import require_approved_script
from src.theme import (
    ResolvedTheme,
    _draw_horizontal_gradient,
    best_contrast_text,
    hex_to_rgb,
)
from src.tts import (
    BeatAudioTiming,
    TtsTimingsReport,
    concat_beat_wavs,
    probe_audio_duration,
)

_AUDIO_EXTS: tuple[str, ...] = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")
_WHITESPACE_RE = re.compile(r"\s+")


class BeatSlot(BaseModel):
    """Exact timeline window for a beat in the assembled episode."""

    model_config = ConfigDict(extra="forbid")

    beat_index: int = Field(ge=0)
    beat: ScriptBeat
    timing: BeatTiming
    start_sec: float = Field(ge=0.0)
    speech_end_sec: float = Field(gt=0.0)
    slot_duration_sec: float = Field(gt=0.0)


@lru_cache(maxsize=4)
def select_video_encoder(preferred: VideoEncoder = "h264_amf") -> VideoEncoder:
    """Probe hardware encoder availability and fall back cleanly to ``libx264``."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    # Probe hardware encoders once via a tiny 2-frame lavfi render, cached per process.
    if preferred != "libx264":
        probe = subprocess.run(
            [
                ffmpeg_exe,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=640x360:d=0.1",
                "-frames:v",
                "2",
                "-c:v",
                preferred,
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            return preferred
    return "libx264"


def _format_srt_timestamp(seconds: float) -> str:
    """Format seconds into ``HH:MM:SS,mmm`` SRT timestamp."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_beat_slots(
    script: EpisodeScript,
    manifest: EpisodeManifest,
    cfg: AppConfig,
) -> list[BeatSlot]:
    """Compute exact start/end timeline slots matching ``concat_beat_wavs`` gaps."""
    beat_by_id = {b.beat_id: b for b in script.beats}
    timing_by_id = {t.beat_id: t for t in manifest.beats}
    gap_beat = cfg.channel.audio.gap_between_beats_sec
    gap_story = cfg.channel.audio.gap_between_stories_sec

    slots: list[BeatSlot] = []
    cursor = 0.0
    ordered_beats = [b for b in script.beats if b.beat_id in timing_by_id]
    for idx, beat in enumerate(ordered_beats):
        timing = timing_by_id[beat.beat_id]
        trailing_gap = 0.0
        if idx < len(ordered_beats) - 1:
            next_beat = ordered_beats[idx + 1]
            is_new_story = next_beat.story_id != beat.story_id
            trailing_gap = gap_story if is_new_story else gap_beat
        speech_end = cursor + timing.duration_sec
        slot_dur = timing.duration_sec + trailing_gap
        slots.append(
            BeatSlot(
                beat_index=idx,
                beat=beat_by_id[beat.beat_id],
                timing=timing,
                start_sec=round(cursor, 4),
                speech_end_sec=round(speech_end, 4),
                slot_duration_sec=round(slot_dur, 4),
            )
        )
        cursor += slot_dur
    return slots


def _split_caption_cues(
    text: str, start_sec: float, end_sec: float, max_chars: int = 58
) -> list[tuple[float, float, str]]:
    """Split a beat caption into 1-2 balanced SRT cues proportionally by words."""
    cleaned = _WHITESPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return []
    words = cleaned.split(" ")
    if len(cleaned) <= max_chars or len(words) <= 4:
        return [(start_sec, end_sec, cleaned)]

    mid = len(words) // 2
    chunks = [" ".join(words[:mid]), " ".join(words[mid:])]
    total_chars = max(1, sum(len(c) for c in chunks))
    dur = max(0.2, end_sec - start_sec)
    t0 = start_sec
    cues: list[tuple[float, float, str]] = []
    for i, chunk in enumerate(chunks):
        frac = len(chunk) / total_chars
        t1 = end_sec if i == len(chunks) - 1 else round(t0 + dur * frac, 3)
        cues.append((t0, t1, chunk))
        t0 = t1
    return cues


def export_srt_captions(
    slots: list[BeatSlot],
    script: EpisodeScript,
    output_path: Path,
    *,
    timings_report: Optional[TtsTimingsReport] = None,
) -> Path:
    """Export synced ``captions.srt`` aligned to Stage 3 WAV durations."""
    windows_by_beat = (
        {b.beat_id: b.speech_windows for b in timings_report.beats}
        if timings_report is not None
        else {}
    )
    entries: list[str] = []
    cue_num = 1

    for slot in slots:
        beat = slot.beat
        if script.language_mode == "hinglish_audio_en_text":
            caption_text = (beat.on_screen_text or beat.narration).strip()
        else:
            caption_text = beat.narration.strip()

        win_list = windows_by_beat.get(beat.beat_id) or []
        if win_list:
            c_start = slot.start_sec + win_list[0].start_sec
            c_end = min(slot.speech_end_sec, slot.start_sec + win_list[-1].end_sec)
            if c_end <= c_start + 0.15:
                c_start, c_end = slot.start_sec, slot.speech_end_sec
        else:
            c_start, c_end = slot.start_sec, slot.speech_end_sec

        for t0, t1, text in _split_caption_cues(caption_text, c_start, c_end):
            entries.append(
                f"{cue_num}\n"
                f"{_format_srt_timestamp(t0)} --> {_format_srt_timestamp(t1)}\n"
                f"{text}\n"
            )
            cue_num += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(entries), encoding="utf-8")
    return output_path


def find_background_music(
    project_root: Path, explicit_music: Optional[Path] = None
) -> Optional[Path]:
    """Return an explicit music path or the first royalty-free track in assets/music."""
    if explicit_music is not None:
        return explicit_music if explicit_music.is_file() else None
    music_dir = project_root / "assets" / "music"
    if not music_dir.is_dir():
        return None
    tracks = sorted(
        p
        for p in music_dir.iterdir()
        if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
    )
    return tracks[0] if tracks else None


def mix_episode_audio(
    narration_wav: Path,
    output_wav: Path,
    cfg: AppConfig,
    *,
    music_path: Optional[Path] = None,
    target_duration_sec: Optional[float] = None,
) -> Path:
    """Mix narration with -22 dB ducked music bed and -14 LUFS loudnorm."""
    if not narration_wav.is_file():
        raise FileNotFoundError(f"Narration WAV not found: {narration_wav}")

    audio_cfg = cfg.channel.audio
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    dur = target_duration_sec or probe_audio_duration(narration_wav)

    # Leave -1.5 dBTP headroom before AAC encoding and cap peaks at -1.2 dB.
    tp_headroom = min(audio_cfg.true_peak_db, -1.5)
    limiter = "alimiter=limit=-1.2dB:attack=5:release=50:level=disabled"
    if music_path is not None and music_path.is_file():
        fc = (
            "[0:a]asplit=2[sp_key][sp_mix];"
            f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={audio_cfg.music_volume_db:.1f}dB[mus];"
            "[mus][sp_key]sidechaincompress=threshold=0.02:ratio=6:"
            "attack=40:release=350[ducked];"
            "[sp_mix][ducked]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I={audio_cfg.target_lufs:.1f}:"
            f"TP={tp_headroom:.1f}:LRA=7,aresample=44100,{limiter}[aout]"
        )
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(narration_wav),
            "-stream_loop",
            "-1",
            "-i",
            str(music_path),
            "-filter_complex",
            fc,
            "-map",
            "[aout]",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "44100",
            str(output_wav),
        ]
    else:
        af = (
            f"loudnorm=I={audio_cfg.target_lufs:.1f}:"
            f"TP={tp_headroom:.1f}:LRA=7,aresample=44100,{limiter}"
        )
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(narration_wav),
            "-af",
            af,
            "-c:a",
            "pcm_s16le",
            "-ar",
            "44100",
            str(output_wav),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"ffmpeg audio mix failed ({res.returncode}): {res.stderr[-400:]}"
        )
    return output_wav


def split_english_lines(text: str, *, max_words_per_chunk: int = 8) -> list[str]:
    """Split a beat's English translation into short one-line chunks."""
    cleaned = _WHITESPACE_RE.sub(" ", text or "").strip()
    if not cleaned:
        return []

    raw_clauses = [
        c.strip() for c in re.split(r"(?<=[.,;:?!—–])\s+", cleaned) if c.strip()
    ]
    merged: list[str] = []
    for clause in raw_clauses:
        words = clause.split(" ")
        if len(words) <= max_words_per_chunk:
            if (
                merged
                and len(merged[-1].split(" ")) + len(words) <= max_words_per_chunk
            ):
                merged[-1] = f"{merged[-1]} {clause}"
            elif merged and len(words) <= 2:
                merged[-1] = f"{merged[-1]} {clause}"
            else:
                merged.append(clause)
        else:
            # Split long clause evenly into chunks of <= max_words_per_chunk.
            n_parts = max(
                2, (len(words) + max_words_per_chunk - 1) // max_words_per_chunk
            )
            base_sz, rem = divmod(len(words), n_parts)
            pos = 0
            for part_i in range(n_parts):
                take = base_sz + (1 if part_i < rem else 0)
                merged.append(" ".join(words[pos : pos + take]))
                pos += take

    # Avoid splitting immediately between a number and its unit (e.g. "500 billion").
    _UNIT_WORDS = {
        "hundred",
        "thousand",
        "million",
        "billion",
        "trillion",
        "lakh",
        "lakhs",
        "crore",
        "crores",
        "percent",
        "dollar",
        "dollars",
        "rupee",
        "rupees",
        "gw",
        "mw",
        "km",
    }
    for i in range(len(merged) - 1):
        left_w = merged[i].split(" ")
        right_w = merged[i + 1].split(" ")
        if (
            left_w
            and right_w
            and (
                any(ch.isdigit() for ch in left_w[-1])
                or left_w[-1].lower().strip(",.;:") in _UNIT_WORDS
            )
            and right_w[0].lower().strip(",.;:") in _UNIT_WORDS
        ):
            left_w.append(right_w.pop(0))
            if right_w and right_w[0].lower().strip(",.;:") in _UNIT_WORDS:
                left_w.append(right_w.pop(0))
            merged[i] = " ".join(left_w)
            merged[i + 1] = " ".join(right_w)
    merged = [m for m in merged if m.strip()]

    # Avoid an orphaned 1-2 word tail chunk when it fits or can rebalance cleanly.
    if len(merged) >= 2 and len(merged[-1].split(" ")) <= 2:
        comb = f"{merged[-2]} {merged[-1]}".split(" ")
        if len(comb) <= max_words_per_chunk + 2:
            merged[-2:] = [" ".join(comb)]
        else:
            mid = len(comb) // 2
            merged[-2:] = [" ".join(comb[:mid]), " ".join(comb[mid:])]
    return merged


def split_english_timings(
    chunks: list[str], total_dur_sec: float
) -> list[tuple[str, float]]:
    """Allocate beat duration across chunks proportionally by word count."""
    if not chunks:
        return []
    if len(chunks) == 1:
        return [(chunks[0], round(max(0.05, total_dur_sec), 4))]

    weights = [max(1, len(c.split(" "))) for c in chunks]
    w_sum = sum(weights)
    timings: list[tuple[str, float]] = []
    used = 0.0
    for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
        if idx == len(chunks) - 1:
            dur = max(0.05, total_dur_sec - used)
        else:
            dur = max(0.25, round(total_dur_sec * (weight / w_sum), 4))
            used += dur
        timings.append((chunk, round(dur, 4)))
    return timings


def _draw_english_caption_strip(
    draw: ImageDraw.ImageDraw,
    text: str,
    theme: ResolvedTheme,
    *,
    x_left: int,
    x_right: int,
    y_top: int,
    y_bottom: int,
    font_size: int,
    step_idx: int = 0,
    step_total: int = 1,
    bg_alpha: int = 232,
) -> None:
    """Draw a high-contrast one-line English reading box with yellow accent bar."""
    cleaned = _WHITESPACE_RE.sub(" ", text or "").strip()
    if not cleaned:
        return
    box_w = max(120, x_right - x_left)
    pad_x = max(18, int(round(box_w * 0.028)))
    pad_y = max(14, int(round((y_bottom - y_top) * 0.12)))
    accent_w = 7
    inner_x = x_left + accent_w + pad_x
    max_text_w = max(80, x_right - inner_x - pad_x)

    f_size = font_size
    font = theme.font("body", f_size)
    max_lines = 5
    box_inner_h = max(60, (y_bottom - y_top) - pad_y * 2)
    lines = _wrap_text(draw, cleaned, font, max_text_w, max_lines=max_lines)
    line_h = int(f_size * 1.24)
    while (len(lines) * line_h > box_inner_h or len(lines) > 4) and f_size > 26:
        f_size -= 2
        font = theme.font("body", f_size)
        line_h = int(f_size * 1.24)
        lines = _wrap_text(draw, cleaned, font, max_text_w, max_lines=max_lines)

    dot_h = 18 if step_total > 1 else 0
    text_h = len(lines) * line_h
    needed_h = text_h + pad_y * 2 + (14 + dot_h if dot_h else 0)
    actual_h = min(max(76, needed_h), max(76, y_bottom - y_top))
    box_top = y_top + max(0, (y_bottom - y_top - actual_h) // 2)
    box_bottom = box_top + actual_h

    draw.rectangle(
        [(x_left, box_top), (x_right, box_bottom)],
        fill=theme.rgba("bg_stat", bg_alpha),
        outline=theme.rgba("accent_secondary", 160),
        width=2,
    )
    draw.rectangle(
        [(x_left, box_top), (x_left + accent_w, box_bottom)],
        fill=theme.rgba("accent_primary", 255),
    )

    ty = box_top + pad_y
    for line in lines:
        draw.text(
            (inner_x, ty),
            line,
            font=font,
            fill=theme.rgba("text_primary", 255),
        )
        ty += line_h

    if step_total > 1:
        dot_r = 6
        dot_gap = 20
        dot_y = box_bottom - pad_y - dot_r + 2
        dot_x = inner_x + dot_r
        for d_i in range(step_total):
            fill = (
                theme.rgba("accent_primary", 255)
                if d_i == step_idx
                else theme.rgba("text_primary", 90)
            )
            draw.ellipse(
                [(dot_x - dot_r, dot_y - dot_r), (dot_x + dot_r, dot_y + dot_r)],
                fill=fill,
            )
            dot_x += dot_gap


def _render_card_english_overlay(
    text: str,
    style_preset: StylePreset,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    step_idx: int = 0,
    step_total: int = 1,
) -> Path:
    """Render transparent RGBA English-line strip above the source bar on full cards."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    is_portrait = height > width
    if is_portrait or style_preset == "mews_9x16":
        sx = width / 1080.0
        sy = height / 1920.0
        _draw_english_caption_strip(
            draw,
            text,
            theme,
            x_left=int(round(80 * sx)),
            x_right=width - int(round(80 * sx)),
            y_top=int(round(1070 * sy)),
            y_bottom=int(round(1360 * sy)),
            font_size=max(28, int(round(44 * sy))),
            step_idx=step_idx,
            step_total=step_total,
            bg_alpha=245,
        )
    else:
        sx = width / 1920.0
        sy = height / 1080.0
        _draw_english_caption_strip(
            draw,
            text,
            theme,
            x_left=int(round(80 * sx)),
            x_right=width - int(round(80 * sx)),
            y_top=int(round(636 * sy)),
            y_bottom=int(round(846 * sy)),
            font_size=max(28, int(round(44 * sy))),
            step_idx=step_idx,
            step_total=step_total,
            bg_alpha=245,
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_lower_third_overlay(
    beat: ScriptBeat,
    style_preset: StylePreset,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    english_line: Optional[str] = None,
    step_idx: int = 0,
    step_total: int = 1,
    visual_zone_h: int = 920,
) -> Path:
    """Render transparent RGBA lower-third PNG for ``stock_photo`` beats."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if style_preset == "mews_9x16":
        scale = theme.typography.scale_9x16
        # Leave bottom 440px solid navy with no text so YT Shorts / IG Reels
        # channel name, caption, and video bar never cover any copy.
        panel_top = max(600, min(visual_zone_h, 1080))
        draw.rectangle(
            [(0, panel_top), (width, 1906)], fill=theme.rgba("bg_lower_third", 255)
        )
        draw.rectangle(
            [(0, panel_top), (width, panel_top + 4)],
            fill=theme.rgba("accent_primary", 255),
        )
        _draw_horizontal_gradient(
            img,
            (0, 1906, width, height),
            theme.rgb("gradient_start"),
            theme.rgb("gradient_mid"),
            theme.rgb("gradient_end"),
        )
        draw.rectangle(
            [(56, panel_top + 28), (196, panel_top + 80)],
            fill=theme.rgba("badge_bg", 255),
            outline=theme.rgba("badge_border", 255),
            width=3,
        )
        draw.text(
            (126, panel_top + 54),
            theme.brand.badge_text,
            font=theme.font("display", 30),
            fill=theme.rgba("accent_primary", 255),
            anchor="mm",
        )
        draw.text(
            (218, panel_top + 54),
            (beat.category or theme.brand.tagline).upper(),
            font=theme.font("mono", 22),
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )
        headline = (beat.on_screen_text or beat.chapter_title or "").strip().upper()
        hl_size = 44 if english_line else scale.headline
        hl_font = theme.font("headline", hl_size)
        lines = _wrap_text(
            draw, headline, hl_font, width - 140, max_lines=2 if english_line else 3
        )
        bar_rgb = theme.rgb("highlight_bar")
        fg_rgb = hex_to_rgb(
            best_contrast_text(
                theme.palette.highlight_bar,
                theme.palette.text_primary,
                theme.palette.text_on_light,
            )
        )
        cy = panel_top + (102 if english_line else 114)
        strip_h = 56 if english_line else 72
        strip_step = 64 if english_line else 84
        for line in lines:
            lw = int(draw.textlength(line, font=hl_font)) + 28
            draw.rectangle([(56, cy), (56 + lw, cy + strip_h)], fill=(*bar_rgb, 255))
            draw.text(
                (70, cy + strip_h // 2),
                line,
                font=hl_font,
                fill=(*fg_rgb, 255),
                anchor="lm",
            )
            cy += strip_step
        if english_line:
            _draw_english_caption_strip(
                draw,
                english_line,
                theme,
                x_left=56,
                x_right=width - 56,
                y_top=max(cy + 16, panel_top + 240),
                y_bottom=1416,
                font_size=40,
                step_idx=step_idx,
                step_total=step_total,
                bg_alpha=245,
            )
        draw.text(
            (56, 1442),
            beat.on_screen_source.upper(),
            font=theme.font("mono", scale.source_tag),
            fill=theme.rgba("text_muted", 255),
        )
    else:
        scale = theme.typography.scale_16x9
        # Lift 16:9 lower-third text above YouTube's bottom player bar (~130px).
        draw.rectangle([(0, 796), (width, 1068)], fill=theme.palette.lower_third_rgba)
        draw.rectangle([(0, 796), (width, 800)], fill=theme.rgba("accent_primary", 240))
        _draw_horizontal_gradient(
            img,
            (0, 1068, width, height),
            theme.rgb("gradient_start"),
            theme.rgb("gradient_mid"),
            theme.rgb("gradient_end"),
        )
        draw.rectangle(
            [(64, 818), (204, 868)],
            fill=theme.rgba("badge_bg", 255),
            outline=theme.rgba("badge_border", 255),
            width=3,
        )
        draw.text(
            (134, 843),
            theme.brand.badge_text,
            font=theme.font("display", 30),
            fill=theme.rgba("accent_primary", 255),
            anchor="mm",
        )
        if beat.category and beat.chapter_title:
            kicker = f"{beat.category.upper()} · {beat.chapter_title.upper()}"
        else:
            raw_kicker = beat.category or beat.chapter_title or "VERIFIED BRIEFING"
            kicker = raw_kicker.upper()
        draw.text(
            (226, 843),
            kicker,
            font=theme.font("mono", 22),
            fill=theme.rgba("accent_primary", 255),
            anchor="lm",
        )
        headline = (beat.on_screen_text or beat.chapter_title or "").strip()
        hl_font = theme.font("headline", scale.headline - 4)
        lines = _wrap_text(draw, headline, hl_font, width - 170, max_lines=1)
        if lines:
            bar_rgb = theme.rgb("highlight_bar")
            fg_rgb = hex_to_rgb(
                best_contrast_text(
                    theme.palette.highlight_bar,
                    theme.palette.text_primary,
                    theme.palette.text_on_light,
                )
            )
            box_w = int(draw.textlength(lines[0], font=hl_font)) + 34
            draw.rectangle([(64, 880), (64 + box_w, 950)], fill=(*bar_rgb, 255))
            draw.text(
                (81, 915),
                lines[0],
                font=hl_font,
                fill=(*fg_rgb, 255),
                anchor="lm",
            )
        draw.text(
            (width - 64, 843),
            beat.on_screen_source.upper(),
            font=theme.font("mono", scale.source_tag),
            fill=theme.rgba("text_muted", 255),
            anchor="rm",
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_split_left_overlay(
    beat: ScriptBeat,
    width: int,
    height: int,
    theme: ResolvedTheme,
    output_path: Path,
    *,
    english_line: Optional[str] = None,
    step_idx: int = 0,
    step_total: int = 1,
) -> Path:
    """Render 16:9 50/50 split RGBA overlay: text on left half, transparent right."""
    sx = width / 1920.0
    sy = height / 1080.0
    half_w = width // 2
    bar_h = max(8, int(round(12 * sy)))
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    is_stat = beat.visual_type == "stat_card" or bool(beat.stat_value)
    bg_token = "bg_stat" if is_stat else "bg_dark"
    draw.rectangle([(0, 0), (half_w, height - bar_h)], fill=theme.rgba(bg_token, 255))
    div_w = max(2, int(round(4 * sx)))
    draw.rectangle(
        [(half_w - div_w, 0), (half_w, height - bar_h)],
        fill=theme.rgba("accent_primary", 255),
    )

    pad = max(36, int(round(72 * sx)))
    max_text_w = half_w - pad * 2 - 12
    badge_y = max(32, int(round(60 * sy)))
    badge_h = max(34, int(round(52 * sy)))
    _draw_brand_badge(
        draw,
        theme,
        pad,
        badge_y,
        (beat.category or "NEWS").upper(),
        badge_h=badge_h,
    )

    # High-contrast white source strip anchored above bottom accent bar.
    src_font_size = max(18, int(round(30 * sy)))
    src_font = theme.font("headline", src_font_size)
    src_pad_v = max(10, int(round(16 * sy)))
    src_pad_h = max(14, int(round(22 * sx)))
    src_box_h = (
        draw.textbbox((0, 0), "Ag", font=src_font)[3]
        - draw.textbbox((0, 0), "Ag", font=src_font)[1]
    ) + src_pad_v * 2
    # Keep source strip above YouTube's bottom player progress bar (~136px).
    src_bottom = height - bar_h - max(72, int(round(124 * sy)))
    src_top = src_bottom - src_box_h
    draw.rectangle(
        [(pad, src_top), (half_w - pad - div_w, src_bottom)],
        fill=theme.rgba("highlight_bar", 255),
    )
    draw.text(
        (pad + src_pad_h, src_top + src_box_h // 2),
        beat.on_screen_source.strip(),
        font=src_font,
        fill=theme.rgba("text_on_light", 255),
        anchor="lm",
    )

    avail_top = badge_y + badge_h + max(32, int(round(56 * sy)))
    avail_bottom = src_top - max(32, int(round(56 * sy)))
    avail_h = max(120, avail_bottom - avail_top)

    has_numeric_stat = bool(
        beat.stat_value and any(c.isdigit() for c in beat.stat_value)
    )
    if is_stat and has_numeric_stat and beat.stat_value:
        display_stat = format_stat_value_with_context(
            beat.stat_value, beat.stat_label
        ).upper()
        val_size = max(72, int(round(148 * sy)))
        val_font = theme.font("display", val_size)
        while (
            val_size > 56 and draw.textlength(display_stat, font=val_font) > max_text_w
        ):
            val_size -= 6
            val_font = theme.font("display", val_size)
        lbl_size = max(28, int(round(50 * sy)))
        lbl_font = theme.font("headline", lbl_size)
        lbl_lines = (
            _wrap_text(draw, beat.stat_label.strip(), lbl_font, max_text_w, max_lines=3)
            if beat.stat_label
            else []
        )
        note_text = (beat.stat_note or "").strip()
        note_size = max(22, int(round(34 * sy)))
        note_font = theme.font("body", note_size)
        note_lines = (
            _wrap_text(draw, note_text, note_font, max_text_w, max_lines=3)
            if note_text
            else []
        )
        block_h = (
            int(val_size * 1.12)
            + (len(lbl_lines) * int(lbl_size * 1.18) + 20 if lbl_lines else 0)
            + (len(note_lines) * int(note_size * 1.24) + 18 if note_lines else 0)
        )
        y_cursor = avail_top + max(0, (avail_h - block_h) // 2)
        draw.text(
            (pad, y_cursor),
            display_stat,
            font=val_font,
            fill=theme.rgba("accent_primary", 255),
        )
        y_cursor += int(val_size * 1.12) + (20 if lbl_lines else 0)
        for line in lbl_lines:
            draw.text(
                (pad, y_cursor),
                line,
                font=lbl_font,
                fill=theme.rgba("text_primary", 255),
            )
            y_cursor += int(lbl_size * 1.18)
        if note_lines:
            y_cursor += 18
            for line in note_lines:
                draw.text(
                    (pad, y_cursor),
                    line,
                    font=note_font,
                    fill=theme.rgba("text_muted", 255),
                )
                y_cursor += int(note_size * 1.24)
    else:
        hl_text = (beat.on_screen_text or beat.chapter_title or "").strip().upper()
        hl_size = max(28, int(round((42 if english_line else 58) * sy)))
        hl_font = theme.font("headline", hl_size)
        hl_lines = _wrap_text(
            draw, hl_text, hl_font, max_text_w - 28, max_lines=3 if english_line else 4
        )
        bar_rgb = theme.rgb("highlight_bar")
        fg_rgb = hex_to_rgb(
            best_contrast_text(
                theme.palette.highlight_bar,
                theme.palette.text_primary,
                theme.palette.text_on_light,
            )
        )
        hl_pad_y = max(6, int(round((9 if english_line else 12) * sy)))
        hl_gap = max(8, int(round((12 if english_line else 16) * sy)))
        sample_box = draw.textbbox((0, 0), "Ag", font=hl_font)
        hl_line_h = max(24, (sample_box[3] - sample_box[1]) + hl_pad_y * 2)
        hl_block_h = len(hl_lines) * (hl_line_h + hl_gap) - hl_gap if hl_lines else 0

        # Show one useful distinct fact from stat_note only (never repeat chapter).
        fact_text = "" if english_line else (beat.stat_note or "").strip()
        show_fact = bool(
            fact_text
            and fact_text.lower() != hl_text.lower()
            and fact_text.lower() != (beat.chapter_title or "").strip().lower()
        )
        fact_size = max(22, int(round(36 * sy)))
        fact_font = theme.font("body", fact_size)
        fact_lines = (
            _wrap_text(draw, fact_text, fact_font, max_text_w, max_lines=3)
            if show_fact
            else []
        )
        eng_reserve = max(210, int(round(340 * sy))) if english_line else 0
        fact_block_h = (
            (28 + len(fact_lines) * int(fact_size * 1.24)) if fact_lines else 0
        )
        y_cursor = avail_top + max(
            0, (avail_h - (hl_block_h + fact_block_h + eng_reserve)) // 2
        )
        y_cursor = _draw_highlight_strips(
            draw,
            hl_lines,
            pad,
            y_cursor,
            hl_font,
            bar_rgb,
            fg_rgb,
            pad_x=max(12, int(round(20 * sx))),
            pad_y=hl_pad_y,
            gap=hl_gap,
        )
        if english_line:
            eng_top = min(
                avail_bottom - eng_reserve + 10, y_cursor + max(28, int(round(42 * sy)))
            )
            _draw_english_caption_strip(
                draw,
                english_line,
                theme,
                x_left=pad,
                x_right=half_w - pad - div_w,
                y_top=eng_top,
                y_bottom=avail_bottom,
                font_size=max(24, int(round(38 * sy))),
                step_idx=step_idx,
                step_total=step_total,
                bg_alpha=245,
            )
        elif fact_lines:
            y_cursor += 16
            for line in fact_lines:
                draw.text(
                    (pad, y_cursor),
                    line,
                    font=fact_font,
                    fill=theme.rgba("text_primary", 235),
                )
                y_cursor += int(fact_size * 1.24)

    _draw_horizontal_gradient(
        img,
        (0, height - bar_h, width, height),
        theme.rgb("gradient_start"),
        theme.rgb("gradient_mid"),
        theme.rgb("gradient_end"),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def _render_stat_accent_bar(
    theme: ResolvedTheme, width: int, output_path: Path
) -> Path:
    """Create a crisp horizontal accent bar PNG for stat-card reveal animation."""
    bar_w = max(240, int(width * 0.56))
    bar = Image.new("RGBA", (bar_w, 8), theme.rgba("accent_primary", 255))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bar.save(output_path, format="PNG")
    return output_path


def group_slots_into_chapters(slots: list[BeatSlot]) -> list[list[BeatSlot]]:
    """Group ordered beat slots into chapter chunks for per-chapter rendering."""
    if not slots:
        return []
    chapters: list[list[BeatSlot]] = []
    current: list[BeatSlot] = [slots[0]]
    for slot in slots[1:]:
        prev = current[-1]
        same_story = (
            slot.beat.story_id is not None
            and slot.beat.story_id == prev.beat.story_id
            and prev.beat.section not in {"intro", "outro"}
            and slot.beat.section not in {"intro", "outro"}
        )
        if same_story:
            current.append(slot)
        else:
            chapters.append(current)
            current = [slot]
    chapters.append(current)
    return chapters


def _build_motion_filter(
    input_idx: int,
    out_label: str,
    motion: str,
    dur: float,
    fps: int,
    width: int,
    height: int,
    zone_h: int,
    zoom_max: float,
    *,
    zone_w: Optional[int] = None,
    pad_x: int = 0,
) -> str:
    """Build C-level ``ffmpeg`` Ken Burns / crop / static video filter for one beat."""
    frames = max(2, int(round(dur * fps)))
    zw = zone_w if zone_w is not None else width
    zh = zone_h
    is_zone = zw < width or zh < height
    up_w, up_h = int(zw * 1.12), int(zh * 1.12)
    z_step = max(0.02, zoom_max - 1.0)

    if motion == "zoom_in":
        # Upscale 2x before zoompan so ffmpeg integer crop stays smooth/jitter-free.
        base = (
            f"[{input_idx}:v]scale={zw * 2}:{zh * 2}:"
            f"force_original_aspect_ratio=increase,crop={zw * 2}:{zh * 2},"
            f"zoompan=z='min({zoom_max:.3f},1.0+{z_step:.3f}*on/{frames})':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={zw}x{zh}:fps={fps},setpts=PTS-STARTPTS"
        )
    elif motion == "zoom_out":
        base = (
            f"[{input_idx}:v]scale={zw * 2}:{zh * 2}:"
            f"force_original_aspect_ratio=increase,crop={zw * 2}:{zh * 2},"
            f"zoompan=z='max(1.0,{zoom_max:.3f}-{z_step:.3f}*on/{frames})':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={zw}x{zh}:fps={fps},setpts=PTS-STARTPTS"
        )
    elif motion in {"pan_left", "pan_right"}:
        x_expr = (
            f"(iw-ow)*min(1\\,t/{dur:.3f})"
            if motion == "pan_right"
            else f"(iw-ow)*(1-min(1\\,t/{dur:.3f}))"
        )
        base = (
            f"[{input_idx}:v]scale={up_w}:{up_h}:"
            f"force_original_aspect_ratio=increase,crop={up_w}:{up_h},"
            f"crop={zw}:{zh}:x='{x_expr}':y='(ih-oh)/2',"
            f"fps={fps},setpts=PTS-STARTPTS"
        )
    else:
        base = (
            f"[{input_idx}:v]scale={zw}:{zh}:"
            f"force_original_aspect_ratio=increase,crop={zw}:{zh},"
            f"fps={fps},setpts=PTS-STARTPTS"
        )

    if is_zone:
        return f"{base},pad={width}:{height}:{pad_x}:0:black[{out_label}]"
    return f"{base}[{out_label}]"


def _encoder_args(encoder: VideoEncoder, template: dict[str, object]) -> list[str]:
    """Build ffmpeg H.264 encoder flags for hardware (AMF/NVENC/QSV) or libx264."""
    enc_cfg = template.get("encoding") if isinstance(template, dict) else {}
    enc_map = enc_cfg if isinstance(enc_cfg, dict) else {}
    target_br = str(enc_map.get("target_bitrate", "2500k"))
    max_br = str(enc_map.get("max_bitrate", "4000k"))
    if encoder == "h264_amf":
        return [
            "-c:v",
            "h264_amf",
            "-rc",
            "vbr_peak",
            "-b:v",
            target_br,
            "-maxrate",
            max_br,
        ]
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-b:v", target_br, "-maxrate", max_br]
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-b:v", target_br, "-maxrate", max_br]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]


def _loop_image_args(path: Path, dur: float, fps: int) -> list[str]:
    """Return ffmpeg input arguments for a looped still image or RGBA overlay."""
    return ["-loop", "1", "-t", f"{dur:.4f}", "-framerate", str(fps), "-i", str(path)]


def render_chapter_segment(
    chapter_slots: list[BeatSlot],
    chapter_idx: int,
    *,
    render_dir: Path,
    script: EpisodeScript,
    cfg: AppConfig,
    theme: ResolvedTheme,
    template: dict[str, object],
    encoder: VideoEncoder,
) -> Path:
    """Render one chapter MP4 with Ken Burns, slide-in overlays, & xfade."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    vid_cfg = cfg.channel.video
    fps = vid_cfg.fps
    is_long = script.style_preset == "briefing_16x9"
    width = vid_cfg.long_form_width if is_long else vid_cfg.width
    height = vid_cfg.long_form_height if is_long else vid_cfg.height
    photo_zone_h = height if is_long else vid_cfg.visual_zone_height

    anim_cfg = template.get("animations") if isinstance(template, dict) else {}
    anim_map = anim_cfg if isinstance(anim_cfg, dict) else {}
    raw_xfade = float(anim_map.get("transition_sec", 0.30))
    slide_sec = float(anim_map.get("lower_third_slide_sec", 0.30))
    stat_ramp_sec = float(anim_map.get("stat_counter_ramp_sec", 0.60))

    min_slot = min(s.slot_duration_sec for s in chapter_slots)
    xfade_sec = (
        min(raw_xfade, round(min_slot * 0.35, 3)) if len(chapter_slots) > 1 else 0.0
    )

    inputs: list[str] = []
    filters: list[str] = []
    base_labels: list[str] = []
    base_has_photo: list[bool] = []
    overlay_labels: list[str] = []
    next_in_idx = 0

    slot_has_photo = [
        s.timing.visual_asset.provider != "local_card" for s in chapter_slots
    ]

    for idx, slot in enumerate(chapter_slots):
        has_photo = slot_has_photo[idx]
        next_has_photo = idx < len(chapter_slots) - 1 and slot_has_photo[idx + 1]
        base_dur = slot.slot_duration_sec + (
            xfade_sec if (has_photo and next_has_photo) else 0.0
        )
        ov_dur = slot.slot_duration_sec
        beat = slot.beat
        vis_path = Path(slot.timing.visual_asset.local_path)
        if not vis_path.is_file():
            raise FileNotFoundError(
                f"Missing beat visual for {beat.beat_id}: {vis_path}"
            )
        is_split_16x9 = is_long and has_photo and beat.section in {"story", "context"}
        is_stock_photo = beat.visual_type == "stock_photo" and has_photo
        if is_split_16x9:
            motion = (
                beat.motion
                if beat.motion != "static"
                else ("zoom_in" if idx % 2 == 0 else "zoom_out")
            )
        else:
            motion = beat.motion if is_stock_photo else "static"

        is_zoompan = (is_split_16x9 or is_stock_photo) and motion in {
            "zoom_in",
            "zoom_out",
        }
        if is_zoompan:
            inputs.extend(["-i", str(vis_path)])
        else:
            inputs.extend(_loop_image_args(vis_path, base_dur, fps))
        base_idx = next_in_idx
        next_in_idx += 1

        if is_split_16x9:
            half_w = width // 2
            zone_w = width - half_w
            zone_h = height - max(8, int(round(12 * height / 1080)))
            pad_x = half_w
        elif is_stock_photo:
            zone_w = width
            zone_h = photo_zone_h
            pad_x = 0
        else:
            zone_w = width
            zone_h = height
            pad_x = 0

        base_lbl = f"b{idx}"
        filters.append(
            _build_motion_filter(
                base_idx,
                base_lbl,
                motion,
                base_dur,
                fps,
                width,
                height,
                zone_h,
                vid_cfg.ken_burns_zoom,
                zone_w=zone_w,
                pad_x=pad_x,
            )
        )
        base_labels.append(base_lbl)
        base_has_photo.append(has_photo)

        # Build hard-cut overlay track separately so text NEVER crossfades over text.
        # Show the complete English translation of the beat on screen at once.
        ov_out = f"ovc{idx}"
        eng_full = (
            _WHITESPACE_RE.sub(" ", beat.english_text or "").strip()
            if beat.section not in {"intro", "outro"}
            else ""
        )
        eng_timings = [(eng_full, ov_dur)] if eng_full else []
        if is_split_16x9 and eng_timings:
            chunk_lbls: list[str] = []
            for c_i, (c_text, c_dur) in enumerate(eng_timings):
                ov_path = _render_split_left_overlay(
                    beat,
                    width,
                    height,
                    theme,
                    render_dir / f"{beat.beat_id}_left_{c_i}.png",
                    english_line=c_text,
                    step_idx=c_i,
                    step_total=len(eng_timings),
                )
                inputs.extend(_loop_image_args(ov_path, c_dur, fps))
                c_in = next_in_idx
                next_in_idx += 1
                clbl = f"ov{idx}c{c_i}"
                filters.append(
                    f"[{c_in}:v]scale={width}:{height},format=rgba,"
                    f"fps={fps},setpts=PTS-STARTPTS[{clbl}]"
                )
                chunk_lbls.append(clbl)
            if len(chunk_lbls) == 1:
                filters.append(f"[{chunk_lbls[0]}]setpts=PTS-STARTPTS[{ov_out}]")
            else:
                cat_c = "".join(f"[{cl}]" for cl in chunk_lbls)
                filters.append(
                    f"{cat_c}concat=n={len(chunk_lbls)}:v=1:a=0,"
                    f"setpts=PTS-STARTPTS[{ov_out}]"
                )
        elif is_split_16x9:
            ov_path = _render_split_left_overlay(
                beat,
                width,
                height,
                theme,
                render_dir / f"{beat.beat_id}_left.png",
            )
            inputs.extend(_loop_image_args(ov_path, ov_dur, fps))
            ov_idx = next_in_idx
            next_in_idx += 1
            filters.append(
                f"[{ov_idx}:v]scale={width}:{height},format=rgba,"
                f"fps={fps},setpts=PTS-STARTPTS[{ov_out}]"
            )
        elif is_stock_photo and eng_timings:
            chunk_lbls = []
            for c_i, (c_text, c_dur) in enumerate(eng_timings):
                ov_path = _render_lower_third_overlay(
                    beat,
                    script.style_preset,
                    width,
                    height,
                    theme,
                    render_dir / f"{beat.beat_id}_overlay_{c_i}.png",
                    english_line=c_text,
                    step_idx=c_i,
                    step_total=len(eng_timings),
                    visual_zone_h=photo_zone_h,
                )
                inputs.extend(_loop_image_args(ov_path, c_dur, fps))
                c_in = next_in_idx
                next_in_idx += 1
                clbl = f"ov{idx}c{c_i}"
                filters.append(
                    f"[{c_in}:v]scale={width}:{height},format=rgba,"
                    f"fps={fps},setpts=PTS-STARTPTS[{clbl}]"
                )
                chunk_lbls.append(clbl)
            if len(chunk_lbls) == 1:
                filters.append(f"[{chunk_lbls[0]}]setpts=PTS-STARTPTS[{ov_out}]")
            else:
                cat_c = "".join(f"[{cl}]" for cl in chunk_lbls)
                filters.append(
                    f"{cat_c}concat=n={len(chunk_lbls)}:v=1:a=0,"
                    f"setpts=PTS-STARTPTS[{ov_out}]"
                )
        elif is_stock_photo:
            ov_path = _render_lower_third_overlay(
                beat,
                script.style_preset,
                width,
                height,
                theme,
                render_dir / f"{beat.beat_id}_overlay.png",
                visual_zone_h=photo_zone_h,
            )
            inputs.extend(_loop_image_args(ov_path, ov_dur, fps))
            ov_idx = next_in_idx
            next_in_idx += 1
            slide_y = f"if(lt(t,{slide_sec:.2f}),240-240*(t/{slide_sec:.2f}),0)"
            filters.append(
                f"color=c=black@0.0:s={width}x{height}:d={ov_dur:.4f}:r={fps},"
                f"format=rgba[tr{idx}];"
                f"[{ov_idx}:v]format=rgba[ov{idx}];"
                f"[tr{idx}][ov{idx}]overlay=x=0:y='{slide_y}':shortest=1,"
                f"format=rgba,setpts=PTS-STARTPTS[{ov_out}]"
            )
        elif eng_timings:
            inputs.extend(_loop_image_args(vis_path, ov_dur, fps))
            card_idx = next_in_idx
            next_in_idx += 1
            chunk_lbls = []
            for c_i, (c_text, c_dur) in enumerate(eng_timings):
                eng_path = _render_card_english_overlay(
                    c_text,
                    script.style_preset,
                    width,
                    height,
                    theme,
                    render_dir / f"{beat.beat_id}_eng_{c_i}.png",
                    step_idx=c_i,
                    step_total=len(eng_timings),
                )
                inputs.extend(_loop_image_args(eng_path, c_dur, fps))
                c_in = next_in_idx
                next_in_idx += 1
                clbl = f"en{idx}c{c_i}"
                filters.append(
                    f"[{c_in}:v]scale={width}:{height},format=rgba,"
                    f"fps={fps},setpts=PTS-STARTPTS[{clbl}]"
                )
                chunk_lbls.append(clbl)
            if len(chunk_lbls) == 1:
                filters.append(f"[{chunk_lbls[0]}]setpts=PTS-STARTPTS[ec{idx}]")
            else:
                cat_c = "".join(f"[{cl}]" for cl in chunk_lbls)
                filters.append(
                    f"{cat_c}concat=n={len(chunk_lbls)}:v=1:a=0,"
                    f"setpts=PTS-STARTPTS[ec{idx}]"
                )
            filters.append(
                f"[{card_idx}:v]scale={width}:{height}:"
                f"force_original_aspect_ratio=increase,crop={width}:{height},"
                f"format=rgba,fps={fps},setpts=PTS-STARTPTS[cr{idx}];"
                f"[cr{idx}][ec{idx}]overlay=x=0:y=0:shortest=1,"
                f"format=rgba,setpts=PTS-STARTPTS[{ov_out}]"
            )
        elif beat.visual_type == "stat_card" and theme.name != "nafo_cobalt_redesign":
            inputs.extend(_loop_image_args(vis_path, ov_dur, fps))
            card_idx = next_in_idx
            next_in_idx += 1
            bar_path = _render_stat_accent_bar(
                theme, width, render_dir / f"{beat.beat_id}_bar.png"
            )
            inputs.extend(_loop_image_args(bar_path, ov_dur, fps))
            bar_idx = next_in_idx
            next_in_idx += 1
            bar_w = max(240, int(width * 0.56))
            target_x = (width - bar_w) // 2
            target_y = 1090 if script.style_preset == "mews_9x16" else 900
            x_expr = (
                f"if(lt(t,{stat_ramp_sec:.2f}),"
                f"-{bar_w}+({target_x + bar_w})*(t/{stat_ramp_sec:.2f}),{target_x})"
            )
            filters.append(
                f"[{card_idx}:v]scale={width}:{height}:"
                f"force_original_aspect_ratio=increase,crop={width}:{height},"
                f"format=rgba,fps={fps},setpts=PTS-STARTPTS[cr{idx}];"
                f"[{bar_idx}:v]format=rgba[sb{idx}];"
                f"[cr{idx}][sb{idx}]overlay=x='{x_expr}':y={target_y}:shortest=1,"
                f"format=rgba,setpts=PTS-STARTPTS[{ov_out}]"
            )
        else:
            inputs.extend(_loop_image_args(vis_path, ov_dur, fps))
            card_idx = next_in_idx
            next_in_idx += 1
            filters.append(
                f"[{card_idx}:v]scale={width}:{height}:"
                f"force_original_aspect_ratio=increase,crop={width}:{height},"
                f"format=rgba,fps={fps},setpts=PTS-STARTPTS[{ov_out}]"
            )
        overlay_labels.append(ov_out)

    # Crossfade ONLY between adjacent photo bases; hard-cut full-screen cards so
    # baked card text (e.g. "$105 Billion") never ghosts onto the next photo.
    if len(base_labels) == 1:
        filters.append(
            f"[{base_labels[0]}]setpts=PTS-STARTPTS,format=rgba,setsar=1[base_xf]"
        )
    else:
        norm_labels: list[str] = []
        for idx, blbl in enumerate(base_labels):
            nlbl = f"bn{idx}"
            filters.append(
                f"[{blbl}]format=rgba,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[{nlbl}]"
            )
            norm_labels.append(nlbl)
        prev_lbl = norm_labels[0]
        cum_offset = chapter_slots[0].slot_duration_sec
        for idx in range(1, len(norm_labels)):
            next_lbl = norm_labels[idx]
            out_lbl = "base_xf" if idx == len(norm_labels) - 1 else f"xf{idx}"
            xf_name = f"[{out_lbl}]"
            if xfade_sec > 0 and base_has_photo[idx - 1] and base_has_photo[idx]:
                filters.append(
                    f"[{prev_lbl}][{next_lbl}]xfade=transition=fade:"
                    f"duration={xfade_sec:.4f}:offset={cum_offset:.4f}{xf_name}"
                )
            else:
                filters.append(f"[{prev_lbl}][{next_lbl}]concat=n=2:v=1:a=0{xf_name}")
            prev_lbl = out_lbl
            cum_offset += chapter_slots[idx].slot_duration_sec
        filters[-1] = filters[-1].replace("[base_xf]", ",format=rgba[base_xf]")

    # Hard-cut concatenate the text/card overlay layer with zero crossfade.
    if len(overlay_labels) == 1:
        filters.append(f"[{overlay_labels[0]}]setpts=PTS-STARTPTS[ov_cat]")
    else:
        cat_in = "".join(f"[{lbl}]" for lbl in overlay_labels)
        filters.append(
            f"{cat_in}concat=n={len(overlay_labels)}:v=1:a=0,"
            "setpts=PTS-STARTPTS[ov_cat]"
        )

    filters.append("[base_xf][ov_cat]overlay=x=0:y=0:shortest=1,format=yuv420p[vout]")

    filter_graph = ";".join(filters)
    (render_dir / f"chapter_{chapter_idx:02d}_filter.txt").write_text(
        filter_graph, encoding="utf-8"
    )

    out_mp4 = render_dir / f"chapter_{chapter_idx:02d}.mp4"
    cmd = [
        ffmpeg_exe,
        "-y",
        *inputs,
        "-filter_complex",
        filter_graph,
        "-map",
        "[vout]",
        *_encoder_args(encoder, template),
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        # Lock timescale to 30000 so subsequent -c copy chapter concat never drifts.
        "-video_track_timescale",
        "30000",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"ffmpeg chapter {chapter_idx} render failed: {res.stderr[-500:]}"
        )
    return out_mp4


def concat_chapters(chapter_mp4s: list[Path], output_video: Path) -> Path:
    """Concatenate chapter MP4s via zero-reencode ``ffmpeg -c copy``."""
    if not chapter_mp4s:
        raise ValueError("No chapter MP4 segments provided for concat")
    if len(chapter_mp4s) == 1:
        output_video.parent.mkdir(parents=True, exist_ok=True)
        output_video.write_bytes(chapter_mp4s[0].read_bytes())
        return output_video

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    concat_list = output_video.parent / "chapters_concat.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in chapter_mp4s]
    concat_list.write_text("\n".join(lines), encoding="utf-8")

    res = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(output_video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg chapter concat failed: {res.stderr[-400:]}")
    return output_video


def merge_stage_manifests(
    script: EpisodeScript,
    target_dir: Path,
) -> tuple[EpisodeManifest, Optional[TtsTimingsReport]]:
    """Merge Stage 3 ``audio/timings.json`` and Stage 4 ``visuals/visuals.json``.

    Falls back to legacy ``output/YYYY-MM-DD/manifest.json`` when either
    per-stage artifact is absent so pre-T-C1 episode folders still render.
    """
    manifest_path = target_dir / "manifest.json"
    timings_path = target_dir / "audio" / "timings.json"
    visuals_path = target_dir / "visuals" / "visuals.json"

    timings_report = (
        TtsTimingsReport.model_validate_json(timings_path.read_text(encoding="utf-8"))
        if timings_path.is_file()
        else None
    )
    visuals_manifest = (
        VisualsManifest.model_validate_json(visuals_path.read_text(encoding="utf-8"))
        if visuals_path.is_file()
        else None
    )
    legacy_manifest = (
        EpisodeManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.is_file()
        else None
    )

    if timings_report is None and legacy_manifest is None:
        raise FileNotFoundError(f"Stage 3 timings not found: {timings_path}")
    if visuals_manifest is None and legacy_manifest is None:
        raise FileNotFoundError(f"Stage 4 visuals manifest not found: {visuals_path}")

    if timings_report is not None:
        audio_by_id: dict[str, BeatAudioTiming | BeatTiming] = {
            b.beat_id: b for b in timings_report.beats
        }
    else:
        assert legacy_manifest is not None
        audio_by_id = {b.beat_id: b for b in legacy_manifest.beats}

    if visuals_manifest is not None:
        visual_by_id = {a.beat_id: a for a in visuals_manifest.assets}
    else:
        assert legacy_manifest is not None
        visual_by_id = {b.beat_id: b.visual_asset for b in legacy_manifest.beats}

    merged_beats: list[BeatTiming] = []
    for beat in script.beats:
        if beat.beat_id not in audio_by_id:
            continue
        aud = audio_by_id[beat.beat_id]
        vis = visual_by_id.get(beat.beat_id)
        if vis is None:
            raise ValueError(
                f"Beat {beat.beat_id!r} present in Stage 3 timings but missing "
                f"from Stage 4 visuals ({visuals_path})"
            )
        merged_beats.append(
            BeatTiming(
                beat_id=beat.beat_id,
                audio_path=aud.audio_path,
                duration_sec=aud.duration_sec,
                tts_model=aud.tts_model,
                visual_asset=vis,
            )
        )

    if not merged_beats:
        raise ValueError("No aligned beats found across Stage 3/4 manifests")

    sum_durations = sum(b.duration_sec for b in merged_beats)
    if timings_report is not None:
        total_sec = max(timings_report.total_duration_sec, sum_durations)
        voice_id = timings_report.voice_id
        voice_style = timings_report.voice_style_prompt
        tts_strategy = timings_report.tts_strategy
    else:
        assert legacy_manifest is not None
        total_sec = max(legacy_manifest.total_duration_sec, sum_durations)
        voice_id = legacy_manifest.voice_id
        voice_style = legacy_manifest.voice_style_prompt
        tts_strategy = legacy_manifest.tts_strategy

    manifest = EpisodeManifest(
        run_date=script.run_date,
        style_preset=script.style_preset,
        language_mode=script.language_mode,
        voice_id=voice_id,
        voice_style_prompt=voice_style,
        tts_strategy=tts_strategy,
        encoder=legacy_manifest.encoder if legacy_manifest else "h264_amf",
        total_duration_sec=total_sec,
        output_video_path=(
            legacy_manifest.output_video_path if legacy_manifest else None
        ),
        thumbnail_path=legacy_manifest.thumbnail_path if legacy_manifest else None,
        captions_path=legacy_manifest.captions_path if legacy_manifest else None,
        beats=merged_beats,
    )
    return manifest, timings_report


def assemble_episode(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    allow_unapproved: bool = False,
) -> tuple[EpisodeManifest, Path, Path]:
    """Assemble per-chapter video, ducked/loudnorm audio, SRT, and ``final.mp4``."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    target_dir = output_dir or script_path.parent
    manifest_path = target_dir / "manifest.json"
    manifest, timings_report = merge_stage_manifests(script, target_dir)
    audio_dir = target_dir / "audio"

    slots = build_beat_slots(script, manifest, cfg)
    if not slots:
        raise ValueError("No aligned beats found between script.json and manifest.json")

    narration_wav = audio_dir / "narration_full.wav"
    if not narration_wav.is_file():
        beat_wavs = [(s.beat, Path(s.timing.audio_path)) for s in slots]
        concat_beat_wavs(
            beat_wavs,
            narration_wav,
            gap_between_beats_sec=cfg.channel.audio.gap_between_beats_sec,
            gap_between_stories_sec=cfg.channel.audio.gap_between_stories_sec,
        )

    srt_path = export_srt_captions(
        slots, script, target_dir / "captions.srt", timings_report=timings_report
    )

    total_slot_dur = sum(s.slot_duration_sec for s in slots)
    resolved_music = find_background_music(cfg.project_root, explicit_music=music_path)
    mixed_wav = mix_episode_audio(
        narration_wav,
        audio_dir / "mixed_master.wav",
        cfg,
        music_path=resolved_music,
        target_duration_sec=total_slot_dur,
    )

    render_dir = target_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    theme = _resolve_active_theme(cfg)
    template = load_template_spec(cfg.project_root, script.style_preset)
    encoder = select_video_encoder(preferred_encoder)

    chapters = group_slots_into_chapters(slots)
    chapter_mp4s = [
        render_chapter_segment(
            chap,
            idx,
            render_dir=render_dir,
            script=script,
            cfg=cfg,
            theme=theme,
            template=template,
            encoder=encoder,
        )
        for idx, chap in enumerate(chapters)
    ]

    video_only = concat_chapters(chapter_mp4s, render_dir / "video_only.mp4")
    final_mp4 = target_dir / "final.mp4"
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    mux_res = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(video_only),
            "-i",
            str(mixed_wav),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            # +faststart moves moov atom to file front for faster YouTube/web streaming.
            "-movflags",
            "+faststart",
            "-shortest",
            str(final_mp4),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if mux_res.returncode != 0:
        raise RuntimeError(f"ffmpeg final mux failed: {mux_res.stderr[-400:]}")

    final_dur = probe_audio_duration(mixed_wav)
    beat_sum = sum(b.duration_sec for b in manifest.beats)
    updated_manifest = manifest.model_copy(
        update={
            "encoder": encoder,
            "total_duration_sec": max(final_dur, beat_sum),
            "output_video_path": str(final_mp4),
            "captions_path": str(srt_path),
        }
    )
    manifest_path.write_text(
        updated_manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    return updated_manifest, final_mp4, srt_path


def main() -> None:
    """CLI entrypoint for Stage 5 video assembly and audio mixing."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 5: ffmpeg GPU assembler & audio mixer"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--music",
        default=None,
        help="Optional explicit background music bed file path",
    )
    parser.add_argument(
        "--encoder",
        choices=("h264_amf", "libx264", "h264_nvenc", "h264_qsv"),
        default="h264_amf",
        help="Preferred video encoder (falls back automatically to libx264)",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Allow running on script.json before human approval (dev testing only)",
    )
    args = parser.parse_args()

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    script_path = episode_dir / "script.json"
    music = Path(args.music) if args.music else None

    manifest, final_mp4, srt_path = assemble_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        music_path=music,
        preferred_encoder=args.encoder,  # type: ignore[arg-type]
        allow_unapproved=args.allow_unapproved,
    )
    print(
        f"Assembled {final_mp4} ({manifest.total_duration_sec:.2f}s, "
        f"encoder={manifest.encoder}) + {srt_path}"
    )


if __name__ == "__main__":
    main()
