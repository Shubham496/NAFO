"""Stage 5 (Tasks 5.1 & 5.2): ffmpeg-native GPU assembler, animations & audio mix.

Public package facade keeping backwards-compatible imports (``from src.assembler
import ...``) and CLI invocation (``python -m src.assembler``).
"""

from __future__ import annotations

import argparse
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import imageio_ffmpeg

from src.assembler.audio import (
    _AUDIO_EXTS,
    find_background_music,
    mix_episode_audio,
)
from src.assembler.captions import (
    _WHITESPACE_RE,
    BeatSlot,
    _format_srt_timestamp,
    _split_caption_cues,
    build_beat_slots,
    build_episode_karaoke_timings,
    export_srt_captions,
    group_slots_into_chapters,
    recompute_chapters_from_manifest,
    split_english_lines,
    split_english_timings,
    sync_metadata_chapters,
)
from src.assembler.chapter_cache import (
    CHAPTER_HASHES_FILENAME,
    compute_chapter_hash,
    load_chapter_hashes,
    parse_only_chapters,
    render_chapters_with_cache,
    save_chapter_hashes,
)
from src.assembler.overlays import (
    _draw_english_caption_strip,
    _render_card_english_overlay,
    _render_lower_third_overlay,
    _render_split_left_overlay,
    _render_stat_accent_bar,
)
from src.assembler.render import (
    _build_motion_filter,
    _encoder_args,
    _loop_image_args,
    concat_chapters,
    render_chapter_segment,
    select_video_encoder,
)
from src.cards import _resolve_active_theme, load_template_spec
from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    VideoEncoder,
    VisualsManifest,
)
from src.scriptwriter import require_approved_script
from src.tts import (
    BeatAudioTiming,
    TtsTimingsReport,
    concat_beat_wavs,
    probe_audio_duration,
)

__all__ = [
    "_AUDIO_EXTS",
    "_WHITESPACE_RE",
    "_build_motion_filter",
    "_draw_english_caption_strip",
    "_encoder_args",
    "_format_srt_timestamp",
    "_loop_image_args",
    "_render_card_english_overlay",
    "_render_lower_third_overlay",
    "_render_split_left_overlay",
    "_render_stat_accent_bar",
    "_split_caption_cues",
    "CHAPTER_HASHES_FILENAME",
    "BeatSlot",
    "assemble_episode",
    "build_beat_slots",
    "build_episode_karaoke_timings",
    "compute_chapter_hash",
    "concat_chapters",
    "export_srt_captions",
    "find_background_music",
    "group_slots_into_chapters",
    "load_chapter_hashes",
    "main",
    "merge_stage_manifests",
    "mix_episode_audio",
    "parse_only_chapters",
    "recompute_chapters_from_manifest",
    "render_chapter_segment",
    "render_chapters_with_cache",
    "save_chapter_hashes",
    "select_video_encoder",
    "split_english_lines",
    "split_english_timings",
    "sync_metadata_chapters",
]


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
                start_sec=getattr(aud, "start_sec", None),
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
    reuse_chapters: bool = False,
    only_chapters: Optional[set[str]] = None,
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
    chapter_mp4s, reused_count, rendered_count = render_chapters_with_cache(
        chapters,
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=theme,
        template=template,
        encoder=encoder,
        render_fn=render_chapter_segment,
        reuse_chapters=reuse_chapters,
        only_chapters=only_chapters,
    )
    print(
        f"[render] chapters: {reused_count} reused, {rendered_count} rendered "
        f"(total={len(chapters)})"
    )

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
    slot_start_by_id = {s.beat.beat_id: s.start_sec for s in slots}
    timed_beats = [
        (
            b.model_copy(update={"start_sec": slot_start_by_id[b.beat_id]})
            if b.beat_id in slot_start_by_id
            else b
        )
        for b in manifest.beats
    ]
    updated_manifest = manifest.model_copy(
        update={
            "encoder": encoder,
            "total_duration_sec": max(final_dur, beat_sum),
            "output_video_path": str(final_mp4),
            "captions_path": str(srt_path),
            "beats": timed_beats,
        }
    )
    manifest_path.write_text(
        updated_manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    sync_metadata_chapters(target_dir / "metadata.json", script, updated_manifest)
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
    parser.add_argument(
        "--reuse-chapters",
        action="store_true",
        help="Reuse unchanged cached chapter MP4s matching chapter_hashes.json",
    )
    parser.add_argument(
        "--only-chapters",
        default=None,
        help="Comma-separated chapter IDs to force re-render (e.g. ch_00,ch_03)",
    )
    args = parser.parse_args()

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    script_path = episode_dir / "script.json"
    music = Path(args.music) if args.music else None
    only_chaps = parse_only_chapters(args.only_chapters)

    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    manifest, final_mp4, srt_path = assemble_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        music_path=music,
        preferred_encoder=args.encoder,  # type: ignore[arg-type]
        allow_unapproved=args.allow_unapproved,
        reuse_chapters=args.reuse_chapters,
        only_chapters=only_chaps,
    )
    elapsed = time.monotonic() - t0
    iso = run_date.isoformat()
    print(
        f"Assembled {final_mp4} ({manifest.total_duration_sec:.2f}s, "
        f"encoder={manifest.encoder}) + {srt_path}"
    )
    print_stage_summary(
        "render",
        status="OK",
        duration_sec=elapsed,
        run_date=iso,
        counts={
            "beats": len(manifest.beats),
            "video_sec": f"{manifest.total_duration_sec:.1f}",
            "encoder": manifest.encoder,
        },
        warnings=0,
        artifact=final_mp4,
        next_cmd=f"python -m src.pipeline qa --date {iso}",
    )
