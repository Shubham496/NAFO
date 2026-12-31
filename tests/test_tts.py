"""Unit tests for Stage 3 Gemini TTS, DP silence splitting, and manifest timings."""

from __future__ import annotations

import io
import math
import wave
from array import array
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.config_loader import AppConfig, load_config
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
    VisualsManifest,
)
from src.tts import (
    _BATCH_PAUSE_MARKER,
    DEFAULT_HINGLISH_STYLE_PROMPT,
    _pcm_to_wav_bytes,
    detect_batch_split_anomalies,
    detect_speech_windows,
    ensure_wav_bytes,
    generate_tts_for_episode,
    group_beats_into_batches,
    measure_wav_duration,
    resolve_tts_style_prompt,
    resolve_tts_voice,
    split_pcm_by_dp_silences,
    synthesize_speech_bytes,
)


def _tone_samples(
    duration_sec: float,
    freq_hz: float = 440.0,
    amp: int = 12000,
    rate: int = 24000,
) -> array:
    """Generate a 16-bit mono sine wave array."""
    count = int(round(duration_sec * rate))
    buf = array("h")
    for i in range(count):
        val = int(amp * math.sin(2.0 * math.pi * freq_hz * i / rate))
        buf.append(val)
    return buf


def _silence_samples(duration_sec: float, rate: int = 24000) -> array:
    """Generate a 16-bit mono zero-amplitude silence array."""
    return array("h", [0] * int(round(duration_sec * rate)))


def _make_script(
    *,
    approved: bool = True,
    language_mode: str = "hi_audio_en_text",
    voice: str = "Puck",
) -> EpisodeScript:
    """Build a minimal valid EpisodeScript for TTS unit tests."""
    return EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=approved,
        style_preset="briefing_16x9",
        language_mode=language_mode,  # type: ignore[arg-type]
        voice=voice,
        episode_title="Test Daily Briefing",
        stories_used=[
            StorySourceRef(
                story_id="story_01",
                title="RBI Updates Policy Rate",
                source_name="Livemint",
                url="https://example.com/rbi-policy",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="नमस्कार आज की मुख्य खबरों में आपका स्वागत है।",
                tts_text="नमस्कार आज की मुख्य खबरों में आपका स्वागत है।",
                on_screen_text="Daily Briefing",
                visual_type="chapter_card",
                visual_query="NAFO Daily Briefing",
                on_screen_source="NAFO",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="story_01",
                section="story",
                chapter_title="RBI Policy Update",
                narration=(
                    "भारतीय रिजर्व बैंक ने आज प्रमुख नीतिगत दरों को " "स्थिर रखा है।"
                ),
                tts_text=(
                    "भारतीय रिज़र्व बैंक ने आज प्रमुख नीतिगत दरों को " "स्थिर रखा है।"
                ),
                on_screen_text="RBI Holds Key Policy Rate",
                visual_type="headline_card",
                visual_query="central bank building india",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/rbi-policy",
                motion="zoom_in",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="story_01",
                section="context",
                chapter_title="RBI Policy Update",
                narration="महंगाई को नियंत्रित रखने के लिए यह फैसला लिया गया है।",
                tts_text="महंगाई को नियंत्रित रखने के लिए यह फैसला लिया गया है।",
                on_screen_text="Inflation Control Focus",
                visual_type="stat_card",
                visual_query="indian economy chart",
                stat_value="6.5%",
                stat_label="Repo Rate",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/rbi-policy",
                motion="static",
            ),
        ],
    )


def _isolated_cfg(tmp_path: Path, custom_voice_id: str = "") -> AppConfig:
    """Load repository configs with an isolated .env file."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"GEMINI_API_KEY=test-key-123\nGEMINI_TTS_VOICE_ID={custom_voice_id}\n",
        encoding="utf-8",
    )
    return load_config(env_file=env_file)


def test_resolve_tts_voice_enforces_hindi_and_custom_voice_id(tmp_path: Path) -> None:
    cfg = _isolated_cfg(tmp_path)
    hi_script = _make_script(language_mode="hi_audio_en_text", voice="Puck")
    voice, is_custom = resolve_tts_voice(hi_script, cfg)
    assert voice == "Puck"
    assert is_custom is False

    # Rejects English mode unless explicitly allowed.
    en_script = _make_script(language_mode="en_audio_en_text", voice="Kore")
    with pytest.raises(ValueError, match="Mandatory Hindi/Hinglish audio"):
        resolve_tts_voice(en_script, cfg)

    en_voice, is_custom_en = resolve_tts_voice(en_script, cfg, allow_english=True)
    assert en_voice == "Kore"
    assert is_custom_en is False

    # Prefers GEMINI_TTS_VOICE_ID when configured in .env.
    cfg_custom = _isolated_cfg(tmp_path, custom_voice_id="voice_nafo_hindi_anchor")
    custom_voice, is_custom_flag = resolve_tts_voice(hi_script, cfg_custom)
    assert custom_voice == "voice_nafo_hindi_anchor"
    assert is_custom_flag is True


def test_synthesize_speech_bytes_fallbacks_on_429_and_wraps_pcm(
    tmp_path: Path,
) -> None:
    cfg = _isolated_cfg(tmp_path)
    raw_pcm = _tone_samples(0.6, rate=24000).tobytes()
    calls: list[str] = []

    class _FakeModels:
        def generate_content(
            self, *, model: str, contents: str, config: object
        ) -> object:
            calls.append(model)
            if model in {"gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"}:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: daily quota hit")
            part = SimpleNamespace(
                inline_data=SimpleNamespace(
                    data=raw_pcm, mime_type="audio/l16;rate=24000"
                )
            )
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))]
            )

    fake_client = SimpleNamespace(models=_FakeModels())
    wav_bytes, used_model = synthesize_speech_bytes(
        "नमस्कार आज की बड़ी खबर",
        "Puck",
        False,
        cfg,
        client=fake_client,  # type: ignore[arg-type]
    )

    assert calls == [
        "gemini-3.8-flash-tts",
        "gemini-3.8-flash-lite-tts",
        "gemini-3.1-flash-tts-preview",
    ]
    assert used_model == "gemini-3.1-flash-tts-preview"
    assert wav_bytes[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav_bytes), "rb") as reader:
        assert reader.getnchannels() == 1
        assert reader.getframerate() == 24000
        assert reader.getnframes() == int(0.6 * 24000)

    # Ensure downmix from stereo WAV works cleanly too.
    stereo_buf = io.BytesIO()
    mono = _tone_samples(0.2, rate=24000)
    interleaved = array("h")
    for s in mono:
        interleaved.extend([s, s])
    with wave.open(stereo_buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(interleaved.tobytes())
    normalized = ensure_wav_bytes(stereo_buf.getvalue(), "audio/wav")
    with wave.open(io.BytesIO(normalized), "rb") as reader:
        assert reader.getnchannels() == 1


def test_dp_silence_splitting_and_speech_windows(tmp_path: Path) -> None:
    rate = 24000
    # Construct 3 loud tone bursts separated by clear 0.35s silence gaps.
    pcm = array("h")
    pcm.extend(_tone_samples(1.2, rate=rate))
    pcm.extend(_silence_samples(0.35, rate=rate))
    pcm.extend(_tone_samples(1.6, rate=rate))
    pcm.extend(_silence_samples(0.35, rate=rate))
    pcm.extend(_tone_samples(1.1, rate=rate))

    texts = [
        "Short intro text here",
        "Medium length news story narration about policy update",
        "Brief closing note",
    ]
    segments = split_pcm_by_dp_silences(pcm, rate, texts, min_segment_sec=0.6)
    assert len(segments) == 3

    # Cut 1 lands inside gap 1 (1.20..1.55s), Cut 2 inside gap 2 (3.15..3.50s).
    d0 = len(segments[0]) / rate
    d1 = len(segments[1]) / rate
    d2 = len(segments[2]) / rate
    assert 1.18 <= d0 <= 1.57
    assert 1.60 <= d1 <= 2.25
    assert 1.08 <= d2 <= 1.48
    assert sum(len(s) for s in segments) == len(pcm)

    # Check speech window detection on a WAV with a pause in the middle.
    wav_path = tmp_path / "speech.wav"
    combo = array("h")
    combo.extend(_tone_samples(0.5, rate=rate))
    combo.extend(_silence_samples(0.3, rate=rate))
    combo.extend(_tone_samples(0.5, rate=rate))
    wav_path.write_bytes(_pcm_to_wav_bytes(combo, rate))

    assert measure_wav_duration(wav_path) == pytest.approx(1.3, abs=0.01)
    windows = detect_speech_windows(wav_path)
    assert len(windows) == 2
    assert windows[0].start_sec < 0.05
    assert windows[0].end_sec == pytest.approx(0.5, abs=0.05)
    assert windows[1].start_sec == pytest.approx(0.8, abs=0.05)

    # Regression: slow first beat with an internal 0.14s pause must cut at
    # the wider 0.45s inter-beat gap instead of cutting the sentence in half.
    slow_pcm = array("h")
    slow_pcm.extend(_tone_samples(1.1, rate=rate))
    slow_pcm.extend(_silence_samples(0.14, rate=rate))
    slow_pcm.extend(_tone_samples(1.2, rate=rate))
    slow_pcm.extend(_silence_samples(0.45, rate=rate))
    slow_pcm.extend(_tone_samples(1.8, rate=rate))
    slow_texts = [
        "Short text 44 percent slow speech",
        "Much longer second beat narration with many extra words for weighting",
    ]
    slow_segs = split_pcm_by_dp_silences(slow_pcm, rate, slow_texts)
    assert len(slow_segs) == 2
    assert 2.40 <= len(slow_segs[0]) / rate <= 2.95


def test_generate_tts_for_episode_gate_and_manifest_preservation(
    tmp_path: Path,
) -> None:
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    unapproved_path = ep_dir / "script.json"
    unapproved_path.write_text(
        _make_script(approved=False).model_dump_json(indent=2),
        encoding="utf-8",
    )

    with pytest.raises(PermissionError, match="not approved"):
        generate_tts_for_episode(unapproved_path, cfg)

    approved_script = _make_script(approved=True)
    unapproved_path.write_text(
        approved_script.model_dump_json(indent=2), encoding="utf-8"
    )

    # Pre-seed Stage 4 visuals/visuals.json to verify Stage 3 never touches it
    # and never writes manifest.json.
    vis_dir = ep_dir / "visuals"
    vis_dir.mkdir(parents=True, exist_ok=True)
    visuals_path = vis_dir / "visuals.json"
    pre_visuals = VisualsManifest(
        run_date=date(2026, 12, 18),
        style_preset="briefing_16x9",
        assets=[
            VisualAsset(
                beat_id="beat_01",
                local_path=str(vis_dir / "beat_01.png"),
                provider="pixabay",
                license="Pixabay Content License",
                source_url="https://pixabay.com/photos/test-123/",
                width=1920,
                height=1080,
            )
        ],
    )
    pre_visuals_raw = pre_visuals.model_dump_json(indent=2)
    visuals_path.write_text(pre_visuals_raw, encoding="utf-8")

    # Mock single_batch synthesizer returning 3 tones separated by silences.
    rate = 24000
    batch_pcm = array("h")
    batch_pcm.extend(_tone_samples(1.1, rate=rate))
    batch_pcm.extend(_silence_samples(0.3, rate=rate))
    batch_pcm.extend(_tone_samples(1.4, rate=rate))
    batch_pcm.extend(_silence_samples(0.3, rate=rate))
    batch_pcm.extend(_tone_samples(1.2, rate=rate))
    batch_wav = _pcm_to_wav_bytes(batch_pcm, rate)

    synth_calls: list[tuple[str, str, bool]] = []

    def _fake_synth(
        text: str, voice_id: str, is_custom: bool, _cfg: AppConfig
    ) -> tuple[bytes, str]:
        synth_calls.append((text, voice_id, is_custom))
        return batch_wav, "gemini-3.8-flash-tts"

    report, timings_path = generate_tts_for_episode(
        unapproved_path,
        cfg,
        output_dir=ep_dir,
        strategy="single_batch",
        synthesizer=_fake_synth,
    )

    assert len(synth_calls) == 1
    assert "<short pause>" in synth_calls[0][0]
    assert synth_calls[0][1] == "Puck"
    assert timings_path == ep_dir / "audio" / "timings.json"
    assert timings_path.is_file()
    assert not (ep_dir / "manifest.json").exists()
    assert visuals_path.read_text(encoding="utf-8") == pre_visuals_raw
    assert Path(report.full_audio_path).is_file()
    assert len(report.beats) == 3
    assert all(Path(b.audio_path).is_file() for b in report.beats)
    assert all(b.duration_sec > 0.5 for b in report.beats)
    # Total duration includes inter-beat / inter-story silence gaps.
    assert report.total_duration_sec > sum(b.duration_sec for b in report.beats)

    # Verify trim_pcm_silence strips >2s trailing silence down to ~0.16s padding.
    from src.tts import trim_pcm_silence

    sr = 24000
    padded = array("h")
    padded.extend(_silence_samples(1.5, rate=sr))
    padded.extend(_tone_samples(0.6, rate=sr, freq_hz=440.0))
    padded.extend(_silence_samples(2.5, rate=sr))
    trimmed = trim_pcm_silence(padded, sr, lead_sec=0.06, tail_sec=0.10)
    trimmed_sec = len(trimmed) / float(sr)
    assert 0.70 <= trimmed_sec <= 0.85


def test_generate_tts_reuses_cached_beats_and_resynthesizes_only_edits(
    tmp_path: Path,
) -> None:
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-19"
    ep_dir.mkdir(parents=True)
    script_path = ep_dir / "script.json"
    script = _make_script(approved=True)
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    rate = 24000
    batch_pcm = array("h")
    batch_pcm.extend(_tone_samples(0.8, rate=rate))
    batch_pcm.extend(_silence_samples(0.3, rate=rate))
    batch_pcm.extend(_tone_samples(0.9, rate=rate))
    batch_pcm.extend(_silence_samples(0.3, rate=rate))
    batch_pcm.extend(_tone_samples(0.8, rate=rate))
    batch_wav = _pcm_to_wav_bytes(batch_pcm, rate)
    single_wav = _pcm_to_wav_bytes(_tone_samples(0.9, rate=rate), rate)

    synth_texts: list[str] = []

    def _fake_synth(
        text: str, _voice_id: str, _is_custom: bool, _cfg: AppConfig
    ) -> tuple[bytes, str]:
        synth_texts.append(text)
        if "<short pause>" in text:
            return batch_wav, "gemini-3.8-flash-tts"
        return single_wav, "gemini-3.8-flash-tts"

    # First run: synthesizes once in single_batch and creates tts_cache.json.
    generate_tts_for_episode(
        script_path, cfg, output_dir=ep_dir, synthesizer=_fake_synth
    )
    assert len(synth_texts) == 1
    assert (ep_dir / "audio" / "tts_cache.json").is_file()

    # Second run with identical script: 0 TTS calls made.
    generate_tts_for_episode(
        script_path, cfg, output_dir=ep_dir, synthesizer=_fake_synth
    )
    assert len(synth_texts) == 1

    # Edit only beat_02 text: only beat_02 is re-synthesized.
    script.beats[2].tts_text = "नई अपडेटेड महंगाई रिपोर्ट।"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    generate_tts_for_episode(
        script_path, cfg, output_dir=ep_dir, synthesizer=_fake_synth
    )
    assert len(synth_texts) == 2
    assert synth_texts[-1] == "नई अपडेटेड महंगाई रिपोर्ट।"

    # Changing style_prompt invalidates cache and re-synthesizes all beats.
    script.voice_style_prompt = "Crisp, brisk evening-bulletin delivery."
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    generate_tts_for_episode(
        script_path, cfg, output_dir=ep_dir, synthesizer=_fake_synth
    )
    assert len(synth_texts) == 3

    # force=True bypasses cache and re-synthesizes full batch.
    generate_tts_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        force=True,
        synthesizer=_fake_synth,
    )
    assert len(synth_texts) == 4


def test_tts_style_prompt_metadata_and_legacy_fallback(tmp_path: Path) -> None:
    cfg = _isolated_cfg(tmp_path)
    hi_script = _make_script(language_mode="hinglish_audio_en_text", voice="Puck")
    assert resolve_tts_style_prompt(hi_script, cfg) == DEFAULT_HINGLISH_STYLE_PROMPT

    hi_script.voice_style_prompt = "Calm news briefing tone"
    assert resolve_tts_style_prompt(hi_script, cfg) == "Calm news briefing tone"

    en_script = _make_script(language_mode="en_audio_en_text", voice="Kore")
    assert resolve_tts_style_prompt(en_script, cfg) is None

    raw_pcm = _tone_samples(0.2, rate=24000).tobytes()
    seen: list[tuple[str, object]] = []

    class _FakeModels:
        def generate_content(
            self, *, model: str, contents: object, config: object
        ) -> object:
            seen.append((model, contents))
            if model.startswith("gemini-3.8-"):
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            part = SimpleNamespace(
                inline_data=SimpleNamespace(
                    data=raw_pcm, mime_type="audio/l16;rate=24000"
                )
            )
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))]
            )

    fake_client = SimpleNamespace(models=_FakeModels())
    _, used = synthesize_speech_bytes(
        "Aaj RBI ne repo rate stable rakha hai.",
        "Puck",
        False,
        cfg,
        style_prompt=DEFAULT_HINGLISH_STYLE_PROMPT,
        client=fake_client,  # type: ignore[arg-type]
    )
    assert used == "gemini-3.1-flash-tts-preview"
    # Gemini 3.8 receives structured speech_metadata.style with verbatim text.
    first_model, first_contents = seen[0]
    assert first_model == "gemini-3.8-flash-tts"
    part = first_contents.parts[0]  # type: ignore[attr-defined]
    assert part.text == "Aaj RBI ne repo rate stable rakha hai."
    assert part.speech_metadata.style == DEFAULT_HINGLISH_STYLE_PROMPT
    # Legacy 3.1 preview fallback prefixes the style prompt in plain text.
    last_model, last_contents = seen[-1]
    assert last_model == "gemini-3.1-flash-tts-preview"
    assert isinstance(last_contents, str)
    assert last_contents.startswith("Read in a Natural Indian English-Hindi")
    assert last_contents.endswith("Aaj RBI ne repo rate stable rakha hai.")


def test_group_beats_into_batches_counts_pause_marker_overhead() -> None:
    beats = [
        ScriptBeat(
            beat_id=f"beat_{i:02d}",
            story_id="s1",
            section="story",
            chapter_title="Test",
            narration="A" * 80,
            tts_text="A" * 80,
            on_screen_text="Headline",
            visual_type="headline_card",
            visual_query="news",
            on_screen_source="Source: Test",
            source_url="https://example.com/s1",
            motion="static",
        )
        for i in range(18)
    ]
    batches = group_beats_into_batches(
        beats,
        strategy="single_batch",
        max_chars_per_batch=1000,
        max_beats_per_batch=16,
    )
    assert len(batches) >= 2
    for batch in batches:
        joined = _BATCH_PAUSE_MARKER.join(b.tts_text or b.narration for b in batch)
        assert len(joined) <= 1000
        assert len(batch) <= 16


def test_detect_batch_split_anomalies_flags_merged_and_allows_normal() -> None:
    texts = [
        "Is commission ko 850 Lok Sabha aur 6100 seats delimit karni hain ok.",
        "Commission ko women ke liye reserved seats ki pehchan karni hogi.",
        "Congress ne purane commissions ke samay ka hawala dete hue sawal uthaye.",
        "Jairam Ramesh ne kaha ki commission faislon par mohar lagane wala hai.",
        "Centre ne Maharashtra aur Karnataka ke liye drought relief approve kiya.",
    ]
    # Healthy durations (~20 cps) with one slower numeric beat (~0.71x median) pass.
    ok_durs = [3.4, 3.2, 3.6, 3.5, 5.0]
    assert detect_batch_split_anomalies(texts, ok_durs) == []

    # Merged beat (8.12s -> ~0.41x median, reproducing 2026-12-31 beat_15) is flagged.
    bad_durs = [8.12, 3.39, 3.42, 3.57, 3.45]
    anomalies = detect_batch_split_anomalies(texts, bad_durs)
    assert [idx for idx, _ in anomalies] == [0]
    assert "ratio=" in anomalies[0][1]

    # Too-fast truncated beat (>1.65x median) is also flagged.
    fast_durs = [1.5, 3.3, 3.6, 3.5, 3.5]
    assert [idx for idx, _ in detect_batch_split_anomalies(texts, fast_durs)] == [0]


def test_generate_tts_auto_recovers_corrupted_batch_split_via_bisection(
    tmp_path: Path,
) -> None:
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)
    beat_texts = [
        "Is commission ko 850 Lok Sabha aur 6100 seats delimit karni hain ok.",
        "Commission ko women ke liye reserved seats ki pehchan karni hogi.",
        "Congress ne purane commissions ke samay ka hawala dete hue sawal uthaye.",
        "Jairam Ramesh ne kaha ki commission faislon par mohar lagane wala hai.",
        "Centre ne Maharashtra aur Karnataka ke liye drought relief approve kiya.",
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 31),
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice="Puck",
        episode_title="TTS Bisection Recovery Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Test Story",
                source_name="The Hindu",
                url="https://example.com/s1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id=f"beat_{i:02d}",
                story_id="s1",
                section="story",
                chapter_title="Test",
                narration=text,
                tts_text=text,
                on_screen_text=f"Beat {i}",
                visual_type="headline_card",
                visual_query="parliament",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/s1",
                motion="static",
            )
            for i, text in enumerate(beat_texts)
        ],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    rate = 24000

    def _make_batch_wav(durs: list[float]) -> bytes:
        pcm = array("h")
        for idx, dur in enumerate(durs):
            if idx > 0:
                pcm.extend(_silence_samples(0.4, rate=rate))
            pcm.extend(_tone_samples(dur, rate=rate))
        return _pcm_to_wav_bytes(pcm, rate)

    calls: list[int] = []

    def _flaky_synth(
        text: str, _voice_id: str, _is_custom: bool, _cfg: AppConfig
    ) -> tuple[bytes, str]:
        parts = [p.strip() for p in text.split(_BATCH_PAUSE_MARKER.strip())]
        calls.append(len(parts))
        if len(parts) == 5:
            # First full batch mimics 2026-12-31: beat_00 absorbs beat_01 (8.0s).
            return _make_batch_wav([8.0, 3.2, 3.2, 3.2, 3.2]), "gemini-3.8-flash-tts"
        return _make_batch_wav([3.4] * len(parts)), "gemini-3.8-flash-tts"

    report, _ = generate_tts_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        synthesizer=_flaky_synth,
    )
    # Full 5-beat batch failed -> bisected into 2 + 3 beats.
    assert calls == [5, 2, 3]
    assert all(b.duration_sec < 4.5 for b in report.beats)
    cache_data = (ep_dir / "audio" / "tts_cache.json").read_text(encoding="utf-8")
    assert all(f'"beat_{i:02d}"' in cache_data for i in range(5))

    # When recovery budget is 0, anomalous beats are NOT poisoned into tts_cache.json.
    ep_dir_nobudget = tmp_path / "output" / "2026-12-30"
    ep_dir_nobudget.mkdir(parents=True)
    script_path_nb = ep_dir_nobudget / "script.json"
    script_path_nb.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    calls.clear()
    generate_tts_for_episode(
        script_path_nb,
        cfg,
        output_dir=ep_dir_nobudget,
        max_split_recovery_calls=0,
        synthesizer=_flaky_synth,
    )
    assert calls == [5]
    cache_nb = (ep_dir_nobudget / "audio" / "tts_cache.json").read_text(
        encoding="utf-8"
    )
    assert cache_nb.strip() == "{}"
