"""Unit tests for Hinglish karaoke word-timestamp alignment (Task T-D1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.assembler import build_episode_karaoke_timings, build_beat_slots
from src.caption_timing import (
    WhisperWord,
    align_whisper_words,
    chunk_karaoke_words,
    compute_beat_karaoke_timings,
    normalize_caption_token,
    proportional_word_timings,
)
from src.config_loader import load_config
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)
from src.tts import SpeechWindow

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_normalize_caption_token() -> None:
    assert normalize_caption_token("RBI's") == "rbis"
    assert normalize_caption_token("6.5%,") == "65"
    assert normalize_caption_token("—") == ""


def test_proportional_fallback_respects_speech_windows_and_monotonicity() -> None:
    text = "Aaj RBI ne repo rate stable rakha hai."
    windows = [
        SpeechWindow(start_sec=0.20, end_sec=1.00, rms=4200.0),
        SpeechWindow(start_sec=1.40, end_sec=2.60, rms=4100.0),
    ]
    timings = proportional_word_timings(text, 3.0, speech_windows=windows)
    assert [t.word for t in timings] == text.split(" ")
    assert all(t.source == "proportional" for t in timings)
    assert timings[0].start_sec == pytest.approx(0.20, abs=1e-3)
    assert timings[-1].end_sec == pytest.approx(2.60, abs=1e-3)
    for prev, curr in zip(timings, timings[1:]):
        assert prev.start_sec <= prev.end_sec <= curr.start_sec


def test_proportional_fallback_on_committed_fixture_wav() -> None:
    fixture_wav = FIXTURES_DIR / "beat_01.wav"
    assert fixture_wav.is_file()
    caption = "Aaj RBI ne repo rate ko stable rakha hai."
    chunks, method = compute_beat_karaoke_timings(
        caption,
        fixture_wav,
        1.0,
        use_whisper=False,
    )
    assert method == "proportional"
    assert chunks
    reconstructed = " ".join(c.text for c in chunks)
    assert reconstructed == caption
    for chunk in chunks:
        assert 2 <= len(chunk.words) <= 4
        assert 0.0 <= chunk.start_sec <= chunk.end_sec <= 1.0


def test_align_whisper_words_exact_fuzzy_and_interpolation() -> None:
    caption = "Aaj RBI ne repo rate 6.5 percent par rakha hai."
    fake_whisper = [
        WhisperWord(word="aaj", start_sec=0.10, end_sec=0.28),
        WhisperWord(word="r.b.i.", start_sec=0.30, end_sec=0.62),
        # "ne" omitted intentionally -> interpolated between anchors
        WhisperWord(word="repo", start_sec=0.72, end_sec=0.98),
        WhisperWord(word="rate", start_sec=1.00, end_sec=1.24),
        WhisperWord(word="6.5", start_sec=1.26, end_sec=1.60),
        WhisperWord(word="persent", start_sec=1.62, end_sec=1.98),  # fuzzy match
        # "par" omitted intentionally
        WhisperWord(word="rakhaa", start_sec=2.12, end_sec=2.45),  # fuzzy match
        WhisperWord(word="hai", start_sec=2.46, end_sec=2.70),
    ]
    aligned = align_whisper_words(
        caption,
        fake_whisper,
        duration_sec=3.0,
        speech_windows=[SpeechWindow(start_sec=0.05, end_sec=2.8, rms=4500.0)],
    )
    assert [w.word for w in aligned] == caption.split(" ")
    by_word = {w.word: w for w in aligned}
    assert by_word["Aaj"].source == "whisper"
    assert by_word["RBI"].source == "whisper"
    assert by_word["RBI"].start_sec == pytest.approx(0.30, abs=1e-3)
    assert by_word["ne"].source == "proportional"
    assert by_word["percent"].source == "whisper"
    assert by_word["par"].source == "proportional"
    assert by_word["rakha"].source == "whisper"
    for prev, curr in zip(aligned, aligned[1:]):
        assert prev.start_sec <= prev.end_sec <= curr.start_sec


def test_align_whisper_words_falls_back_when_no_matches() -> None:
    caption = "Bharat ne naya satellite launch kiya."
    unrelated = [WhisperWord(word="zzzz", start_sec=0.2, end_sec=0.5)]
    aligned = align_whisper_words(caption, unrelated, duration_sec=2.0)
    assert [w.word for w in aligned] == caption.split(" ")
    assert all(w.source == "proportional" for w in aligned)


def test_chunk_karaoke_words_avoids_one_word_tail_and_bounds_2_to_4() -> None:
    text = "One two three four five."  # 5 words -> [3, 2], never [4, 1]
    wt = proportional_word_timings(text, 2.0)
    chunks = chunk_karaoke_words(wt, min_words=2, max_words=4)
    assert [len(c.words) for c in chunks] == [3, 2]

    clause_text = "Aaj RBI, repo rate ko stable rakha hai."
    clause_wt = proportional_word_timings(clause_text, 2.5)
    clause_chunks = chunk_karaoke_words(clause_wt, min_words=2, max_words=4)
    assert all(2 <= len(c.words) <= 4 for c in clause_chunks)
    assert clause_chunks[0].words == ["Aaj", "RBI,"]


def test_compute_uses_injected_whisper_and_falls_back_gracefully() -> None:
    fixture_wav = FIXTURES_DIR / "beat_01.wav"
    caption = "Aaj RBI ne rakha."

    def _fake_whisper(_path: Path) -> list[WhisperWord]:
        return [
            WhisperWord(word="aaj", start_sec=0.05, end_sec=0.25),
            WhisperWord(word="rbi", start_sec=0.26, end_sec=0.50),
            WhisperWord(word="ne", start_sec=0.51, end_sec=0.65),
            WhisperWord(word="rakha", start_sec=0.66, end_sec=0.92),
        ]

    chunks, method = compute_beat_karaoke_timings(
        caption,
        fixture_wav,
        1.0,
        use_whisper=True,
        whisper_transcriber=_fake_whisper,
    )
    assert method == "whisper"
    assert chunks[0].word_timings[0].source == "whisper"
    assert chunks[0].start_sec == pytest.approx(0.05, abs=1e-3)

    # Empty/None return from transcriber (e.g. missing faster-whisper) falls back.
    fb_chunks, fb_method = compute_beat_karaoke_timings(
        caption,
        fixture_wav,
        1.0,
        use_whisper=True,
        whisper_transcriber=lambda _p: None,
    )
    assert fb_method == "proportional"
    assert " ".join(c.text for c in fb_chunks) == caption


def test_build_episode_karaoke_timings_offsets_by_slot_start(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    cfg = load_config(env_file=env_file)
    fixture_wav = FIXTURES_DIR / "beat_01.wav"

    script = EpisodeScript(
        run_date="2026-12-28",
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice="Puck",
        episode_title="Karaoke Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Story 1",
                source_name="Mint",
                url="https://example.com/1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="Namaskar NAFO mein swagat hai.",
                caption_text="Namaskar NAFO mein swagat hai.",
                on_screen_text="Welcome to NAFO",
                visual_type="chapter_card",
                on_screen_source="NAFO",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="Story 1",
                narration="Aaj RBI ne repo rate rakha hai.",
                caption_text="Aaj RBI ne repo rate rakha hai.",
                on_screen_text="RBI Holds Repo Rate",
                visual_type="stock_photo",
                stock_query="reserve bank building",
                on_screen_source="Source: Mint",
                source_url="https://example.com/1",
                motion="zoom_in",
            ),
        ],
    )
    manifest = EpisodeManifest(
        run_date="2026-12-28",
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice_id="Puck",
        total_duration_sec=2.45,
        beats=[
            BeatTiming(
                beat_id="beat_00",
                audio_path=str(fixture_wav),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_00",
                    local_path="card.png",
                    provider="local_card",
                    license="Original",
                    source_url="local",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_01",
                audio_path=str(fixture_wav),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path="photo.png",
                    provider="pixabay",
                    license="Pixabay",
                    source_url="https://pixabay.com/1",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    slots = build_beat_slots(script, manifest, cfg)
    karaoke = build_episode_karaoke_timings(slots, use_whisper=False)
    assert set(karaoke) == {"beat_00", "beat_01"}
    # beat_01 starts after 1.0s beat_00 + 0.45s story gap = 1.45s
    assert karaoke["beat_01"][0].start_sec >= slots[1].start_sec
    assert karaoke["beat_01"][-1].end_sec <= slots[1].speech_end_sec + 1e-3
