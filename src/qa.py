"""Stage 6 (Task 6.2): Automated pre-publish QA checks for rendered episodes.

Validates final deliverables under ``output/YYYY-MM-DD/`` before scheduled
YouTube upload:
  1. Stream & artifact integrity (``final.mp4`` video/audio codecs, resolution,
     decode check, ``thumbnail.png``, ``captions.srt``, ``metadata.json``)
  2. Loudness range & true peak via ``ffmpeg`` ``ebur128`` filter
  3. Duration sanity (manifest vs probed stream, beat bounds, Hindi audio)
  4. Fact-grounding & source citations (approved script, per-beat source URLs,
     visual asset licenses/paths, and YouTube description source credits)
"""

from __future__ import annotations

import argparse
import re
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

import imageio_ffmpeg
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import EpisodeManifest, EpisodeScript, StylePreset, VisualsManifest
from src.scriptwriter import (
    _META_EXCLUSION_RE,
    EpisodeMetadata,
    verify_script_grounding,
)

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
_PLACEHOLDER_SOURCES = {"unknown", "n/a", "na", "none", "todo", "tbd", "-"}
_NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_WORD_NUM_TOKEN_RE = re.compile(r"[a-z]+")
_WORD_UNITS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_WORD_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


def _extract_word_numbers(text: str) -> set[str]:
    """Parse spelled-out English numbers (incl. compounds and 'point' decimals)."""
    low = text.lower()
    found: set[str] = set()
    if "round-the-clock" in low or "round the clock" in low:
        found.add("24")
    tokens = _WORD_NUM_TOKEN_RE.findall(low)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok not in _WORD_UNITS and tok not in _WORD_TENS:
            i += 1
            continue
        val = _WORD_UNITS[tok] if tok in _WORD_UNITS else _WORD_TENS[tok]
        j = i + 1
        if tok in _WORD_TENS and j < len(tokens) and tokens[j] in _WORD_UNITS:
            if _WORD_UNITS[tokens[j]] < 10:
                val += _WORD_UNITS[tokens[j]]
                j += 1
        if j < len(tokens) and tokens[j] == "hundred" and 0 < val < 100:
            val *= 100
            j += 1
            if j < len(tokens) and tokens[j] == "and":
                j += 1
            if j < len(tokens) and tokens[j] in _WORD_TENS:
                val += _WORD_TENS[tokens[j]]
                j += 1
                if j < len(tokens) and tokens[j] in _WORD_UNITS:
                    if _WORD_UNITS[tokens[j]] < 10:
                        val += _WORD_UNITS[tokens[j]]
                        j += 1
            elif j < len(tokens) and tokens[j] in _WORD_UNITS:
                val += _WORD_UNITS[tokens[j]]
                j += 1
        if j + 1 < len(tokens) and tokens[j] == "point":
            frac_digits: list[str] = []
            k = j + 1
            while k < len(tokens) and tokens[k] in _WORD_UNITS:
                u = _WORD_UNITS[tokens[k]]
                if u >= 10:
                    break
                frac_digits.append(str(u))
                k += 1
            if frac_digits:
                found.add(f"{val}.{''.join(frac_digits)}".rstrip("0").rstrip("."))
                i = k
                continue
        found.add(str(val))
        i = j
    return found


def _extract_normalized_numbers(text: str) -> set[str]:
    """Extract digit and spelled-out English numeric tokens, normalized."""
    found: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace(",", "")
        if "." in cleaned:
            cleaned = cleaned.rstrip("0").rstrip(".")
        if cleaned:
            found.add(cleaned)
    found.update(_extract_word_numbers(text))
    return found


def _check_stat_card_numbers(
    script: EpisodeScript,
    warnings: list[str],
    details: dict[str, object],
) -> None:
    """Warn whenever a stat_card value disagrees with numbers in its beat text."""
    mismatches = 0
    for beat in script.beats:
        if beat.visual_type != "stat_card":
            continue
        stat_val = (
            beat.card.stat_value
            if beat.card and beat.card.stat_value
            else beat.stat_value
        )
        if not stat_val:
            continue
        card_nums = _extract_normalized_numbers(stat_val)
        if not card_nums:
            continue
        beat_nums = _extract_normalized_numbers(
            f"{beat.narration} {beat.english_text or ''}"
        )
        missing = sorted(card_nums - beat_nums)
        if missing:
            mismatches += 1
            warnings.append(
                f"Beat {beat.beat_id!r} stat_card value {stat_val!r} has number(s) "
                f"{', '.join(missing)} missing from narration/english_text"
            )
    details["stat_card_mismatches"] = mismatches


class StreamProbeInfo(BaseModel):
    """Parsed stream and decode summary for a rendered MP4."""

    model_config = ConfigDict(extra="forbid")

    video_codec: Optional[str] = None
    width: int = 0
    height: int = 0
    fps: float = 0.0
    audio_codec: Optional[str] = None
    sample_rate: int = 0
    channel_layout: Optional[str] = None
    duration_sec: float = 0.0
    decode_errors: list[str] = Field(default_factory=list)


class LoudnessMetrics(BaseModel):
    """EBU R128 loudness measurements for a rendered MP4."""

    model_config = ConfigDict(extra="forbid")

    integrated_lufs: float
    lra_lu: float
    true_peak_dbfs: float


class QaCheckResult(BaseModel):
    """Outcome of a single pre-publish QA check group."""

    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    details: dict[str, object] = Field(default_factory=dict)


class PrePublishQaReport(BaseModel):
    """Complete pre-publish QA report written to ``qa_report.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: Optional[date] = None
    episode_dir: str
    passed: bool
    strict_approved: bool = True
    checks: list[QaCheckResult] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stream_info: Optional[StreamProbeInfo] = None
    loudness: Optional[LoudnessMetrics] = None


StreamProbeFn = Callable[[Path, bool], StreamProbeInfo]
LoudnessFn = Callable[[Path], LoudnessMetrics]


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


def check_duration_sanity(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    stream_info: Optional[StreamProbeInfo] = None,
    allow_english: bool = False,
) -> QaCheckResult:
    """Validate manifest/stream duration parity, beat pacing, and Hindi audio."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}

    manifest_path = episode_dir / "manifest.json"
    if not manifest_path.is_file():
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=[f"Missing manifest.json at {manifest_path}"],
        )

    try:
        manifest = EpisodeManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=[f"Invalid manifest.json: {exc}"],
        )

    if manifest.language_mode != "hinglish_audio_en_text" and not allow_english:
        errors.append(
            f"Mandatory Hindi/Hinglish audio rule violated in manifest: "
            f"{manifest.language_mode!r}"
        )

    if not manifest.beats:
        errors.append("manifest.json contains zero beats")
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=errors,
            details=details,
        )

    beat_max_sec = cfg.channel.video.beat_max_sec
    beat_sum = 0.0
    for timing in manifest.beats:
        beat_sum += timing.duration_sec
        if not Path(timing.audio_path).is_file():
            errors.append(
                f"Beat {timing.beat_id!r} missing audio file {timing.audio_path}"
            )
        if timing.duration_sec < 0.4:
            errors.append(
                f"Beat {timing.beat_id!r} too short ({timing.duration_sec:.2f}s)"
            )
        elif timing.duration_sec > 25.0:
            errors.append(
                f"Beat {timing.beat_id!r} too long ({timing.duration_sec:.2f}s)"
            )
        elif timing.duration_sec > beat_max_sec:
            warnings.append(
                f"Beat {timing.beat_id!r} long visual hold "
                f"({timing.duration_sec:.2f}s > {beat_max_sec:g}s)"
            )

    total_sec = manifest.total_duration_sec
    if total_sec is None or total_sec <= 0.0:
        errors.append("manifest.total_duration_sec is missing or non-positive")
        total_sec = beat_sum

    details["manifest_duration_sec"] = round(total_sec, 2)
    details["beat_count"] = len(manifest.beats)
    details["beat_audio_sum_sec"] = round(beat_sum, 2)

    if total_sec < 15.0:
        errors.append(f"Episode duration {total_sec:.2f}s is below 15.0s minimum")
    max_sec = 180.0 if manifest.style_preset == "mews_9x16" else 1800.0
    if total_sec > max_sec:
        errors.append(
            f"Episode duration {total_sec:.2f}s exceeds {max_sec:.0f}s "
            f"limit for {manifest.style_preset}"
        )
    elif manifest.style_preset == "mews_9x16" and total_sec > 60.0:
        warnings.append(
            f"Shorts duration {total_sec:.2f}s exceeds 60s YouTube Shorts cap"
        )

    if stream_info is not None and stream_info.duration_sec > 0.0:
        delta = abs(stream_info.duration_sec - total_sec)
        # Allow minor AAC/container padding (at least 2.5s or 5% of total runtime).
        tolerance = max(2.5, 0.05 * total_sec)
        details["probed_duration_sec"] = stream_info.duration_sec
        details["duration_delta_sec"] = round(delta, 2)
        if delta > tolerance:
            errors.append(
                f"MP4 duration {stream_info.duration_sec:.2f}s diverges from "
                f"manifest {total_sec:.2f}s by {delta:.2f}s"
            )

    return QaCheckResult(
        name="duration_sanity",
        passed=not errors,
        errors=errors,
        warnings=warnings,
        details=details,
    )


def check_source_citations(
    episode_dir: Path,
    *,
    allow_unapproved: bool = False,
    max_stories: Optional[int] = None,
) -> QaCheckResult:
    """Verify script approval, beat source citations, assets, and description."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}

    script_path = episode_dir / "script.json"
    if not script_path.is_file():
        return QaCheckResult(
            name="source_citations",
            passed=False,
            errors=[f"Missing script.json at {script_path}"],
        )

    try:
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return QaCheckResult(
            name="source_citations",
            passed=False,
            errors=[f"Invalid script.json: {exc}"],
        )

    details["approved"] = script.approved
    details["stories_used"] = len(script.stories_used)
    if max_stories is not None and len(script.stories_used) > max_stories:
        errors.append(
            f"script.json has {len(script.stories_used)} stories, "
            f"exceeding max_stories={max_stories}"
        )
    if not script.approved:
        msg = "script.json has approved=False (human QA sign-off required)"
        if allow_unapproved:
            warnings.append(msg)
        else:
            errors.append(msg)

    stories_path = episode_dir / "stories.json"
    # Preset subdirs (e.g. output/YYYY-MM-DD/instagram/) share the parent stories.json.
    if not stories_path.is_file() and episode_dir.parent.name != "output":
        parent_stories = episode_dir.parent / "stories.json"
        if parent_stories.is_file():
            stories_path = parent_stories

    errors.extend(
        verify_script_grounding(
            script, stories_path if stories_path.is_file() else None
        )
    )
    _check_stat_card_numbers(script, warnings, details)
    if not stories_path.is_file():
        warnings.append("stories.json not found; skipped cross-file URL check")

    beat_by_id = {b.beat_id: b for b in script.beats}
    for beat in script.beats:
        if beat.section in {"story", "context"}:
            src_label = beat.on_screen_source.strip().lower()
            if src_label in _PLACEHOLDER_SOURCES:
                errors.append(
                    f"Beat {beat.beat_id!r} has placeholder on_screen_source "
                    f"{beat.on_screen_source!r}"
                )

    manifest_path = episode_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = EpisodeManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
            manifest_ids = {t.beat_id for t in manifest.beats}
            for beat in script.beats:
                if beat.beat_id not in manifest_ids:
                    errors.append(f"Beat {beat.beat_id!r} missing from manifest.json")
            for timing in manifest.beats:
                va = timing.visual_asset
                if not Path(va.local_path).is_file():
                    errors.append(
                        f"Beat {timing.beat_id!r} missing visual {va.local_path}"
                    )
                s_beat = beat_by_id.get(timing.beat_id)
                if s_beat and s_beat.section in {"story", "context"}:
                    if va.story_source_url is None:
                        errors.append(
                            f"Beat {timing.beat_id!r} visual missing "
                            "story_source_url"
                        )
                    if (
                        s_beat.visual_type == "stock_photo"
                        and va.provider == "local_card"
                    ):
                        warnings.append(
                            f"Beat {timing.beat_id!r} used local_card fallback "
                            "instead of stock photo"
                        )
        except Exception as exc:
            errors.append(f"Invalid manifest.json during citation check: {exc}")

    meta_path = episode_dir / "metadata.json"
    if meta_path.is_file():
        try:
            meta = EpisodeMetadata.model_validate_json(
                meta_path.read_text(encoding="utf-8")
            )
            for ref in script.stories_used:
                if str(ref.url) not in meta.description:
                    errors.append(
                        f"metadata.json description missing source URL for "
                        f"{ref.story_id!r}"
                    )
            for field_text in (meta.title, meta.description):
                if _META_EXCLUSION_RE.search(field_text):
                    errors.append(
                        "metadata.json contains forbidden meta-exclusion copy"
                    )
        except Exception as exc:
            errors.append(f"Invalid metadata.json during citation check: {exc}")

    visuals_path = episode_dir / "visuals" / "visuals.json"
    if visuals_path.is_file():
        try:
            visuals_manifest = VisualsManifest.model_validate_json(
                visuals_path.read_text(encoding="utf-8")
            )
            if visuals_manifest.vision_qa_checked is not None:
                details["vision_qa_checked"] = visuals_manifest.vision_qa_checked
            if visuals_manifest.vision_qa_cache_hits is not None:
                details["vision_qa_cache_hits"] = visuals_manifest.vision_qa_cache_hits
            if visuals_manifest.vision_qa_unavailable_count is not None:
                unavail = visuals_manifest.vision_qa_unavailable_count
                details["vision_qa_unavailable_count"] = unavail
                if unavail > 0:
                    warnings.append(
                        f"Vision QA was unavailable for {unavail} check(s); "
                        "affected beats fell back to verified same-story photos "
                        "or branded cards"
                    )
        except Exception as exc:
            warnings.append(f"Could not read visuals/visuals.json QA counters: {exc}")

    return QaCheckResult(
        name="source_citations",
        passed=not errors,
        errors=errors,
        warnings=warnings,
        details=details,
    )


def run_prepublish_qa(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    allow_unapproved: bool = False,
    allow_english: bool = False,
    verify_decode: bool = True,
    preset_override: Optional[StylePreset] = None,
    write_report: bool = True,
    stream_probe_fn: Optional[StreamProbeFn] = None,
    loudness_fn: Optional[LoudnessFn] = None,
) -> tuple[PrePublishQaReport, Path]:
    """Run all automated pre-publish QA checks and save ``qa_report.json``."""
    stream_res, stream_info = check_stream_integrity(
        episode_dir,
        cfg,
        preset_override=preset_override,
        verify_decode=verify_decode,
        stream_probe_fn=stream_probe_fn,
    )
    loudness_res, loudness = check_loudness_range(
        episode_dir / "final.mp4",
        cfg,
        loudness_fn=loudness_fn,
    )
    duration_res = check_duration_sanity(
        episode_dir,
        cfg,
        stream_info=stream_info,
        allow_english=allow_english,
    )
    citation_res = check_source_citations(
        episode_dir,
        allow_unapproved=allow_unapproved,
        max_stories=cfg.channel.channel.stories_per_episode,
    )

    checks = [stream_res, loudness_res, duration_res, citation_res]
    all_errors = [err for chk in checks for err in chk.errors]
    all_warnings = [warn for chk in checks for warn in chk.warnings]

    parsed_date: Optional[date] = None
    try:
        parsed_date = date.fromisoformat(episode_dir.name)
    except ValueError:
        # Handle nested preset directories such as output/YYYY-MM-DD/instagram/.
        if episode_dir.parent.name not in {"", "output"}:
            try:
                parsed_date = date.fromisoformat(episode_dir.parent.name)
            except ValueError:
                parsed_date = None

    report = PrePublishQaReport(
        run_date=parsed_date,
        episode_dir=str(episode_dir),
        passed=all(chk.passed for chk in checks),
        strict_approved=not allow_unapproved,
        checks=checks,
        errors=all_errors,
        warnings=all_warnings,
        stream_info=stream_info,
        loudness=loudness,
    )

    report_path = episode_dir / "qa_report.json"
    if write_report:
        episode_dir.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report, report_path


def format_qa_report(report: PrePublishQaReport) -> str:
    """Format a human-readable summary of pre-publish QA results."""
    status = "PASS" if report.passed else "FAIL"
    lines = [f"=== PRE-PUBLISH QA ({status}): {report.episode_dir} ==="]
    for chk in report.checks:
        tag = "PASS" if chk.passed else "FAIL"
        lines.append(f"  [{tag}] {chk.name}")
        for err in chk.errors:
            lines.append(f"    ERROR: {err}")
        for warn in chk.warnings:
            lines.append(f"    WARN : {warn}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for ``python -m src.qa``."""
    parser = argparse.ArgumentParser(
        description="Stage 6 (Task 6.2): Automated pre-publish QA checker"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional explicit episode directory",
    )
    parser.add_argument(
        "--preset",
        choices=("briefing_16x9", "mews_9x16"),
        default=None,
        help="Optional video preset override",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Downgrade approved=False from error to warning (dev testing only)",
    )
    parser.add_argument(
        "--allow-english",
        action="store_true",
        help="Allow non-Hindi audio when owner explicitly overrode it",
    )
    parser.add_argument(
        "--skip-decode",
        action="store_true",
        help="Skip full MP4 packet decode pass for faster checks",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for standalone pre-publish QA verification."""
    args = build_arg_parser().parse_args(argv)
    cfg = load_config()
    if args.date:
        run_dt = date.fromisoformat(args.date)
    else:
        run_dt = datetime.now(resolve_timezone(cfg.channel.channel.timezone)).date()
    episode_dir = (
        Path(args.output_dir)
        if args.output_dir
        else cfg.project_root / "output" / run_dt.isoformat()
    )
    report, report_path = run_prepublish_qa(
        episode_dir,
        cfg,
        allow_unapproved=args.allow_unapproved,
        allow_english=args.allow_english,
        verify_decode=not args.skip_decode,
        preset_override=args.preset,  # type: ignore[arg-type]
    )
    print(format_qa_report(report))
    print(f"[qa] report -> {report_path}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
