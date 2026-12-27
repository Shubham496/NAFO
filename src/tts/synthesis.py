"""Gemini TTS client creation, PCM/WAV wrapping, and fallback synthesis."""

from __future__ import annotations

import base64
import io
import wave
from array import array
from typing import Optional

import httpx
from google import genai
from google.genai import types

from src.config_loader import AppConfig
from src.tts.models import _RATE_RE, _build_tts_contents, build_tts_model_chain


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
