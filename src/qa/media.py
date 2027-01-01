"""Stream probing, loudness measurement, and companion artifact QA checks."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

import imageio_ffmpeg
from PIL import Image

from src.config_loader import AppConfig
from src.qa.models import (
    LoudnessFn,
    LoudnessMetrics,
    QaCheckResult,
    StreamProbeFn,
    StreamProbeInfo,
)
from src.schemas import EpisodeManifest, StylePreset
from src.scriptwriter import EpisodeMetadata

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_RE = re.compile(
    r"Stream\s+#\d+:\d+[^:]*:\s*Video:\s*([A-Za-z0-9_]+).*?" r"(\d{3,5})x(\d{3,5})\b",
    re.DOTALL,
)
# Match FPS separately: an optional group after non-greedy .*? can silently miss
# "30 fps" and report 0.0 fps on ffmpeg 9 output.
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps\b")
_AUDIO_RE = re.compile(
    r"Stream\s+#\d+:\d+[^:]*:\s*Audio:\s*([A-Za-z0-9_]+).*?" r"(\d+)\s*Hz,\s*([^,\n]+)",
    re.DOTALL,
)
_EBUR_I_RE = re.compile(r"Integrated loudness:\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_EBUR_LRA_RE = re.compile(r"Loudness range:\s*LRA:\s*(-?\d+(?:\.\d+)?)\s*LU")
_EBUR_PEAK_RE = re.compile(r"True peak:\s*Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")
_SRT_ARROW_RE = re.compile(r"\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}")


def _parse_duration_sec(stderr: str) -> float:
    """Parse ``Duration: HH:MM:SS.xx`` from ffmpeg stderr into seconds."""
    match = _DURATION_RE.search(stderr)
    if not match:
        return 0.0
    hours, mins, secs = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return round(hours * 3600 + mins * 60 + secs, 3)


def probe_video_streams(
    video_path: Path,
    verify_decode: bool = True,
    *,
    ffmpeg_exe: Optional[str] = None,
) -> StreamProbeInfo:
    """Inspect MP4 streams and optionally run a full null-mux decode check."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    exe = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()

    # Header-only probe (`-i` with no output) exits non-zero by design; read stderr.
    probe = subprocess.run(
        [exe, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    stderr = probe.stderr or ""

    video_codec: Optional[str] = None
    width = height = 0
    fps = 0.0
    for line in stderr.splitlines():
        if "Video:" in line and video_codec is None:
            m_vid = _VIDEO_RE.search(line)
            if m_vid:
                video_codec = m_vid.group(1)
                width = int(m_vid.group(2))
                height = int(m_vid.group(3))
                m_fps = _FPS_RE.search(line)
                fps = float(m_fps.group(1)) if m_fps else 0.0

    audio_codec: Optional[str] = None
    sample_rate = 0
    channel_layout: Optional[str] = None
    for line in stderr.splitlines():
        if "Audio:" in line and audio_codec is None:
            m_aud = _AUDIO_RE.search(line)
            if m_aud:
                audio_codec = m_aud.group(1)
                sample_rate = int(m_aud.group(2))
                channel_layout = m_aud.group(3).strip()

    decode_errors: list[str] = []
    if verify_decode:
        # Full null-mux decode catches truncated frames/bitstream corruption that
        # container header probing misses.
        dec = subprocess.run(
            [exe, "-v", "error", "-i", str(video_path), "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        err_lines = [ln.strip() for ln in (dec.stderr or "").splitlines() if ln.strip()]
        if dec.returncode != 0 and not err_lines:
            err_lines.append(f"ffmpeg decode exited with code {dec.returncode}")
        decode_errors = err_lines[:10]

    return StreamProbeInfo(
        video_codec=video_codec,
        width=width,
        height=height,
        fps=fps,
        audio_codec=audio_codec,
        sample_rate=sample_rate,
        channel_layout=channel_layout,
        duration_sec=_parse_duration_sec(stderr),
        decode_errors=decode_errors,
    )


def measure_audio_loudness(
    video_path: Path,
    *,
    ffmpeg_exe: Optional[str] = None,
) -> LoudnessMetrics:
    """Measure integrated LUFS, LRA, and true peak using ``ffmpeg`` ``ebur128``."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    exe = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.run(
        [
            exe,
            "-hide_banner",
            "-nostats",
            "-i",
            str(video_path),
            "-vn",
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    stderr = proc.stderr or ""
    m_i = _EBUR_I_RE.search(stderr)
    m_lra = _EBUR_LRA_RE.search(stderr)
    m_peak = _EBUR_PEAK_RE.search(stderr)
    if proc.returncode != 0 or not (m_i and m_lra and m_peak):
        raise RuntimeError(
            f"Failed to measure loudness via ebur128 for {video_path}: "
            f"rc={proc.returncode}"
        )
    return LoudnessMetrics(
        integrated_lufs=float(m_i.group(1)),
        lra_lu=float(m_lra.group(1)),
        true_peak_dbfs=float(m_peak.group(1)),
    )


def _expected_dimensions(cfg: AppConfig, preset: StylePreset) -> tuple[int, int]:
    """Return expected ``(width, height)`` for the given video preset."""
    video = cfg.channel.video
    if preset == "briefing_16x9":
        return video.long_form_width, video.long_form_height
    return video.width, video.height


def _check_companion_artifacts(
    episode_dir: Path,
    errors: list[str],
    warnings: list[str],
    details: dict[str, object],
) -> None:
    """Validate ``thumbnail.png``, ``captions.srt``, and ``metadata.json``."""
    thumb_path = episode_dir / "thumbnail.png"
    if not thumb_path.is_file():
        errors.append("Missing thumbnail.png")
    else:
        try:
            with Image.open(thumb_path) as img:
                details["thumbnail_size"] = f"{img.width}x{img.height}"
                if (img.width, img.height) != (1280, 720):
                    errors.append(
                        f"thumbnail.png expected 1280x720, got "
                        f"{img.width}x{img.height}"
                    )
        except Exception as exc:
            errors.append(f"Invalid thumbnail.png: {exc}")

    srt_path = episode_dir / "captions.srt"
    if not srt_path.is_file():
        errors.append("Missing captions.srt")
    else:
        srt_text = srt_path.read_text(encoding="utf-8", errors="replace")
        cue_count = len(_SRT_ARROW_RE.findall(srt_text))
        details["srt_cues"] = cue_count
        if cue_count == 0:
            errors.append("captions.srt contains no valid SRT cues")

    meta_path = episode_dir / "metadata.json"
    if not meta_path.is_file():
        errors.append("Missing metadata.json")
    else:
        try:
            meta = EpisodeMetadata.model_validate_json(
                meta_path.read_text(encoding="utf-8")
            )
            details["privacy_status"] = meta.privacy_status
            # Pre-QA uploads must start private so unreviewed episodes never go live.
            if meta.privacy_status != "private":
                warnings.append(
                    f"metadata.json privacy_status is {meta.privacy_status!r} "
                    "(expected 'private' before human QA)"
                )
        except Exception as exc:
            errors.append(f"Invalid metadata.json: {exc}")


def check_stream_integrity(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    preset_override: Optional[StylePreset] = None,
    verify_decode: bool = True,
    stream_probe_fn: Optional[StreamProbeFn] = None,
) -> tuple[QaCheckResult, Optional[StreamProbeInfo]]:
    """Verify MP4 stream codecs/resolution/decode and companion deliverables."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}

    video_path = episode_dir / "final.mp4"
    probe_info: Optional[StreamProbeInfo] = None

    preset: StylePreset = preset_override or cfg.channel.video.style_preset
    manifest_path = episode_dir / "manifest.json"
    if preset_override is None and manifest_path.is_file():
        try:
            manifest = EpisodeManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
            preset = manifest.style_preset
        except Exception:
            pass

    if not video_path.is_file():
        errors.append(f"Missing final.mp4 at {video_path}")
    elif video_path.stat().st_size == 0:
        errors.append("final.mp4 is empty (0 bytes)")
    else:
        details["video_bytes"] = video_path.stat().st_size
        probe_fn = stream_probe_fn or probe_video_streams
        try:
            probe_info = probe_fn(video_path, verify_decode)
        except Exception as exc:
            errors.append(f"Stream probe failed: {exc}")

    if probe_info is not None:
        exp_w, exp_h = _expected_dimensions(cfg, preset)
        details["video_stream"] = (
            f"{probe_info.video_codec} {probe_info.width}x{probe_info.height}"
            f"@{probe_info.fps}fps"
        )
        details["audio_stream"] = (
            f"{probe_info.audio_codec} {probe_info.sample_rate}Hz "
            f"{probe_info.channel_layout or ''}".strip()
        )
        if not probe_info.video_codec:
            errors.append("final.mp4 has no video stream")
        elif (probe_info.width, probe_info.height) != (exp_w, exp_h):
            errors.append(
                f"Resolution mismatch for {preset}: expected {exp_w}x{exp_h}, "
                f"got {probe_info.width}x{probe_info.height}"
            )
        if probe_info.fps and probe_info.fps < 24.0:
            errors.append(f"Video FPS too low: {probe_info.fps}")
        if not probe_info.audio_codec:
            errors.append("final.mp4 has no audio stream")
        elif probe_info.sample_rate < 44100:
            errors.append(f"Audio sample rate below 44100 Hz: {probe_info.sample_rate}")
        if probe_info.duration_sec <= 0.0:
            errors.append("final.mp4 reports zero duration")
        if probe_info.decode_errors:
            errors.append(f"Decode errors in final.mp4: {probe_info.decode_errors[0]}")

    _check_companion_artifacts(episode_dir, errors, warnings, details)
    return (
        QaCheckResult(
            name="stream_integrity",
            passed=not errors,
            errors=errors,
            warnings=warnings,
            details=details,
        ),
        probe_info,
    )


def check_loudness_range(
    video_path: Path,
    cfg: AppConfig,
    *,
    loudness_fn: Optional[LoudnessFn] = None,
) -> tuple[QaCheckResult, Optional[LoudnessMetrics]]:
    """Verify integrated LUFS, loudness range (LRA), and true peak bounds."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}
    metrics: Optional[LoudnessMetrics] = None

    if not video_path.is_file():
        return (
            QaCheckResult(
                name="loudness_range",
                passed=False,
                errors=[f"Cannot check loudness; missing {video_path}"],
            ),
            None,
        )

    measure_fn = loudness_fn or measure_audio_loudness
    try:
        metrics = measure_fn(video_path)
    except Exception as exc:
        return (
            QaCheckResult(
                name="loudness_range",
                passed=False,
                errors=[f"Loudness measurement failed: {exc}"],
            ),
            None,
        )

    # Allow ±3.5 LUFS around target for natural spoken-news dynamics without clipping.
    target_lufs = cfg.channel.audio.target_lufs
    target_peak = cfg.channel.audio.true_peak_db
    min_lufs = target_lufs - 3.5
    max_lufs = target_lufs + 3.5
    details.update(
        {
            "integrated_lufs": metrics.integrated_lufs,
            "target_lufs": target_lufs,
            "lra_lu": metrics.lra_lu,
            "true_peak_dbfs": metrics.true_peak_dbfs,
        }
    )

    if not (min_lufs <= metrics.integrated_lufs <= max_lufs):
        errors.append(
            f"Integrated loudness {metrics.integrated_lufs:.1f} LUFS outside "
            f"[{min_lufs:.1f}, {max_lufs:.1f}] LUFS (target {target_lufs:.1f})"
        )
    if metrics.lra_lu > 15.0:
        errors.append(
            f"Loudness range LRA {metrics.lra_lu:.1f} LU exceeds 15.0 LU limit"
        )
    elif metrics.lra_lu > 11.0:
        warnings.append(f"Elevated loudness range LRA {metrics.lra_lu:.1f} LU")

    if metrics.true_peak_dbfs > 0.0:
        errors.append(
            f"Audio true peak {metrics.true_peak_dbfs:.1f} dBFS clips above 0.0"
        )
    elif metrics.true_peak_dbfs > target_peak:
        warnings.append(
            f"True peak {metrics.true_peak_dbfs:.1f} dBFS above "
            f"target {target_peak:.1f} dBFS"
        )

    return (
        QaCheckResult(
            name="loudness_range",
            passed=not errors,
            errors=errors,
            warnings=warnings,
            details=details,
        ),
        metrics,
    )
