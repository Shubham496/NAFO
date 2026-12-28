"""Unit tests for `src.patch_helper` (stock lookup/ban & beat re-split)."""

from __future__ import annotations

import math
from array import array
from datetime import date
from pathlib import Path

import pytest

from src.config_loader import load_config
from src.patch_helper import (
    ban_stock_asset,
    lookup_stock,
    parse_provider_key,
    resplit_beats,
)
from src.schemas import EpisodeScript, ScriptBeat, StorySourceRef
from src.stock_catalog import StockCatalog
from src.tts import (
    BeatAudioTiming,
    TtsTimingsReport,
    detect_speech_windows,
    measure_wav_duration,
    write_wav_pcm,
)


def _tone_with_gap_wav(
    sample_rate: int = 16000,
    seg_a_sec: float = 1.0,
    gap_sec: float = 0.4,
    seg_b_sec: float = 1.0,
) -> array:
    """Build two audible tone segments separated by silence."""
    buf = array("h")
    n_a = int(seg_a_sec * sample_rate)
    n_gap = int(gap_sec * sample_rate)
    n_b = int(seg_b_sec * sample_rate)
    for i in range(n_a):
        buf.append(int(12000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate)))
    buf.extend([0] * n_gap)
    for i in range(n_b):
        buf.append(int(12000 * math.sin(2.0 * math.pi * 550.0 * i / sample_rate)))
    return buf


def test_parse_lookup_and_ban_stock_asset(tmp_path: Path) -> None:
    """Lookup works by ID/key/query and ban sets visual_ok=0 with reason."""
    assert parse_provider_key("unsplash_AniWhid1Gu0") == ("unsplash", "AniWhid1Gu0")
    assert parse_provider_key("pixabay_3274777") == ("pixabay", "3274777")
    with pytest.raises(ValueError):
        parse_provider_key("missingunderscore")

    with StockCatalog(tmp_path / "stock") as catalog:
        rec = catalog.register_asset(
            provider="pixabay",
            provider_asset_id="3274777",
            category="economy_finance",
            rel_path="economy_finance/economy__bank__16x9__pixabay_3274777.jpg",
            width=1920,
            height=1080,
            tags="bank, currency, india",
            query="indian bank rupee",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/3274777/",
        )
        assert [r.id for r in lookup_stock(catalog, asset_id=rec.id)] == [rec.id]
        assert [
            r.id for r in lookup_stock(catalog, provider_key="pixabay_3274777")
        ] == [rec.id]
        assert [r.id for r in lookup_stock(catalog, query="bank rupee")] == [rec.id]

        banned = ban_stock_asset(
            catalog,
            provider_key="pixabay_3274777",
            reason="watermark on building",
        )
        assert banned.visual_ok is False
        assert banned.reject_reason == "watermark on building"
        assert lookup_stock(catalog, query="bank rupee") == []
        # Rejected row remains inspectable directly by key or ID.
        found_banned = lookup_stock(catalog, provider_key="pixabay_3274777")
        assert len(found_banned) == 1 and found_banned[0].visual_ok is False

        with pytest.raises(LookupError):
            ban_stock_asset(catalog, provider_key="pixabay_9999999", reason="missing")


def test_resplit_beats_updates_wavs_speech_windows_and_timings(
    tmp_path: Path,
) -> None:
    """Re-splitting updates WAVs, validates SpeechWindow rows, and rebuilds total."""
    cfg = load_config()
    ep_dir = tmp_path / "output" / "2026-12-28"
    audio_dir = ep_dir / "audio"
    audio_dir.mkdir(parents=True)

    b1 = ScriptBeat(
        beat_id="beat_01",
        section="story",
        story_id="s1",
        narration="Pehli khabar aaj ki breaking update hai.",
        on_screen_source="The Hindu",
        visual_type="stock_photo",
        stock_query="india parliament",
        source_url="https://example.com/s1",
    )
    b2 = ScriptBeat(
        beat_id="beat_02",
        section="story",
        story_id="s1",
        narration="Doosri line mein naya number aur detail hai.",
        on_screen_source="The Hindu",
        visual_type="stock_photo",
        stock_query="india parliament exterior",
        source_url="https://example.com/s1",
    )
    script = EpisodeScript(
        run_date=date(2026, 12, 28),
        episode_title="Test Episode",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Test Story",
                source_name="The Hindu",
                url="https://example.com/s1",
            )
        ],
        approved=True,
        beats=[b1, b2],
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(indent=2), "utf-8")

    # Intentionally mis-split initial WAVs: beat_01 has most audio, beat_02 is tiny.
    full_samples = _tone_with_gap_wav(
        sample_rate=16000, seg_a_sec=1.0, gap_sec=0.4, seg_b_sec=1.0
    )
    source_wav = audio_dir / "batch_00.wav"
    write_wav_pcm(source_wav, full_samples, 16000)

    b1_wav = audio_dir / "beat_01.wav"
    b2_wav = audio_dir / "beat_02.wav"
    write_wav_pcm(b1_wav, full_samples[: int(1.9 * 16000)], 16000)
    write_wav_pcm(b2_wav, full_samples[int(1.9 * 16000) :], 16000)

    initial_timings = TtsTimingsReport(
        run_date=date(2026, 12, 28),
        voice_id="Puck",
        total_duration_sec=2.4,
        full_audio_path=str(audio_dir / "narration_full.wav"),
        beats=[
            BeatAudioTiming(
                beat_id="beat_01",
                story_id="s1",
                audio_path=str(b1_wav),
                duration_sec=measure_wav_duration(b1_wav),
                sample_rate=16000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
                speech_windows=detect_speech_windows(b1_wav),
            ),
            BeatAudioTiming(
                beat_id="beat_02",
                story_id="s1",
                audio_path=str(b2_wav),
                duration_sec=measure_wav_duration(b2_wav),
                sample_rate=16000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
                speech_windows=detect_speech_windows(b2_wav),
            ),
        ],
    )
    (audio_dir / "timings.json").write_text(
        initial_timings.model_dump_json(indent=2), "utf-8"
    )

    updated = resplit_beats(
        ep_dir,
        ["beat_01", "beat_02"],
        cfg,
        source_wav=source_wav,
    )
    assert len(updated.beats) == 2
    assert 0.8 <= updated.beats[0].duration_sec <= 1.3
    assert 0.8 <= updated.beats[1].duration_sec <= 1.3
    assert updated.beats[0].speech_windows
    assert updated.beats[1].speech_windows
    assert (audio_dir / "narration_full.wav").is_file()

    # Re-parse written JSON from disk to confirm strict Pydantic contract compliance.
    reloaded = TtsTimingsReport.model_validate_json(
        (audio_dir / "timings.json").read_text(encoding="utf-8")
    )
    assert reloaded.total_duration_sec == updated.total_duration_sec

    # Explicit manual split_points_sec override works too.
    manual = resplit_beats(
        ep_dir,
        ["beat_01", "beat_02"],
        cfg,
        source_wav=source_wav,
        split_points_sec=[1.2],
        trim=False,
    )
    assert abs(manual.beats[0].duration_sec - 1.2) < 0.02
    assert abs(manual.beats[1].duration_sec - 1.2) < 0.02

    with pytest.raises(ValueError, match="out of bounds"):
        resplit_beats(
            ep_dir,
            ["beat_01", "beat_02"],
            cfg,
            source_wav=source_wav,
            split_points_sec=[9.9],
        )
