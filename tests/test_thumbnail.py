"""Unit tests for Stage 5/6 high-contrast 1280x720 episode thumbnail generator."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from src.config_loader import AppConfig, load_config
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)
from src.thumbnail import (
    THUMBNAIL_HEIGHT,
    THUMBNAIL_WIDTH,
    generate_episode_thumbnail,
)


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    return load_config(env_file=env_file)


def _make_photo(path: Path, color: tuple[int, int, int], size: tuple[int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="JPEG")


def _build_episode_fixture(
    ep_dir: Path,
    *,
    num_stories: int = 4,
    style_preset: str = "briefing_16x9",
    approved: bool = True,
    with_manifest: bool = True,
) -> tuple[Path, Path]:
    colors = [
        (20, 90, 160),
        (25, 130, 85),
        (165, 70, 30),
        (95, 50, 145),
    ]
    categories = ["INFRA", "AI", "EV", "CYBER"]
    stories: list[StorySourceRef] = []
    beats: list[ScriptBeat] = []
    timings: list[BeatTiming] = []

    for idx in range(num_stories):
        sid = f"s{idx + 1}"
        stories.append(
            StorySourceRef(
                story_id=sid,
                title=f"Story {idx + 1} Title",
                source_name="The Hindu",
                url=f"https://example.com/{idx + 1}",
            )
        )
        photo_path = ep_dir / "visuals" / f"beat_{idx + 1:02d}.jpg"
        _make_photo(photo_path, colors[idx % len(colors)], (1280, 720))

        beat_id = f"beat_{idx + 1:02d}"
        beats.append(
            ScriptBeat(
                beat_id=beat_id,
                story_id=sid,
                section="story",
                chapter_title=f"{categories[idx % 4]} Update {idx + 1}",
                category=f"{categories[idx % 4]} · INDIA",
                narration="महत्वपूर्ण समाचार अपडेट।",
                on_screen_text=f"Key Headline Number {idx + 1} Across India",
                visual_type="stock_photo",
                visual_query="infrastructure highway bridge",
                on_screen_source="Source: The Hindu",
                source_url=f"https://example.com/{idx + 1}",
                motion="zoom_in",
            )
        )
        timings.append(
            BeatTiming(
                beat_id=beat_id,
                audio_path=str(ep_dir / "audio" / f"{beat_id}.wav"),
                duration_sec=4.0,
                visual_asset=VisualAsset(
                    beat_id=beat_id,
                    local_path=str(photo_path),
                    provider="pixabay",
                    license="Pixabay License",
                    source_url=f"https://pixabay.com/photos/{idx + 1}",
                    width=1280,
                    height=720,
                    story_source_url=f"https://example.com/{idx + 1}",
                ),
            )
        )

    script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=approved,
        style_preset=style_preset,  # type: ignore[arg-type]
        language_mode="hi_audio_en_text",
        voice="Puck",
        episode_title="Evening News Briefing",
        stories_used=stories,
        beats=beats,
    )
    ep_dir.mkdir(parents=True, exist_ok=True)
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    manifest_path = ep_dir / "manifest.json"
    if with_manifest:
        manifest = EpisodeManifest(
            run_date=date(2026, 12, 18),
            style_preset=style_preset,  # type: ignore[arg-type]
            total_duration_sec=sum(t.duration_sec for t in timings),
            beats=timings,
        )
        manifest_path.write_text(
            manifest.model_dump_json(indent=2), encoding="utf-8"
        )
    return script_path, manifest_path


def test_collage_thumbnail_generation_and_manifest_update(tmp_path: Path) -> None:
    """4-panel collage renders 1280x720 RGB PNG with distinct quadrants & banner."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    script_path, manifest_path = _build_episode_fixture(
        ep_dir, num_stories=4, style_preset="briefing_16x9", approved=True
    )

    thumb_path, updated_manifest = generate_episode_thumbnail(
        script_path, cfg, output_dir=ep_dir
    )
    assert thumb_path.is_file()
    assert updated_manifest is not None
    assert updated_manifest.thumbnail_path == str(thumb_path)

    reloaded = EpisodeManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    assert reloaded.thumbnail_path == str(thumb_path)

    with Image.open(thumb_path) as img:
        assert img.size == (THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        assert img.mode == "RGB"
        # Top-right vs bottom-left vs bottom-right corners preserve distinct tiles.
        tr = img.getpixel((1100, 120))
        bl = img.getpixel((180, 600))
        br = img.getpixel((1100, 600))
        assert tr != bl and bl != br and tr != br
        # Central banner dark backdrop contrasts strongly against corner brightness.
        banner_bg = img.getpixel((160, 360))
        assert max(banner_bg) < 40


def test_hero_thumbnail_fallback_and_mews_preset(tmp_path: Path) -> None:
    """Hero layout renders 1280x720 high-contrast strips for 9:16 & <4 visuals."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18-shorts"
    script_path, _ = _build_episode_fixture(
        ep_dir,
        num_stories=1,
        style_preset="mews_9x16",
        approved=True,
        with_manifest=False,
    )

    thumb_path, manifest = generate_episode_thumbnail(
        script_path,
        cfg,
        output_dir=ep_dir,
        title_override="National Grid Expansion Crosses Major Milestone",
    )
    assert manifest is None
    assert thumb_path.is_file()
    with Image.open(thumb_path) as img:
        assert img.size == (THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        # Verify white highlight strip pixels exist in the lower headline region.
        lower = img.crop((40, 480, 900, 690)).get_flattened_data()
        white_pixels = sum(1 for r, g, b in lower if r > 240 and g > 240 and b > 240)
        assert white_pixels > 5000


def test_thumbnail_approval_gate_and_collage_validation(tmp_path: Path) -> None:
    """Unapproved scripts block unless overridden; collage enforces >= 4 visuals."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18-gate"
    script_path, _ = _build_episode_fixture(
        ep_dir, num_stories=2, style_preset="briefing_16x9", approved=False
    )

    with pytest.raises(PermissionError, match="not approved"):
        generate_episode_thumbnail(script_path, cfg, output_dir=ep_dir)

    with pytest.raises(ValueError, match="fewer than 4"):
        generate_episode_thumbnail(
            script_path,
            cfg,
            output_dir=ep_dir,
            layout="collage",
            allow_unapproved=True,
        )

    # Auto layout falls back cleanly to hero when < 4 distinct visuals exist.
    thumb_path, _ = generate_episode_thumbnail(
        script_path, cfg, output_dir=ep_dir, allow_unapproved=True
    )
    assert thumb_path.is_file()
