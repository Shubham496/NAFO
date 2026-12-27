"""Versioned per-beat TTS audio fingerprint cache helpers."""

from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path
from typing import Any, Optional

from src.schemas import LanguageMode, ScriptBeat
from src.tts.models import BeatAudioTiming
from src.tts.splitting import detect_speech_windows, measure_wav_duration, read_wav_pcm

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
