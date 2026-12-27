"""Stage 3: Expressive Gemini TTS voiceover, DP silence splitting, and audio timing.

Reads an approved ``output/YYYY-MM-DD/script.json`` (``EpisodeScript``),
synthesizes mandatory Hinglish/Hindi narration (``hinglish_audio_en_text``,
``Puck`` or ``GEMINI_TTS_VOICE_ID``) via ``models.generate_content`` with strict
HTTP timeouts, ``429`` fail-fast handling, and 3-tier model fallback
(``gemini-3.8-flash-tts`` -> ``gemini-3.8-flash-lite-tts`` ->
``gemini-3.1-flash-tts-preview``).

Splits ``single_batch`` synthesis with dynamic-programming (DP) silence
splitting into per-beat WAV files, measures exact durations and RMS speech
windows, and writes ``output/YYYY-MM-DD/audio/timings.json``.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import wave
from array import array
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import imageio_ffmpeg
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    EpisodeScript,
    LanguageMode,
    NormalizedLanguageMode,
    ScriptBeat,
    TtsStrategy,
)
from src.scriptwriter import require_approved_script

_BATCH_PAUSE_MARKER = " <short pause> <short pause> "
DEFAULT_HINGLISH_STYLE_PROMPT = (
    "Natural Indian English-Hindi (Hinglish) news-anchor style, "
    "clear, confident, moderate pace; pronounce English words in English."
)
_RATE_RE = re.compile(r"rate=(\d+)", re.IGNORECASE)
_FFMPEG_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


class SpeechWindow(BaseModel):
    """Active speech interval inside a beat WAV based on RMS energy."""

    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    rms: float = Field(ge=0.0)


class BeatAudioTiming(BaseModel):
    """Measured WAV duration and active speech windows for a single beat."""

    model_config = ConfigDict(extra="forbid")

    beat_id: str
    story_id: Optional[str] = None
    audio_path: str
    duration_sec: float = Field(gt=0.0)
    sample_rate: int = Field(gt=0)
    channels: int = Field(gt=0)
    tts_model: str
    speech_windows: list[SpeechWindow] = Field(default_factory=list)


class TtsTimingsReport(BaseModel):
    """Detailed Stage 3 audio timing report saved to ``audio/timings.json``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=2, ge=1)
    run_date: date
    voice_id: str
    voice_style_prompt: Optional[str] = None
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    tts_strategy: TtsStrategy = "single_batch"
    total_duration_sec: float = Field(gt=0.0)
    full_audio_path: str
    beats: list[BeatAudioTiming] = Field(min_length=1)


# Signature: (text, voice_id, is_custom_voice_id, cfg) -> (wav_bytes, model_used)
TtsSynthesizer = Callable[[str, str, bool, AppConfig], tuple[bytes, str]]


def resolve_tts_voice(
    script: EpisodeScript,
    cfg: AppConfig,
    *,
    allow_english: bool = False,
) -> tuple[str, bool]:
    """Enforce mandatory Hindi narration and resolve active voice or voice_id.

    Returns ``(voice_identifier, is_custom_voice_id)``.
    """
    if script.language_mode != "hinglish_audio_en_text" and not allow_english:
        raise ValueError(
            "Mandatory Hindi/Hinglish audio rule violated: script language_mode is "
            f"{script.language_mode!r}; expected 'hinglish_audio_en_text' "
            "(pass allow_english=True only if explicitly requested by owner)."
        )

    custom_voice_id = cfg.env.get_secret("GEMINI_TTS_VOICE_ID")
    if custom_voice_id:
        return custom_voice_id, True

    if script.language_mode == "hinglish_audio_en_text":
        candidate = script.voice.strip()
        en_voice = cfg.channel.audio.tts_voice_en.strip()
        # Never accidentally synthesize Hinglish scripts with the English speaker.
        if not candidate or candidate == en_voice:
            return cfg.channel.audio.tts_voice_hi, False
        return candidate, False

    return (
        script.voice.strip() or cfg.channel.audio.tts_voice_en,
        False,
    )


def resolve_tts_style_prompt(
    script: EpisodeScript,
    cfg: AppConfig,
) -> Optional[str]:
    """Return the active TTS delivery style prompt, or ``None`` if unset."""
    if script.voice_style_prompt and script.voice_style_prompt.strip():
        return script.voice_style_prompt.strip()
    if script.language_mode == "hinglish_audio_en_text":
        configured = (cfg.channel.audio.tts_style_prompt or "").strip()
        return configured or DEFAULT_HINGLISH_STYLE_PROMPT
    return None


def _build_tts_contents(
    text: str,
    model_name: str,
    style_prompt: Optional[str],
) -> Any:
    """Attach delivery style cleanly without letting Gemini 3.8 read it aloud."""
    style = (style_prompt or "").strip()
    if not style:
        return text
    # Gemini 3.8 TTS treats plain text strictly as a verbatim transcript;
    # sustained style instructions must go in Part.speech_metadata.
    if model_name.startswith("gemini-3.8-"):
        return types.Content(
            role="user",
            parts=[
                types.Part(
                    text=text,
                    speech_metadata=types.SpeechMetadata(style=style),
                )
            ],
        )
    prefix = style if style.lower().startswith("read ") else f"Read in a {style}"
    return f"{prefix}\n\n{text}"


def build_tts_model_chain(cfg: AppConfig) -> list[str]:
    """Build ordered, deduplicated Gemini TTS fallback model list from config."""
    candidates = [
        cfg.channel.audio.tts_model.strip(),
        cfg.channel.audio.tts_draft_model.strip(),
        *(m.strip() for m in cfg.channel.audio.tts_fallback_models),
    ]
    chain: list[str] = []
    for model_name in candidates:
        if model_name and model_name not in chain:
            chain.append(model_name)
    return chain


def create_gemini_tts_client(
    cfg: AppConfig,
    timeout_sec: float = 30.0,
) -> genai.Client:
    """Create a ``google-genai`` client with strict HTTP timeout & 1 retry."""
    api_key = cfg.env.require_gemini_key()
    http_client = httpx.Client(timeout=timeout_sec)
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=max(1, int(timeout_sec * 1000)),
            # Single SDK attempt so 429/timeout falls back immediately to next tier.
            retry_options=types.HttpRetryOptions(attempts=1),
            httpx_client=http_client,
        ),
    )


def _parse_sample_rate(mime_type: Optional[str], default: int = 24000) -> int:
    """Extract PCM sample rate from a MIME string such as ``audio/l16;rate=24000``."""
    if not mime_type:
        return default
    match = _RATE_RE.search(mime_type)
    if not match:
        return default
    rate = int(match.group(1))
    return rate if rate > 0 else default


def ensure_wav_bytes(
    audio_bytes: bytes,
    mime_type: Optional[str] = None,
    *,
    default_sample_rate: int = 24000,
) -> bytes:
    """Normalize raw PCM or WAV payloads into a valid 16-bit mono RIFF WAV."""
    if not audio_bytes:
        raise ValueError("TTS response returned empty audio bytes")

    if audio_bytes[:4] == b"RIFF":
        with wave.open(io.BytesIO(audio_bytes), "rb") as reader:
            channels = reader.getnchannels()
            sampwidth = reader.getsampwidth()
            framerate = reader.getframerate()
            frames = reader.readframes(reader.getnframes())
        if sampwidth != 2:
            raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")
        if channels == 1:
            return audio_bytes
        mono = _downmix_to_mono(array("h", frames), channels)
        return _pcm_to_wav_bytes(mono, framerate)

    sample_rate = _parse_sample_rate(mime_type, default=default_sample_rate)
    if len(audio_bytes) % 2 != 0:
        # Drop any trailing odd byte so 16-bit PCM unpacking never raises ValueError.
        audio_bytes = audio_bytes[:-1]
    if not audio_bytes:
        raise ValueError("Raw PCM payload contained zero complete 16-bit samples")
    pcm = array("h")
    pcm.frombytes(audio_bytes)
    return _pcm_to_wav_bytes(pcm, sample_rate)


def _downmix_to_mono(samples: array, channels: int) -> array:
    """Downmix interleaved 16-bit PCM samples to mono."""
    if channels <= 1:
        return samples
    mono = array("h")
    total_frames = len(samples) // channels
    for idx in range(total_frames):
        base = idx * channels
        avg = sum(samples[base : base + channels]) // channels
        mono.append(max(-32768, min(32767, avg)))
    return mono


def _pcm_to_wav_bytes(samples: array, sample_rate: int) -> bytes:
    """Encode 16-bit mono PCM ``array('h')`` into RIFF WAV bytes."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(samples.tobytes())
    return buf.getvalue()


def _extract_audio_part(response: object) -> tuple[bytes, Optional[str]]:
    """Extract inline audio bytes and MIME type from a Gemini response."""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is None:
                continue
            raw_data = getattr(inline, "data", None)
            mime_type = getattr(inline, "mime_type", None)
            if isinstance(raw_data, (bytes, bytearray)) and raw_data:
                return bytes(raw_data), mime_type
            if isinstance(raw_data, str) and raw_data.strip():
                return base64.b64decode(raw_data), mime_type
    raise ValueError("Gemini TTS response contained no inline audio payload")


def _is_quota_or_rate_error(exc: Exception) -> bool:
    """Identify HTTP 429 / RESOURCE_EXHAUSTED quota errors for fail-fast fallback."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return True
    msg = str(exc).upper()
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg


def synthesize_speech_bytes(
    text: str,
    voice_id: str,
    is_custom_voice_id: bool,
    cfg: AppConfig,
    *,
    style_prompt: Optional[str] = None,
    client: Optional[genai.Client] = None,
    models: Optional[list[str]] = None,
    timeout_sec: float = 30.0,
) -> tuple[bytes, str]:
    """Synthesize speech with 3-tier fallback, strict timeout, and 429 fail-fast."""
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("Cannot synthesize empty TTS text")

    active_client = client or create_gemini_tts_client(cfg, timeout_sec=timeout_sec)
    model_chain = models or build_tts_model_chain(cfg)

    if is_custom_voice_id:
        voice_cfg = types.VoiceConfig(voice=voice_id)
    else:
        voice_cfg = types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_id)
        )

    gen_config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=voice_cfg),
    )

    errors: list[str] = []
    for model_name in model_chain:
        try:
            contents = _build_tts_contents(cleaned, model_name, style_prompt)
            response = active_client.models.generate_content(
                model=model_name,
                contents=contents,
                config=gen_config,
            )
            raw_bytes, mime_type = _extract_audio_part(response)
            wav_bytes = ensure_wav_bytes(raw_bytes, mime_type)
            return wav_bytes, model_name
        except Exception as exc:
            tag = "429/quota" if _is_quota_or_rate_error(exc) else type(exc).__name__
            errors.append(f"{model_name} ({tag}): {exc}")

    raise RuntimeError(
        "All Gemini TTS fallback models failed:\n- " + "\n- ".join(errors)
    )


def read_wav_pcm(wav_path: Path) -> tuple[array, int, int]:
    """Read a WAV file into mono 16-bit PCM samples, sample rate, and channels."""
    if not wav_path.is_file():
        raise FileNotFoundError(f"WAV file not found: {wav_path}")
    with wave.open(str(wav_path), "rb") as reader:
        channels = reader.getnchannels()
        sampwidth = reader.getsampwidth()
        sample_rate = reader.getframerate()
        frames = reader.readframes(reader.getnframes())
    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sampwidth * 8}-bit")
    samples = array("h")
    samples.frombytes(frames)
    if channels > 1:
        samples = _downmix_to_mono(samples, channels)
    return samples, sample_rate, channels


def write_wav_pcm(wav_path: Path, samples: array, sample_rate: int) -> None:
    """Write 16-bit mono PCM samples to a WAV file."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(samples.tobytes())


def measure_wav_duration(wav_path: Path) -> float:
    """Measure exact duration in seconds of a WAV file via ``wave`` stdlib."""
    with wave.open(str(wav_path), "rb") as reader:
        frames = reader.getnframes()
        rate = reader.getframerate()
    if rate <= 0 or frames <= 0:
        raise ValueError(f"WAV file has zero playable duration: {wav_path}")
    return round(frames / float(rate), 4)


def probe_audio_duration(audio_path: Path) -> float:
    """Measure audio duration using ``wave`` for WAVs or ``ffprobe``/``ffmpeg``."""
    if audio_path.suffix.lower() == ".wav":
        return measure_wav_duration(audio_path)

    ffprobe_exe = shutil.which("ffprobe")
    if ffprobe_exe:
        proc = subprocess.run(
            [
                ffprobe_exe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return round(float(proc.stdout.strip()), 4)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = _FFMPEG_DUR_RE.search(proc.stderr)
    if match:
        hh, mm, ss = int(match.group(1)), int(match.group(2)), float(match.group(3))
        return round(hh * 3600 + mm * 60 + ss, 4)
    raise RuntimeError(f"Unable to probe audio duration for {audio_path}")


def _frame_rms_envelope(
    samples: array,
    sample_rate: int,
    frame_ms: int = 20,
    hop_ms: int = 20,
) -> tuple[list[float], int]:
    """Compute per-frame RMS energy across 16-bit PCM samples."""
    frame_len = max(1, int(sample_rate * frame_ms / 1000))
    hop_len = max(1, int(sample_rate * hop_ms / 1000))
    if not samples:
        return [], hop_len

    envelope: list[float] = []
    total = len(samples)
    pos = 0
    while pos < total:
        end = min(total, pos + frame_len)
        window = samples[pos:end]
        sq_sum = sum(float(s) * float(s) for s in window)
        envelope.append(math.sqrt(sq_sum / len(window)))
        if end == total:
            break
        pos += hop_len
    return envelope, hop_len


def detect_speech_windows(
    wav_path: Path,
    *,
    frame_ms: int = 25,
    hop_ms: int = 10,
    min_speech_ms: int = 80,
    merge_gap_ms: int = 120,
) -> list[SpeechWindow]:
    """Detect active speech windows from a WAV file's RMS energy envelope."""
    samples, sample_rate, _ = read_wav_pcm(wav_path)
    envelope, hop_len = _frame_rms_envelope(
        samples, sample_rate, frame_ms=frame_ms, hop_ms=hop_ms
    )
    if not envelope:
        return []

    peak_rms = max(envelope)
    if peak_rms <= 0.0:
        return []
    threshold = max(120.0, peak_rms * 0.08)
    hop_sec = hop_len / float(sample_rate)

    raw_windows: list[tuple[int, int]] = []
    in_speech = False
    start_idx = 0
    for idx, val in enumerate(envelope):
        if val >= threshold and not in_speech:
            in_speech = True
            start_idx = idx
        elif val < threshold and in_speech:
            in_speech = False
            raw_windows.append((start_idx, idx))
    if in_speech:
        raw_windows.append((start_idx, len(envelope)))

    if not raw_windows:
        # Fall back to the full clip so caption sync always has at least one window.
        return [
            SpeechWindow(
                start_sec=0.0,
                end_sec=round(len(samples) / float(sample_rate), 4),
                rms=round(peak_rms, 2),
            )
        ]

    merge_frames = max(1, int(merge_gap_ms / hop_ms))
    merged: list[tuple[int, int]] = [raw_windows[0]]
    for start_i, end_i in raw_windows[1:]:
        prev_start, prev_end = merged[-1]
        if start_i - prev_end <= merge_frames:
            merged[-1] = (prev_start, end_i)
        else:
            merged.append((start_i, end_i))

    min_frames = max(1, int(min_speech_ms / hop_ms))
    total_sec = len(samples) / float(sample_rate)
    windows: list[SpeechWindow] = []
    for start_i, end_i in merged:
        if end_i - start_i < min_frames and len(merged) > 1:
            continue
        seg_rms = sum(envelope[start_i:end_i]) / max(1, end_i - start_i)
        windows.append(
            SpeechWindow(
                start_sec=round(start_i * hop_sec, 4),
                end_sec=round(min(total_sec, end_i * hop_sec), 4),
                rms=round(seg_rms, 2),
            )
        )
    return windows


def split_pcm_by_dp_silences(
    samples: array,
    sample_rate: int,
    segment_texts: list[str],
    *,
    min_segment_sec: float = 0.5,
    hop_ms: int = 20,
) -> list[array]:
    """Split a batched 16-bit mono PCM array at optimal DP silence valleys.

    Uses an ``O(K * M)`` prefix-min dynamic program over ``20 ms`` RMS frames,
    combining silence-valley energy cost with proportional spoken-text position
    guidance so cuts land inside ``<short pause>`` gaps without clipping speech.
    """
    k = len(segment_texts)
    if k <= 0:
        raise ValueError("segment_texts must contain at least one segment")
    if k == 1:
        return [samples]

    envelope, hop_len = _frame_rms_envelope(
        samples, sample_rate, frame_ms=hop_ms, hop_ms=hop_ms
    )
    m = len(envelope)
    if m < k * 2:
        # Degenerate ultra-short buffer fallback: split uniformly by samples.
        step = max(1, len(samples) // k)
        cuts = [i * step for i in range(1, k)]
        return _slice_pcm_at_indices(samples, cuts)

    peak_rms = max(envelope) or 1.0
    norm_energy = [val / peak_rms for val in envelope]
    # Smooth over +/-2 frames (100ms) and +/-4 frames (180ms) so DP rejects
    # active speech and prefers true inter-beat <short pause> gaps over brief dips.
    smooth_energy = [
        sum(norm_energy[max(0, idx - 2) : min(m, idx + 3)])
        / float(min(m, idx + 3) - max(0, idx - 2))
        for idx in range(m)
    ]
    wide_energy = [
        sum(norm_energy[max(0, idx - 4) : min(m, idx + 5)])
        / float(min(m, idx + 5) - max(0, idx - 4))
        for idx in range(m)
    ]

    # Minimum spacing between consecutive split points in envelope frames.
    hop_sec = hop_len / float(sample_rate)
    min_gap = max(1, int(min_segment_sec / hop_sec))
    if min_gap * k >= m:
        min_gap = max(1, (m - 1) // k)

    weights = [max(4, len(" ".join(t.split()))) for t in segment_texts]
    total_weight = float(sum(weights))
    expected_frames = [w / total_weight * m for w in weights]
    targets: list[float] = []
    running = 0.0
    for ef in expected_frames[:-1]:
        running += ef
        targets.append(running)

    avg_seg_frames = max(4.0, m / float(k))
    inf = 1e18

    num_cuts = k - 1
    dp = [[inf] * m for _ in range(num_cuts)]
    back = [[-1] * m for _ in range(num_cuts)]

    def _silence_cost(frame_idx: int) -> float:
        return (smooth_energy[frame_idx] ** 2) * 300.0 + (
            wide_energy[frame_idx] ** 2
        ) * 120.0

    def _seg_cost(seg_len: float, exp_len: float) -> float:
        diff = (seg_len - exp_len) / max(4.0, exp_len)
        return 0.1 * (diff * diff)

    def _glob_cost(cut_idx: int, frame_idx: int) -> float:
        diff = (frame_idx - targets[cut_idx]) / avg_seg_frames
        return 0.3 * (diff * diff)

    for c in range(min_gap, m - min_gap * num_cuts):
        dp[0][c] = (
            _silence_cost(c)
            + _seg_cost(float(c), expected_frames[0])
            + (_glob_cost(0, c))
        )

    for layer in range(1, num_cuts):
        lo = min_gap * (layer + 1)
        hi = m - min_gap * (num_cuts - layer)
        max_span = max(min_gap + 10, int(expected_frames[layer] * 3.0))
        for c in range(lo, hi):
            p_lo = max(min_gap * layer, c - max_span)
            p_hi = c - min_gap + 1
            sc = _silence_cost(c)
            gc = _glob_cost(layer, c)
            best_val = inf
            best_pos = -1
            for p in range(p_lo, p_hi):
                prev_val = dp[layer - 1][p]
                if prev_val >= inf * 0.5:
                    continue
                val = (
                    prev_val + sc + gc + _seg_cost(float(c - p), expected_frames[layer])
                )
                if val < best_val:
                    best_val = val
                    best_pos = p
            if best_pos == -1 and p_lo > min_gap * layer:
                for p in range(min_gap * layer, p_lo):
                    prev_val = dp[layer - 1][p]
                    if prev_val >= inf * 0.5:
                        continue
                    val = (
                        prev_val
                        + sc
                        + gc
                        + _seg_cost(float(c - p), expected_frames[layer])
                    )
                    if val < best_val:
                        best_val = val
                        best_pos = p
            dp[layer][c] = best_val
            back[layer][c] = best_pos

    last_layer = num_cuts - 1
    best_last = min(
        range(m),
        key=lambda idx: dp[last_layer][idx]
        + _seg_cost(float(m - idx), expected_frames[-1]),
    )
    if dp[last_layer][best_last] >= inf * 0.5:
        # Fall back to proportional text targets if no valid frame chain existed.
        cut_frames = [int(round(t)) for t in targets]
    else:
        cut_frames = [0] * num_cuts
        curr = best_last
        for layer in range(last_layer, -1, -1):
            cut_frames[layer] = curr
            curr = back[layer][curr]

    sample_cuts = [max(1, min(len(samples) - 1, cf * hop_len)) for cf in cut_frames]
    return _slice_pcm_at_indices(samples, sample_cuts)


def trim_pcm_silence(
    samples: array,
    sample_rate: int,
    *,
    lead_sec: float = 0.06,
    tail_sec: float = 0.10,
    hop_ms: int = 10,
) -> array:
    """Trim excess leading/trailing silence while preserving a crisp natural breath."""
    if not samples or sample_rate <= 0:
        return samples
    envelope, hop_len = _frame_rms_envelope(
        samples, sample_rate, frame_ms=20, hop_ms=hop_ms
    )
    if not envelope:
        return samples
    peak_rms = max(envelope)
    if peak_rms <= 0.0:
        return samples
    threshold = max(120.0, peak_rms * 0.08)
    active = [idx for idx, val in enumerate(envelope) if val >= threshold]
    if not active:
        return samples

    lead_samples = int(round(max(0.0, lead_sec) * sample_rate))
    tail_samples = int(round(max(0.0, tail_sec) * sample_rate))
    start_sample = max(0, active[0] * hop_len - lead_samples)
    end_sample = min(len(samples), (active[-1] + 1) * hop_len + tail_samples)
    if end_sample <= start_sample + int(0.05 * sample_rate):
        # Refuse to trim down below 50 ms so quiet clips aren't wiped out.
        return samples
    return samples[start_sample:end_sample]


def _slice_pcm_at_indices(samples: array, cut_indices: list[int]) -> list[array]:
    """Slice a PCM array at sorted sample indices."""
    segments: list[array] = []
    prev = 0
    for idx in cut_indices:
        clamped = max(prev + 1, min(len(samples) - 1, idx))
        segments.append(samples[prev:clamped])
        prev = clamped
    segments.append(samples[prev:])
    return segments


def group_beats_into_batches(
    beats: list[ScriptBeat],
    *,
    strategy: TtsStrategy = "single_batch",
    max_chars_per_batch: int = 1800,
    max_beats_per_batch: int = 18,
) -> list[list[ScriptBeat]]:
    """Group script beats into TTS API call batches."""
    if not beats:
        return []
    if strategy == "per_segment":
        return [[beat] for beat in beats]

    batches: list[list[ScriptBeat]] = []
    current: list[ScriptBeat] = []
    current_chars = 0

    for beat in beats:
        text_len = len((beat.tts_text or beat.narration).strip())
        would_exceed = current and (
            current_chars + text_len > max_chars_per_batch
            or len(current) >= max_beats_per_batch
        )
        if would_exceed:
            batches.append(current)
            current = []
            current_chars = 0
        current.append(beat)
        current_chars += text_len

    if current:
        batches.append(current)
    return batches


def concat_beat_wavs(
    beat_wav_paths: list[tuple[ScriptBeat, Path]],
    output_path: Path,
    *,
    gap_between_beats_sec: float = 0.15,
    gap_between_stories_sec: float = 0.45,
) -> float:
    """Concatenate per-beat WAVs into ``narration_full.wav`` with story/beat gaps."""
    if not beat_wav_paths:
        raise ValueError("No beat WAV paths provided for concatenation")

    merged = array("h")
    target_rate: Optional[int] = None
    prev_story_id: Optional[str] = None

    for idx, (beat, wav_path) in enumerate(beat_wav_paths):
        samples, sample_rate, _ = read_wav_pcm(wav_path)
        if target_rate is None:
            target_rate = sample_rate
        elif sample_rate != target_rate:
            raise ValueError(
                f"Sample rate mismatch in {wav_path.name}: "
                f"{sample_rate} != {target_rate}"
            )

        if idx > 0:
            is_new_story = beat.story_id != prev_story_id
            gap_sec = gap_between_stories_sec if is_new_story else gap_between_beats_sec
            pad_samples = int(round(gap_sec * target_rate))
            if pad_samples > 0:
                merged.extend([0] * pad_samples)

        merged.extend(samples)
        prev_story_id = beat.story_id

    assert target_rate is not None
    write_wav_pcm(output_path, merged, target_rate)
    return measure_wav_duration(output_path)


_TTS_CACHE_VERSION = 2


def _beat_tts_fingerprint(
    beat: ScriptBeat,
    voice_id: str,
    language_mode: LanguageMode,
    *,
    style_prompt: Optional[str] = None,
    is_custom_voice_id: bool = False,
    model_chain: Optional[list[str]] = None,
) -> str:
    """Compute a versioned SHA-256 hash for a beat's text and synthesis settings."""
    payload = {
        "cache_version": _TTS_CACHE_VERSION,
        "beat_id": beat.beat_id,
        "text": (beat.tts_text or beat.narration).strip(),
        "voice_id": voice_id,
        "is_custom_voice_id": is_custom_voice_id,
        "language_mode": language_mode,
        "style_prompt": (style_prompt or "").strip(),
        "model_chain": list(model_chain or ()),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _load_tts_cache(cache_path: Path) -> dict[str, dict[str, Any]]:
    """Load cached beat fingerprints from ``audio/tts_cache.json`` if valid."""
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}
    return {}


def _save_tts_cache(cache_path: Path, cache: dict[str, dict[str, Any]]) -> None:
    """Persist per-beat TTS fingerprint cache safely."""
    cache_path.write_text(
        json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _try_reuse_cached_beat(
    beat: ScriptBeat,
    audio_dir: Path,
    fingerprint: str,
    cache_entry: Optional[dict[str, Any]],
) -> Optional[tuple[Path, BeatAudioTiming]]:
    """Return cached WAV path and timing when fingerprint and WAV match."""
    if not cache_entry or cache_entry.get("fingerprint") != fingerprint:
        return None
    beat_wav = audio_dir / f"{beat.beat_id}.wav"
    if not beat_wav.is_file():
        return None
    try:
        _, sample_rate, channels = read_wav_pcm(beat_wav)
        duration_sec = measure_wav_duration(beat_wav)
        windows = detect_speech_windows(beat_wav)
    except (OSError, ValueError, wave.Error):
        return None
    timing = BeatAudioTiming(
        beat_id=beat.beat_id,
        story_id=beat.story_id,
        audio_path=str(beat_wav),
        duration_sec=duration_sec,
        sample_rate=sample_rate,
        channels=channels,
        tts_model=str(cache_entry.get("tts_model") or "cached"),
        speech_windows=windows,
    )
    return beat_wav, timing


def generate_tts_for_episode(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    strategy: TtsStrategy = "single_batch",
    allow_unapproved: bool = False,
    allow_english: bool = False,
    force: bool = False,
    client: Optional[genai.Client] = None,
    synthesizer: Optional[TtsSynthesizer] = None,
) -> tuple[TtsTimingsReport, Path]:
    """Run Stage 3 TTS generation, DP silence splitting, and ``audio/timings.json``."""
    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)

    voice_id, is_custom_voice_id = resolve_tts_voice(
        script, cfg, allow_english=allow_english
    )
    style_prompt = resolve_tts_style_prompt(script, cfg)
    target_dir = output_dir or script_path.parent
    audio_dir = target_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    synth_fn: TtsSynthesizer
    if synthesizer is not None:
        synth_fn = synthesizer
    else:

        def _default_synth(
            text: str, v_id: str, is_custom: bool, app_cfg: AppConfig
        ) -> tuple[bytes, str]:
            return synthesize_speech_bytes(
                text,
                v_id,
                is_custom,
                app_cfg,
                style_prompt=style_prompt,
                client=client,
            )

        synth_fn = _default_synth

    cache_path = audio_dir / "tts_cache.json"
    cache = {} if force else _load_tts_cache(cache_path)
    model_chain = build_tts_model_chain(cfg)
    fingerprints = {
        b.beat_id: _beat_tts_fingerprint(
            b,
            voice_id,
            script.language_mode,
            style_prompt=style_prompt,
            is_custom_voice_id=is_custom_voice_id,
            model_chain=model_chain,
        )
        for b in script.beats
    }
    resolved: dict[str, tuple[Path, BeatAudioTiming]] = {}
    uncached_beats: list[ScriptBeat] = []

    for beat in script.beats:
        reused = (
            None
            if force
            else _try_reuse_cached_beat(
                beat,
                audio_dir,
                fingerprints[beat.beat_id],
                cache.get(beat.beat_id),
            )
        )
        if reused is not None:
            resolved[beat.beat_id] = reused
        else:
            uncached_beats.append(beat)

    batches = group_beats_into_batches(uncached_beats, strategy=strategy)

    for batch_idx, batch in enumerate(batches):
        texts = [(b.tts_text or b.narration).strip() for b in batch]
        combined_text = _BATCH_PAUSE_MARKER.join(texts)
        wav_bytes, used_model = synth_fn(
            combined_text, voice_id, is_custom_voice_id, cfg
        )

        batch_wav_path = audio_dir / f"batch_{batch_idx:02d}.wav"
        batch_wav_path.write_bytes(wav_bytes)
        samples, sample_rate, _ = read_wav_pcm(batch_wav_path)

        if len(batch) == 1:
            segments = [samples]
        else:
            segments = split_pcm_by_dp_silences(samples, sample_rate, texts)

        for beat, seg_samples in zip(batch, segments):
            trimmed_samples = trim_pcm_silence(seg_samples, sample_rate)
            beat_wav = audio_dir / f"{beat.beat_id}.wav"
            write_wav_pcm(beat_wav, trimmed_samples, sample_rate)
            duration_sec = measure_wav_duration(beat_wav)
            windows = detect_speech_windows(beat_wav)
            timing = BeatAudioTiming(
                beat_id=beat.beat_id,
                story_id=beat.story_id,
                audio_path=str(beat_wav),
                duration_sec=duration_sec,
                sample_rate=sample_rate,
                channels=1,
                tts_model=used_model,
                speech_windows=windows,
            )
            resolved[beat.beat_id] = (beat_wav, timing)
            cache[beat.beat_id] = {
                "cache_version": _TTS_CACHE_VERSION,
                "fingerprint": fingerprints[beat.beat_id],
                "tts_model": used_model,
            }
        # Save cache after each batch so completed audio survives mid-run failures.
        _save_tts_cache(cache_path, cache)

    if len(resolved) == len(script.beats) and not cache_path.is_file():
        _save_tts_cache(cache_path, cache)

    beat_wav_paths: list[tuple[ScriptBeat, Path]] = []
    beat_timings: list[BeatAudioTiming] = []
    for beat in script.beats:
        beat_wav, timing = resolved[beat.beat_id]
        beat_wav_paths.append((beat, beat_wav))
        beat_timings.append(timing)

    full_audio_path = audio_dir / "narration_full.wav"
    total_duration_sec = concat_beat_wavs(
        beat_wav_paths,
        full_audio_path,
        gap_between_beats_sec=cfg.channel.audio.gap_between_beats_sec,
        gap_between_stories_sec=cfg.channel.audio.gap_between_stories_sec,
    )

    timings_report = TtsTimingsReport(
        run_date=script.run_date,
        voice_id=voice_id,
        voice_style_prompt=style_prompt,
        language_mode=script.language_mode,
        tts_strategy=strategy,
        total_duration_sec=total_duration_sec,
        full_audio_path=str(full_audio_path),
        beats=beat_timings,
    )
    timings_path = audio_dir / "timings.json"
    timings_path.write_text(timings_report.model_dump_json(indent=2), encoding="utf-8")
    return timings_report, timings_path


def main() -> None:
    """CLI entrypoint for Stage 3 TTS voiceover and timing generation."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 3: Gemini TTS voiceover & audio timing"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--strategy",
        choices=("single_batch", "per_segment"),
        default="single_batch",
        help="Batching strategy: single_batch (with DP split) or per_segment",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Allow running on script.json before human approval (dev testing only)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-synthesis even when cached beat WAVs match script.json",
    )
    args = parser.parse_args()

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    script_path = episode_dir / "script.json"

    report, timings_path = generate_tts_for_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        strategy=args.strategy,
        allow_unapproved=args.allow_unapproved,
        force=args.force,
    )
    print(
        f"Generated {len(report.beats)} beat WAVs "
        f"(total {report.total_duration_sec:.2f}s, voice={report.voice_id}) "
        f"-> {timings_path}"
    )


if __name__ == "__main__":
    main()
