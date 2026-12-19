"""Unit tests for core pipeline schemas (`src.schemas`) and config alignment."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.config_loader import default_project_root, load_config
from src.schemas import (
    BeatTiming,
    BrandedCardVisual,
    CardSpec,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StockPhotoVisual,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
    VisualAsset,
)


def _sample_story() -> StoryItem:
    return StoryItem(
        id="68f4fd9525f9",
        title="150 years on, iconic hanging bridge in Punalur awaits conservation",
        source_name="The Hindu",
        url="https://www.thehindu.com/news/national/kerala/punalur-bridge/article1.ece",
        published_at=datetime(2026, 12, 16, 10, 53, tzinfo=timezone.utc),
        category="india",
        trust_tier=1,
        summary_text="South India's first motorable suspension bridge marks 150 years.",
    )


def _sample_script() -> EpisodeScript:
    return EpisodeScript(
        run_date=date(2026, 12, 16),
        episode_title="Cross-Category Daily Highlights",
        stories_used=[
            StorySourceRef(
                story_id="68f4fd9525f9",
                title="Punalur Bridge",
                source_name="The Hindu",
                url=(
                    "https://www.thehindu.com/news/national/kerala/"
                    "punalur-bridge/article1.ece"
                ),
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                narration="नमस्कार, पेश है आज के मुख्य हाइलाइट्स।",
                on_screen_text="Welcome to Daily Highlights.",
                visual_type="chapter_card",
                visual_query="Daily Highlights",
                on_screen_source="Verified Sources",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="68f4fd9525f9",
                section="story",
                chapter_title="150-Year-Old Punalur Hanging Bridge",
                category="INFRASTRUCTURE · INDIA",
                narration="केरल का पुनालुर झूलता पुल अब 150 साल का हो चुका है।",
                on_screen_text="Kerala's iconic Punalur bridge marks 150 years.",
                visual_type="stat_card",
                visual_query="suspension bridge river",
                stat_value="150 YEARS",
                stat_label="Punalur Suspension Bridge",
                on_screen_source="Source: The Hindu",
                source_url=(
                    "https://www.thehindu.com/news/national/kerala/"
                    "punalur-bridge/article1.ece"
                ),
                motion="zoom_in",
            ),
        ],
    )


def test_story_item_and_bundle_require_tz_aware_timestamps() -> None:
    """StoriesBundle and StoryItem enforce timezone-aware ISO timestamps."""
    story = _sample_story()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 16),
        cutoff_utc=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc),
        stories=[story],
    )
    assert len(bundle.stories) == 1

    with pytest.raises(ValidationError):
        StoryItem(
            id="abcd1234",
            title="Naive Timestamp Story",
            source_name="The Hindu",
            url="https://example.com/news",
            published_at=datetime(2026, 12, 16, 10, 0),
        )


def test_episode_script_defaults_to_hindi_puck_and_unapproved() -> None:
    """EpisodeScript enforces unapproved default, Hindi Puck mode, and tts_text."""
    script = _sample_script()
    assert script.approved is False
    assert script.language_mode == "hinglish_audio_en_text"
    assert script.voice == "Puck"
    assert script.beats[0].tts_text == script.beats[0].narration

    raw = script.model_dump_json()
    restored = EpisodeScript.model_validate_json(raw)
    assert restored == script


def test_script_beat_and_episode_enforce_fact_grounding() -> None:
    """Story/context beats must reference a known story_id and source_url."""
    with pytest.raises(ValidationError):
        ScriptBeat(
            beat_id="beat_bad",
            section="story",
            narration="बिना सोर्स की खबर।",
            visual_type="stock_photo",
            visual_query="city bridge",
            on_screen_source="Source: Unknown",
        )

    with pytest.raises(ValidationError):
        EpisodeScript(
            run_date=date(2026, 12, 16),
            episode_title="Unknown Ref Test",
            stories_used=[
                StorySourceRef(
                    story_id="known_id",
                    title="Known",
                    source_name="The Hindu",
                    url="https://example.com/known",
                )
            ],
            beats=[
                ScriptBeat(
                    beat_id="beat_01",
                    story_id="missing_id",
                    section="story",
                    narration="कुछ हिंदी टेक्स्ट।",
                    visual_type="stock_photo",
                    visual_query="bridge",
                    on_screen_source="Source: The Hindu",
                    source_url="https://example.com/known",
                )
            ],
        )


def test_visual_asset_and_episode_manifest_validate_contracts() -> None:
    """EpisodeManifest validates copyright-safe providers, beat IDs, and totals."""
    asset = VisualAsset(
        beat_id="beat_01",
        local_path="output/2026-12-16/visuals/beat_01.jpg",
        provider="pixabay",
        license="Pixabay Content License",
        source_url="https://pixabay.com/photos/bridge-123/",
        width=1920,
        height=1080,
    )
    manifest = EpisodeManifest(
        run_date=date(2026, 12, 16),
        total_duration_sec=18.2,
        output_video_path="output/2026-12-16/final.mp4",
        beats=[
            BeatTiming(
                beat_id="beat_01",
                audio_path="output/2026-12-16/audio/beat_01.wav",
                duration_sec=17.44,
                tts_model="gemini-3.8-flash-tts",
                visual_asset=asset,
            )
        ],
    )
    assert manifest.language_mode == "hinglish_audio_en_text"
    assert manifest.voice_id == "Puck"
    assert manifest.tts_strategy == "single_batch"

    with pytest.raises(ValidationError):
        VisualAsset(
            beat_id="beat_01",
            local_path="x.jpg",
            provider="scraped_news",  # type: ignore[arg-type]
            license="Unknown",
            source_url="https://news.example.com/img.jpg",
            width=1920,
            height=1080,
        )

    with pytest.raises(ValidationError):
        BeatTiming(
            beat_id="beat_99",
            audio_path="a.wav",
            duration_sec=5.0,
            visual_asset=asset,
        )

    with pytest.raises(ValidationError):
        EpisodeManifest(
            run_date=date(2026, 12, 16),
            total_duration_sec=10.0,
            beats=[
                BeatTiming(
                    beat_id="beat_01",
                    audio_path="a.wav",
                    duration_sec=17.44,
                    visual_asset=asset,
                )
            ],
        )


def test_repo_config_aligns_with_schema_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Loaded repo channel config defaults match EpisodeScript Hindi defaults."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    mock_env = tmp_path / ".env"
    mock_env.write_text("GEMINI_API_KEY=dummy-key\n", encoding="utf-8")

    cfg = load_config(project_root=default_project_root(), env_file=mock_env)
    script = _sample_script()
    assert cfg.channel.audio.language_mode == script.language_mode
    assert cfg.channel.audio.active_voice == script.voice


def test_v2_discriminated_visuals_schema_version_and_legacy_loader() -> None:
    """Explicit stock_query/card union, v2 fields, and v1 legacy upgrade."""
    photo_beat = ScriptBeat(
        beat_id="beat_01",
        story_id="story_01",
        section="story",
        narration="Aaj RBI ne repo rate stable rakha hai.",
        caption_text="Aaj RBI ne repo rate stable rakha hai.",
        on_screen_headline="RBI Holds Repo Rate",
        visual_type="stock_photo",
        stock_query="central bank building india",
        on_screen_source="Source: Livemint",
        source_url="https://example.com/rbi",  # type: ignore[arg-type]
    )
    assert isinstance(photo_beat.visual_spec, StockPhotoVisual)
    assert photo_beat.visual_query == "central bank building india"

    card_beat = ScriptBeat(
        beat_id="beat_02",
        story_id="story_01",
        section="context",
        narration="Repo rate abhi 6.5 percent par hai.",
        visual_type="stat_card",
        card=CardSpec(
            headline="Repo Rate Unchanged",
            stat_value="6.5%",
            stat_label="Policy Rate",
            source_label="Source: Livemint",
        ),
        on_screen_source="Source: Livemint",
        source_url="https://example.com/rbi",  # type: ignore[arg-type]
    )
    assert isinstance(card_beat.visual_spec, BrandedCardVisual)
    assert card_beat.caption_text == card_beat.narration
    assert card_beat.on_screen_headline == "Repo Rate Unchanged"
    assert card_beat.stat_value == "6.5%"

    # Conflicting stock_query on card or card on stock_photo fails validation.
    with pytest.raises(ValidationError):
        ScriptBeat(
            beat_id="bad_1",
            section="intro",
            narration="Welcome",
            visual_type="stock_photo",
            stock_query="office",
            card=CardSpec(headline="Bad"),
            on_screen_source="NAFO",
        )
    with pytest.raises(ValidationError):
        ScriptBeat(
            beat_id="bad_2",
            section="intro",
            narration="Welcome",
            visual_type="stat_card",
            stock_query="office",
            card=CardSpec(headline="Bad"),
            on_screen_source="NAFO",
        )

    # Legacy dict visual_query + missing schema_version upgrades cleanly.
    legacy_beat = ScriptBeat.model_validate(
        {
            "beat_id": "beat_old",
            "story_id": "story_01",
            "section": "context",
            "narration": "Purani news summary.",
            "on_screen_text": "Legacy Stat Headline",
            "visual_type": "stat_card",
            "visual_query": {
                "headline": "Legacy Stat Headline",
                "stat_value": "28 GW",
                "source_label": "Source: ET",
            },
            "on_screen_source": "Source: ET",
            "source_url": "https://example.com/et",
        }
    )
    assert legacy_beat.card is not None
    assert legacy_beat.card.stat_value == "28 GW"
    assert legacy_beat.on_screen_headline == "Legacy Stat Headline"

    script = EpisodeScript(
        run_date=date(2026, 12, 19),
        voice_style_prompt="Clear Hinglish news anchor",
        episode_title="Briefing",
        stories_used=[
            StorySourceRef(
                story_id="story_01",
                title="RBI",
                source_name="Livemint",
                url="https://example.com/rbi",  # type: ignore[arg-type]
            )
        ],
        beats=[photo_beat, card_beat],
    )
    assert script.schema_version == 2
    assert script.voice_style_prompt == "Clear Hinglish news anchor"
    bundle = StoriesBundle(
        run_date=date(2026, 12, 19),
        cutoff_utc=datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc),
        stories=[],
    )
    assert bundle.schema_version == 2
