"""Unit tests for `src.review_pack` contact-sheet & digest generator."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PIL import Image

from src.config_loader import load_config
from src.review_pack import _build_tile_specs, generate_review_pack
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)


def _write_fixture_episode(ep_dir: Path) -> tuple[EpisodeScript, EpisodeManifest]:
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "final.mp4").write_bytes(b"fake-mp4")

    beats = [
        ScriptBeat(
            beat_id="beat_00",
            section="story",
            story_id="s1",
            chapter_title="Story One",
            narration="Pehli khabar ka simple test narration text hai.",
            on_screen_source="The Hindu",
            visual_type="stock_photo",
            stock_query="india parliament",
            source_url="https://example.com/s1",
        ),
        ScriptBeat(
            beat_id="beat_01",
            section="story",
            story_id="s1",
            chapter_title="Story One",
            narration="Yeh fallback card beat hai jo photo ki jagah aaya.",
            on_screen_source="The Hindu",
            visual_type="stock_photo",
            stock_query="new delhi court",
            source_url="https://example.com/s1",
        ),
        ScriptBeat(
            beat_id="beat_02",
            section="story",
            story_id="s2",
            chapter_title="Story Two",
            narration="Doosri kahani ka photo beat test duration ke saath.",
            on_screen_source="Livemint",
            visual_type="stock_photo",
            stock_query="mumbai skyline",
            source_url="https://example.com/s2",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=True,
        episode_title="Review Pack Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Story One",
                source_name="The Hindu",
                url="https://example.com/s1",
            ),
            StorySourceRef(
                story_id="s2",
                title="Story Two",
                source_name="Livemint",
                url="https://example.com/s2",
            ),
        ],
        beats=beats,
    )
    manifest = EpisodeManifest(
        run_date=date(2027, 1, 1),
        style_preset="briefing_16x9",
        total_duration_sec=14.0,
        beats=[
            BeatTiming(
                beat_id="beat_00",
                audio_path=str(ep_dir / "audio" / "beat_00.wav"),
                duration_sec=3.5,
                start_sec=0.0,
                visual_asset=VisualAsset(
                    beat_id="beat_00",
                    local_path="photo_0.jpg",
                    provider="unsplash",
                    license="Unsplash License",
                    source_url="https://unsplash.com/0",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_01",
                audio_path=str(ep_dir / "audio" / "beat_01.wav"),
                duration_sec=6.0,
                start_sec=3.65,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path="card_1.png",
                    provider="local_card",
                    license="Original Branded Card",
                    source_url="local",
                    width=1920,
                    height=1080,
                ),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path=str(ep_dir / "audio" / "beat_02.wav"),
                duration_sec=4.0,
                start_sec=10.1,
                visual_asset=VisualAsset(
                    beat_id="beat_02",
                    local_path="photo_2.jpg",
                    provider="pixabay",
                    license="Pixabay Content License",
                    source_url="https://pixabay.com/2",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(indent=2), "utf-8")
    (ep_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), "utf-8")
    return script, manifest


def test_build_tile_specs_includes_card_boundary_transitions_and_filter(
    tmp_path: Path,
) -> None:
    cfg = load_config()
    script, manifest = _write_fixture_episode(tmp_path / "ep")

    specs = _build_tile_specs(script, manifest, cfg, include_transitions=True)
    # 3 mid frames + 2 card/photo transitions (beat_00->beat_01, beat_01->beat_02)
    assert [s["kind"] for s in specs] == [
        "mid",
        "transition",
        "mid",
        "transition",
        "mid",
    ]
    assert specs[2]["is_fallback"] is True
    assert specs[2]["is_long_hold"] is True
    # Uses persisted gap-aware start_sec=3.65 + 6.0*0.5 = 6.65
    assert abs(float(specs[2]["timestamp_sec"]) - 6.65) < 1e-6

    ch1_only = _build_tile_specs(
        script, manifest, cfg, only_chapters={"ch_01"}, include_transitions=True
    )
    assert [s["chapter_id"] for s in ch1_only] == ["ch_01", "ch_01"]


def test_generate_review_pack_renders_sheets_and_digest(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = load_config()
    ep_dir = tmp_path / "output" / "2027-01-01"
    _write_fixture_episode(ep_dir)

    def _fake_extract(
        ffmpeg_exe: str,
        video_path: Path,
        timestamp_sec: float,
        dest_path: Path,
        width: int,
        height: int,
    ) -> bool:
        Image.new("RGB", (width, height), (40, 90, 180)).save(dest_path)
        return True

    monkeypatch.setattr("src.review_pack._extract_frame", _fake_extract)
    sheets, digest = generate_review_pack(ep_dir, cfg, cols=2, rows=2)

    assert len(sheets) == 2
    assert all(p.is_file() for p in sheets)
    assert digest.is_file()
    text = digest.read_text(encoding="utf-8")
    assert "Fallback cards (1)**: beat_01" in text
    assert "Long holds >5.5s (1)**: beat_01" in text
    assert not (ep_dir / "review" / "_frames").exists()
