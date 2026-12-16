---
name: tts-and-audio-mixing
description: >-
  Use this skill when generating narration voiceovers with Gemini TTS, maintaining a
  consistent channel voice, handling news acronym pronunciation, and mixing/normalizing
  final audio tracks with ffmpeg.
---

# TTS Voiceover & Audio Mixing

## Voice Consistency & Pronunciation

1. **Mandatory Hindi Narrator & Quota Fallback (Hardline Rule)**: All generated videos MUST use **Hindi narration** (`language_mode: "hi_audio_en_text"`, voice `Puck`, or persistent `GEMINI_TTS_VOICE_ID` Hindi voice) via `models.generate_content` with an explicit `httpx.Client(timeout=30.0)` and `HttpRetryOptions(attempts=1)` (so `429` quota errors fail fast instead of hanging). **Never default or fall back to an English voice** (`Kore` or English local SAPI/WinRT) unless the user explicitly requests English audio in that prompt. Automatically fall back across `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview` (wrapping raw `s16le` PCM output in a RIFF WAV header if the response omits it). Batch long-form narration per story rather than per 4-second beat to keep daily API calls low and pacing natural.
2. **Pronunciation Pass First**: Before calling TTS, run text normalization using `config/pronunciation.json` to expand or respell tricky acronyms, stock tickers, currencies, and proper nouns (e.g., `SEBI`, `RBI`, `NVIDIA`, `₹1,200 Cr`).
3. **Write for the Ear**: Keep narration sentences short, use natural punctuation for breathing room, and avoid dense parentheses or URLs in spoken text.

## Audio-First Timing & Mixing Rules

- **Generate per-beat WAV files** (`output/YYYY-MM-DD/audio/beat_01.wav`, etc.) and measure exact duration + speech active windows via Python `wave` stdlib (or `ffprobe`) *before* rendering video frames or aligning karaoke caption pills.
- **Background Music Bed**: Keep subtle royalty-free music (e.g., YouTube Audio Library) at **-20 to -25 dB** below speech (or ducked during narration).
- **Loudness Target**: Normalize final mixed audio to YouTube's standard **~`-14 LUFS`** (true peak `<= -1.0 dBTP`) using `ffmpeg` `loudnorm`.

## Verification Steps

- Measure each generated beat WAV with `wave` / `ffprobe` to ensure non-empty audio and capture exact `duration` in seconds.
- Confirm final rendered `final.mp4` has an active AAC audio stream (`ffmpeg -i`) with no clipping.
