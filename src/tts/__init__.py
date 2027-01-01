"""Stage 3: Expressive Gemini TTS voiceover, DP silence splitting & timing package."""

from __future__ import annotations

import argparse
import statistics
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from google import genai

from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.schemas import EpisodeScript, ScriptBeat, TtsStrategy
from src.scriptwriter import require_approved_script
from src.tts.cache import (
    _TTS_CACHE_VERSION,
    _beat_tts_fingerprint,
    _load_tts_cache,
    _save_tts_cache,
    _try_reuse_cached_beat,
)
from src.tts.models import (
    _BATCH_PAUSE_MARKER,
    _FFMPEG_DUR_RE,
    _RATE_RE,
    DEFAULT_HINGLISH_STYLE_PROMPT,
    BeatAudioTiming,
    SpeechWindow,
    TtsSynthesizer,
    TtsTimingsReport,
    _build_tts_contents,
    build_tts_model_chain,
    resolve_tts_style_prompt,
    resolve_tts_voice,
)
from src.tts.splitting import (
    _frame_rms_envelope,
    _slice_pcm_at_indices,
    concat_beat_wavs,
    detect_batch_split_anomalies,
    detect_speech_windows,
    group_beats_into_batches,
    measure_wav_duration,
    probe_audio_duration,
    read_wav_pcm,
    split_pcm_by_dp_silences,
    trim_pcm_silence,
    write_wav_pcm,
)
from src.tts.synthesis import (
    _downmix_to_mono,
    _extract_audio_part,
    _is_quota_or_rate_error,
    _parse_sample_rate,
    _pcm_to_wav_bytes,
    create_gemini_tts_client,
    ensure_wav_bytes,
    synthesize_speech_bytes,
)

__all__ = [
    "BeatAudioTiming",
    "DEFAULT_HINGLISH_STYLE_PROMPT",
    "SpeechWindow",
    "TtsTimingsReport",
    "_BATCH_PAUSE_MARKER",
    "_FFMPEG_DUR_RE",
    "_RATE_RE",
    "_TTS_CACHE_VERSION",
    "_beat_tts_fingerprint",
    "_build_tts_contents",
    "_downmix_to_mono",
    "_extract_audio_part",
    "_frame_rms_envelope",
    "_is_quota_or_rate_error",
    "_load_tts_cache",
    "_parse_sample_rate",
    "_pcm_to_wav_bytes",
    "_save_tts_cache",
    "_slice_pcm_at_indices",
    "_try_reuse_cached_beat",
    "build_tts_model_chain",
    "concat_beat_wavs",
    "create_gemini_tts_client",
    "detect_batch_split_anomalies",
    "detect_speech_windows",
    "ensure_wav_bytes",
    "generate_tts_for_episode",
    "group_beats_into_batches",
    "main",
    "measure_wav_duration",
    "probe_audio_duration",
    "read_wav_pcm",
    "resolve_tts_style_prompt",
    "resolve_tts_voice",
    "split_pcm_by_dp_silences",
    "synthesize_speech_bytes",
    "trim_pcm_silence",
    "write_wav_pcm",
]


def _synthesize_and_split_batch(
    batch: list[ScriptBeat],
    label: str,
    *,
    audio_dir: Path,
    voice_id: str,
    is_custom_voice_id: bool,
    cfg: AppConfig,
    synth_fn: TtsSynthesizer,
    fingerprints: dict[str, str],
    resolved: dict[str, tuple[Path, BeatAudioTiming]],
    cache: dict[str, dict[str, Any]],
    recovery_budget: list[int],
    reference_cps: Optional[float] = None,
) -> list[float]:
    """Synthesize, split, validate, and recursively bisect anomalous TTS batches."""
    texts = [(b.tts_text or b.narration).strip() for b in batch]
    combined_text = _BATCH_PAUSE_MARKER.join(texts)
    wav_bytes, used_model = synth_fn(combined_text, voice_id, is_custom_voice_id, cfg)

    batch_wav_path = audio_dir / f"batch_{label}.wav"
    batch_wav_path.write_bytes(wav_bytes)
    samples, sample_rate, _ = read_wav_pcm(batch_wav_path)

    if len(batch) == 1:
        segments = [samples]
    else:
        segments = split_pcm_by_dp_silences(samples, sample_rate, texts)

    trimmed_list = [trim_pcm_silence(seg, sample_rate) for seg in segments]
    durations = [len(seg) / float(sample_rate) for seg in trimmed_list]
    anomalies = detect_batch_split_anomalies(
        texts, durations, reference_cps=reference_cps
    )

    if anomalies and len(batch) > 1 and recovery_budget[0] > 0:
        bad_desc = ", ".join(f"{batch[i].beat_id}: {msg}" for i, msg in anomalies)
        print(
            f"[WARN] Stage 3 TTS split anomaly in batch_{label} ({bad_desc}); "
            "retrying via bisection."
        )
        recovery_budget[0] -= 1
        mid = len(batch) // 2
        bad_indices = {i for i, _ in anomalies}
        clean_cpss = [
            len(" ".join(t.split())) / d
            for i, (t, d) in enumerate(zip(texts, durations))
            if i not in bad_indices and d > 0.0 and len(" ".join(t.split())) >= 25
        ]
        next_ref = (
            statistics.median(clean_cpss) if len(clean_cpss) >= 4 else reference_cps
        )
        left_cps = _synthesize_and_split_batch(
            batch[:mid],
            f"{label}_a",
            audio_dir=audio_dir,
            voice_id=voice_id,
            is_custom_voice_id=is_custom_voice_id,
            cfg=cfg,
            synth_fn=synth_fn,
            fingerprints=fingerprints,
            resolved=resolved,
            cache=cache,
            recovery_budget=recovery_budget,
            reference_cps=next_ref,
        )
        right_cps = _synthesize_and_split_batch(
            batch[mid:],
            f"{label}_b",
            audio_dir=audio_dir,
            voice_id=voice_id,
            is_custom_voice_id=is_custom_voice_id,
            cfg=cfg,
            synth_fn=synth_fn,
            fingerprints=fingerprints,
            resolved=resolved,
            cache=cache,
            recovery_budget=recovery_budget,
            reference_cps=next_ref,
        )
        return left_cps + right_cps

    if anomalies:
        bad_desc = ", ".join(f"{batch[i].beat_id}: {msg}" for i, msg in anomalies)
        print(
            f"[WARN] Stage 3 TTS split anomaly remained in batch_{label} ({bad_desc}); "
            "skipping cache write for this batch."
        )

    accepted_cpss: list[float] = []
    for beat, text, trimmed_samples in zip(batch, texts, trimmed_list):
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
        if not anomalies:
            cache[beat.beat_id] = {
                "cache_version": _TTS_CACHE_VERSION,
                "fingerprint": fingerprints[beat.beat_id],
                "tts_model": used_model,
            }
            clean_len = len(" ".join(text.split()))
            if clean_len >= 25 and duration_sec > 0.0:
                accepted_cpss.append(clean_len / duration_sec)
    return accepted_cpss


def generate_tts_for_episode(
    script_path: Path,
    cfg: AppConfig,
    *,
    output_dir: Optional[Path] = None,
    strategy: TtsStrategy = "single_batch",
    allow_unapproved: bool = False,
    allow_english: bool = False,
    force: bool = False,
    max_split_recovery_calls: int = 6,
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
    recovery_budget = [max(0, max_split_recovery_calls)]
    episode_cpss: list[float] = []

    for batch_idx, batch in enumerate(batches):
        ref_cps = statistics.median(episode_cpss) if len(episode_cpss) >= 4 else None
        batch_cpss = _synthesize_and_split_batch(
            batch,
            f"{batch_idx:02d}",
            audio_dir=audio_dir,
            voice_id=voice_id,
            is_custom_voice_id=is_custom_voice_id,
            cfg=cfg,
            synth_fn=synth_fn,
            fingerprints=fingerprints,
            resolved=resolved,
            cache=cache,
            recovery_budget=recovery_budget,
            reference_cps=ref_cps,
        )
        episode_cpss.extend(batch_cpss)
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

    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    report, timings_path = generate_tts_for_episode(
        script_path=script_path,
        cfg=cfg,
        output_dir=episode_dir,
        strategy=args.strategy,
        allow_unapproved=args.allow_unapproved,
        force=args.force,
    )
    elapsed = time.monotonic() - t0
    iso = run_date.isoformat()
    print(
        f"Generated {len(report.beats)} beat WAVs "
        f"(total {report.total_duration_sec:.2f}s, voice={report.voice_id}) "
        f"-> {timings_path}"
    )
    print_stage_summary(
        "tts",
        status="OK",
        duration_sec=elapsed,
        run_date=iso,
        counts={
            "beats": len(report.beats),
            "audio_sec": f"{report.total_duration_sec:.1f}",
            "voice": report.voice_id,
        },
        warnings=0,
        artifact=timings_path,
        next_cmd=f"python -m src.patch_helper audio anomalies --date {iso}",
    )
