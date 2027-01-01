"""Unit tests for `src.config_loader`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from src.config_loader import (
    ChannelConfig,
    EnvSettings,
    PronunciationConfig,
    SourcesConfig,
    default_project_root,
    load_channel_config,
    load_config,
    load_env_settings,
    load_pronunciation_config,
    load_sources_config,
)


def test_load_repo_configs_with_isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Actual repo config files validate cleanly without reading real .env."""
    for key in (
        "GEMINI_API_KEY",
        "GEMINI_TTS_VOICE_ID",
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "OPENVERSE_API_TOKEN",
        "YOUTUBE_CLIENT_SECRETS_PATH",
    ):
        monkeypatch.delenv(key, raising=False)

    mock_env = tmp_path / ".env"
    mock_env.write_text(
        "GEMINI_API_KEY=test-gemini-key\n"
        "PIXABAY_API_KEY=test-pixabay-key\n"
        "UNSPLASH_ACCESS_KEY=\n"
        "CHANNEL_TIMEZONE=Asia/Kolkata\n"
        "GATHER_TIME_LOCAL=18:00\n"
        "PUBLISH_TIME_LOCAL=19:00\n",
        encoding="utf-8",
    )

    root = default_project_root()
    cfg = load_config(project_root=root, env_file=mock_env)

    assert cfg.project_root == root
    assert cfg.channel.channel.timezone == "Asia/Kolkata"
    assert cfg.channel.audio.language_mode == "hinglish_audio_en_text"
    assert cfg.channel.audio.active_voice == "Puck"
    assert cfg.channel.visuals.allow_scraped_news_images is False
    assert cfg.channel.visuals.low_priority_providers == ["pexels"]
    assert cfg.channel.visuals.enable_openverse_search is True
    assert cfg.channel.visuals.max_opening_card_sec == 5.0
    assert cfg.channel.visuals.max_consecutive_card_sec == 6.0
    assert cfg.channel.visuals.max_non_photo_share_pct == 10.0
    assert len(cfg.sources.enabled_sources) >= 1
    assert cfg.pronunciation.exact_replacements["RBI"] == "R B I"
    assert cfg.env.require_gemini_key() == "test-gemini-key"
    assert cfg.env.UNSPLASH_ACCESS_KEY is None
    assert cfg.env.OPENVERSE_API_TOKEN is None
    assert "test-gemini-key" not in repr(cfg.env)


def test_channel_config_rejects_scraped_news_images() -> None:
    """Copyright invariant: allow_scraped_news_images=True must fail."""
    root = default_project_root()
    raw = yaml.safe_load((root / "config" / "channel.yaml").read_text(encoding="utf-8"))
    raw["visuals"]["allow_scraped_news_images"] = True

    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(raw)


def test_channel_config_rejects_invalid_video_and_schedule_ranges() -> None:
    """Video geometry, beat timing, timezone, and HH:MM bounds checks."""
    root = default_project_root()
    base = yaml.safe_load(
        (root / "config" / "channel.yaml").read_text(encoding="utf-8")
    )

    bad_time = yaml.safe_load(yaml.safe_dump(base))
    bad_time["channel"]["gather_time"] = "25:99"
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(bad_time)

    bad_tz = yaml.safe_load(yaml.safe_dump(base))
    bad_tz["channel"]["timezone"] = "Invalid Zone!"
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(bad_tz)

    bad_zone = yaml.safe_load(yaml.safe_dump(base))
    bad_zone["video"]["visual_zone_height"] = 5000
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(bad_zone)

    bad_beats = yaml.safe_load(yaml.safe_dump(base))
    bad_beats["video"]["beat_min_sec"] = 6.0
    bad_beats["video"]["beat_max_sec"] = 3.0
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(bad_beats)


def test_audio_active_voice_switches_by_language_mode() -> None:
    """active_voice returns Kore for English and Puck for Hindi mode."""
    root = default_project_root()
    raw = yaml.safe_load((root / "config" / "channel.yaml").read_text(encoding="utf-8"))
    raw["audio"]["language_mode"] = "en_audio_en_text"
    cfg = ChannelConfig.model_validate(raw)
    assert cfg.audio.active_voice == cfg.audio.tts_voice_en

    # Deprecated alias hi_audio_en_text maps to hinglish_audio_en_text with warning.
    legacy = yaml.safe_load(yaml.safe_dump(raw))
    legacy["audio"]["language_mode"] = "hi_audio_en_text"
    with pytest.warns(DeprecationWarning, match="hi_audio_en_text"):
        legacy_cfg = ChannelConfig.model_validate(legacy)
    assert legacy_cfg.audio.language_mode == "hinglish_audio_en_text"
    assert legacy_cfg.audio.active_voice == legacy_cfg.audio.tts_voice_hi

    bad = yaml.safe_load(yaml.safe_dump(raw))
    bad["audio"]["language_mode"] = "fr_audio_en_text"
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(bad)


def test_sources_config_filters_enabled_and_validates_bounds() -> None:
    """SourcesConfig exposes enabled_sources and rejects >24h or bad URLs."""
    payload = {
        "sources": [
            {
                "name": "Feed A",
                "url": "https://example.com/rss.xml",
                "category": "tech",
                "trust_tier": 1,
                "enabled": True,
            },
            {
                "name": "Feed B",
                "url": "https://example.org/rss.xml",
                "category": "india",
                "trust_tier": 2,
                "enabled": False,
            },
        ],
        "filtering": {
            "max_age_hours": 24,
            "dedup_similarity_threshold": 0.75,
            "blocked_keywords": ["sponsored"],
        },
    }
    cfg = SourcesConfig.model_validate(payload)
    assert [s.name for s in cfg.enabled_sources] == ["Feed A"]

    payload["filtering"]["max_age_hours"] = 48
    with pytest.raises(ValidationError):
        SourcesConfig.model_validate(payload)


def test_pronunciation_config_rejects_empty_entries() -> None:
    """PronunciationConfig validates non-empty terms and replacements."""
    cfg = PronunciationConfig.model_validate(
        {"_comment": "Note", "exact_replacements": {"API": "A P I"}}
    )
    assert cfg.comment == "Note"
    assert cfg.exact_replacements["API"] == "A P I"

    with pytest.raises(ValidationError):
        PronunciationConfig.model_validate({"exact_replacements": {"": "blank"}})


def test_env_settings_placeholders_and_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Placeholder API keys are treated as unset; missing env_file raises."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=your_gemini_api_key_here\n", encoding="utf-8")
    settings: EnvSettings = load_env_settings(env_file)
    assert settings.get_secret("GEMINI_API_KEY") is None
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        settings.require_gemini_key()

    with pytest.raises(FileNotFoundError):
        load_env_settings(tmp_path / "does_not_exist.env")


def test_config_loaders_reject_missing_or_malformed_files(
    tmp_path: Path,
) -> None:
    """Missing files and non-mapping YAML/JSON roots raise clear errors."""
    with pytest.raises(FileNotFoundError):
        load_channel_config(tmp_path / "missing.yaml")
    with pytest.raises(FileNotFoundError):
        load_sources_config(tmp_path / "missing.yaml")
    with pytest.raises(FileNotFoundError):
        load_pronunciation_config(tmp_path / "missing.json")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("- not\n- a\n- mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_channel_config(bad_yaml)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_pronunciation_config(bad_json)


def test_model_fallback_lists_loaded_from_channel_yaml() -> None:
    """Scripting and TTS fallback model chains come from config/channel.yaml."""
    cfg = load_config()
    assert len(cfg.channel.scripting.fallback_models) >= 1
    assert len(cfg.channel.audio.tts_fallback_models) >= 1
    from src.tts import build_tts_model_chain

    chain = build_tts_model_chain(cfg)
    assert chain[0] == cfg.channel.audio.tts_model
    for model_name in cfg.channel.audio.tts_fallback_models:
        assert model_name in chain


def test_stories_per_episode_capped_at_10() -> None:
    """Channel config sets stories_per_episode=10 and rejects values > 10."""
    cfg = load_config()
    assert cfg.channel.channel.stories_per_episode == 10
    data = cfg.channel.model_dump(mode="python")
    data["channel"]["stories_per_episode"] = 11
    with pytest.raises(ValidationError):
        ChannelConfig.model_validate(data)
