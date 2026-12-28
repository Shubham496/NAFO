"""Stage 3 TTS timing models, voice resolution, and model fallback chain."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable, Optional

from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig
from src.schemas import (
    EpisodeScript,
    NormalizedLanguageMode,
    TtsStrategy,
)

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
