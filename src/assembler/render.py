"""ffmpeg encoder selection, Ken Burns motion filters, chapter render & concat."""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Optional

import imageio_ffmpeg

from src.assembler.captions import _WHITESPACE_RE, BeatSlot
from src.assembler.overlays import (
    _render_card_english_overlay,
    _render_lower_third_overlay,
    _render_split_left_overlay,
    _render_stat_accent_bar,
)
from src.config_loader import AppConfig
from src.schemas import EpisodeScript, VideoEncoder
from src.theme import ResolvedTheme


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
