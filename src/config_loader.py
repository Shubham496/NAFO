"""Configuration loader and Pydantic validation for TubeProject.

Loads and validates runtime secrets (`.env`), channel/pipeline settings
(`config/channel.yaml`), curated RSS feed sources (`config/sources.yaml`),
and TTS pronunciation mappings (`config/pronunciation.json`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.schemas import NormalizedLanguageMode
from src.theme import ThemeConfig, load_theme_config

_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_TZ_RE = re.compile(r"^[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)*$")
_PLACEHOLDER_VALUES = {
    "",
    "your_gemini_api_key_here",
    "your_pexels_api_key_here",
    "your_pixabay_api_key_here",
}


def _validate_hhmm(value: str) -> str:
    """Validate 24-hour HH:MM time strings."""
    cleaned = value.strip()
    if not _HHMM_RE.match(cleaned):
        raise ValueError(f"Expected 24-hour HH:MM time, got {value!r}")
    return cleaned


def _validate_timezone(value: str) -> str:
    """Validate an IANA-style timezone string (e.g. 'Asia/Kolkata')."""
    cleaned = value.strip()
    if not cleaned or not _TZ_RE.match(cleaned):
        raise ValueError(f"Invalid timezone identifier: {value!r}")
    return cleaned


def _blank_to_none(value: Any) -> Any:
    """Normalize blank strings to None for optional settings."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _read_yaml_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML file and ensure its root node is a dictionary."""
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping at root of {path}")
    return data


def _read_json_mapping(path: Path) -> dict[str, Any]:
    """Read a JSON file and ensure its root node is a dictionary."""
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object at root of {path}")
    return data


class EnvSettings(BaseSettings):
    """Runtime environment variables and secrets loaded from `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # Ignore unrelated OS env vars while matching .env keys exactly.
        extra="ignore",
        case_sensitive=True,
    )

    GEMINI_API_KEY: Optional[SecretStr] = None
    GEMINI_TTS_VOICE_ID: Optional[str] = None
    PEXELS_API_KEY: Optional[SecretStr] = None
    PIXABAY_API_KEY: Optional[SecretStr] = None
    UNSPLASH_ACCESS_KEY: Optional[SecretStr] = None
    OPENVERSE_API_TOKEN: Optional[SecretStr] = None
    CHANNEL_TIMEZONE: str = "Asia/Kolkata"
    GATHER_TIME_LOCAL: str = "18:00"
    PUBLISH_TIME_LOCAL: str = "19:00"
    YOUTUBE_CLIENT_SECRETS_PATH: Optional[str] = None
    META_FB_PAGE_ID: Optional[str] = None
    META_IG_USER_ID: Optional[str] = None
    META_PAGE_ACCESS_TOKEN: Optional[SecretStr] = None
    META_GRAPH_API_VERSION: str = "v22.0"
    R2_ENDPOINT_URL: Optional[str] = None
    R2_ACCESS_KEY_ID: Optional[SecretStr] = None
    R2_SECRET_ACCESS_KEY: Optional[SecretStr] = None
    R2_BUCKET_NAME: Optional[str] = None
    R2_PUBLIC_BASE_URL: Optional[str] = None

    @field_validator(
        "GEMINI_API_KEY",
        "GEMINI_TTS_VOICE_ID",
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "OPENVERSE_API_TOKEN",
        "YOUTUBE_CLIENT_SECRETS_PATH",
        "META_FB_PAGE_ID",
        "META_IG_USER_ID",
        "META_PAGE_ACCESS_TOKEN",
        "R2_ENDPOINT_URL",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET_NAME",
        "R2_PUBLIC_BASE_URL",
        mode="before",
    )
    @classmethod
    def _normalize_optional(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("CHANNEL_TIMEZONE")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @field_validator("GATHER_TIME_LOCAL", "PUBLISH_TIME_LOCAL")
    @classmethod
    def _check_time(cls, value: str) -> str:
        return _validate_hhmm(value)

    def get_secret(self, field_name: str) -> Optional[str]:
        """Return a non-placeholder secret value or None."""
        val = getattr(self, field_name, None)
        if val is None:
            return None
        raw = val.get_secret_value() if isinstance(val, SecretStr) else str(val)
        cleaned = raw.strip()
        if cleaned in _PLACEHOLDER_VALUES:
            return None
        return cleaned

    def require_gemini_key(self) -> str:
        """Return the configured Gemini API key or raise ValueError."""
        key = self.get_secret("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY is missing or unset in .env")
        return key


class ChannelMetaConfig(BaseModel):
    """Top-level channel metadata and daily production schedule."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    brand_badge: str = Field(min_length=1, max_length=10)
    theme: str = Field(default="nafo_crimson_wire", min_length=1)
    niche: str = Field(min_length=1)
    timezone: str
    gather_time: str
    publish_time: str
    lookback_hours: int = Field(gt=0, le=24)
    stories_per_episode: int = Field(default=10, ge=1, le=10)
    test_stories_per_episode: int = Field(default=4, ge=1, le=10)
    default_run_mode: Literal["production", "test"] = "production"

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @field_validator("gather_time", "publish_time")
    @classmethod
    def _check_hhmm(cls, value: str) -> str:
        return _validate_hhmm(value)


class ScriptingConfig(BaseModel):
    """LLM script generation settings."""

    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1)
    fallback_models: list[str] = Field(
        default_factory=lambda: [
            "gemini-3.8-flash",
            "gemini-3.5-flash",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash-lite",
        ]
    )
    max_beats_per_short: int = Field(ge=1, le=20)
    min_beats_per_story: int = Field(default=4, ge=1, le=10)
    max_beats_per_story: int = Field(default=6, ge=2, le=12)
    target_duration_minutes: float = Field(default=9.0, gt=0.5, le=30.0)
    test_min_beats_per_story: int = Field(default=2, ge=1, le=10)
    test_max_beats_per_story: int = Field(default=4, ge=2, le=10)
    test_target_duration_minutes: float = Field(default=1.35, gt=0.5, le=10.0)


class VideoConfig(BaseModel):
    """Video layout preset, dimensions, pacing, and caption styling."""

    model_config = ConfigDict(extra="forbid")

    style_preset: Literal["mews_9x16", "briefing_16x9"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    visual_zone_height: int = Field(gt=0)
    long_form_width: int = Field(gt=0)
    long_form_height: int = Field(gt=0)
    fps: int = Field(gt=0, le=120)
    beat_min_sec: float = Field(gt=0)
    beat_max_sec: float = Field(gt=0)
    ken_burns_zoom: float = Field(ge=1.0, le=2.0)
    caption_style: Literal["karaoke_magenta_pill", "bottom_bar"]
    skip_intro_card: bool = False

    @model_validator(mode="after")
    def _check_ranges(self) -> VideoConfig:
        if self.visual_zone_height > self.height:
            raise ValueError(
                "visual_zone_height cannot exceed video height "
                f"({self.visual_zone_height} > {self.height})"
            )
        if self.beat_max_sec < self.beat_min_sec:
            raise ValueError(
                "beat_max_sec must be >= beat_min_sec "
                f"({self.beat_max_sec} < {self.beat_min_sec})"
            )
        return self


class AudioConfig(BaseModel):
    """TTS models, language mode, voices, and loudness mixing targets."""

    model_config = ConfigDict(extra="forbid")

    tts_model: str = Field(min_length=1)
    tts_draft_model: str = Field(min_length=1)
    tts_fallback_models: list[str] = Field(
        default_factory=lambda: [
            "gemini-3.8-flash-tts",
            "gemini-3.8-flash-lite-tts",
            "gemini-3.1-flash-tts-preview",
        ]
    )
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    tts_voice_en: str = Field(min_length=1)
    tts_voice_hi: str = Field(min_length=1)
    tts_style_prompt: Optional[str] = (
        "Natural Indian English-Hindi (Hinglish) news-anchor style, "
        "clear, confident, moderate pace; pronounce English words in English."
    )
    tts_retry_max: int = Field(ge=0, le=20)
    tts_retry_backoff_sec: float = Field(ge=0.0)
    target_lufs: float = Field(ge=-30.0, le=0.0)
    true_peak_db: float = Field(ge=-12.0, le=0.0)
    music_volume_db: float = Field(ge=-60.0, le=0.0)
    gap_between_beats_sec: float = Field(ge=0.0, le=5.0)
    gap_between_stories_sec: float = Field(ge=0.0, le=5.0)

    @property
    def active_voice(self) -> str:
        """Return the active TTS speaker for the configured language mode."""
        if self.language_mode == "hinglish_audio_en_text":
            return self.tts_voice_hi
        return self.tts_voice_en


class VisualsConfig(BaseModel):
    """Stock media providers and copyright safety constraints."""

    model_config = ConfigDict(extra="forbid")

    primary_provider: Literal["pixabay", "unsplash", "pexels", "openverse"]
    fallback_provider: Literal["pixabay", "unsplash", "pexels", "openverse"]
    # Providers listed here are always queried/sampled strictly last.
    low_priority_providers: list[
        Literal["pixabay", "unsplash", "pexels", "openverse"]
    ] = Field(default_factory=list)
    # Typed as Literal[False] so config validation hard-blocks news image scraping.
    allow_scraped_news_images: Literal[False] = False
    min_stock_width: int = Field(ge=320)
    min_stock_height: int = Field(ge=320)
    min_local_pool_size: int = Field(default=3, ge=1, le=50)
    reuse_cooldown_days: int = Field(default=0, ge=0, le=365)
    enable_public_domain_search: bool = True
    enable_openverse_search: bool = True
    # F43 zero-AI image-gap limits (opening has no exemption).
    max_opening_card_sec: float = Field(default=5.0, ge=0.0, le=60.0)
    max_consecutive_card_sec: float = Field(default=6.0, ge=0.0, le=120.0)
    max_non_photo_share_pct: float = Field(default=10.0, ge=0.0, le=100.0)


class ChannelConfig(BaseModel):
    """Validated schema for `config/channel.yaml`."""

    model_config = ConfigDict(extra="forbid")

    channel: ChannelMetaConfig
    scripting: ScriptingConfig
    video: VideoConfig
    audio: AudioConfig
    visuals: VisualsConfig


class NewsSource(BaseModel):
    """Single curated RSS/Atom news source entry."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    url: HttpUrl
    category: str = Field(min_length=1)
    trust_tier: int = Field(ge=1, le=5)
    enabled: bool = True


class SourceFiltering(BaseModel):
    """Time-window, deduplication, and keyword filter settings."""

    model_config = ConfigDict(extra="forbid")

    max_age_hours: int = Field(gt=0, le=24)
    dedup_similarity_threshold: float = Field(ge=0.0, le=1.0)
    cross_day_dedup_enabled: bool = True
    cross_day_dedup_days: int = Field(default=5, ge=0, le=30)
    blocked_keywords: list[str] = Field(default_factory=list)


class TrendSource(BaseModel):
    """Public trending-topics source (Twitter/X aggregator or Google Trends)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    url: HttpUrl
    kind: Literal["trends24", "google_trends_rss", "rss"] = "trends24"
    region: str = Field(default="IN", min_length=2, max_length=8)
    priority: int = Field(default=1, ge=1, le=5)
    enabled: bool = True


class TrendsConfig(BaseModel):
    """Trending topic discovery and Indian priority boost configuration."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    max_trends_per_source: int = Field(default=10, ge=1, le=50)
    max_news_queries: int = Field(default=5, ge=0, le=20)
    require_latin_script: bool = True
    blocked_keywords: list[str] = Field(default_factory=list)
    blocked_domains: list[str] = Field(default_factory=list)
    news_search_url_template: str = (
        "https://news.google.com/rss/search"
        "?q={query}+India&hl=en-IN&gl=IN&ceid=IN:en"
    )
    sources: list[TrendSource] = Field(default_factory=list)


class ShareabilityBucket(BaseModel):
    """Keyword bucket and ranking weight for shareability scoring."""

    model_config = ConfigDict(extra="forbid")

    weight: float = Field(default=1.0, ge=0.0, le=5.0)
    keywords: list[str] = Field(default_factory=list)


class RankingConfig(BaseModel):
    """Deterministic story ranking boosts applied during Stage 1 clustering."""

    model_config = ConfigDict(extra="forbid")

    max_shareability_boost: float = Field(default=4.0, ge=0.0, le=10.0)
    buckets: dict[str, ShareabilityBucket] = Field(default_factory=dict)


class SourcesConfig(BaseModel):
    """Validated schema for `config/sources.yaml`."""

    model_config = ConfigDict(extra="forbid")

    sources: list[NewsSource] = Field(min_length=1)
    filtering: SourceFiltering
    trends: TrendsConfig = Field(default_factory=TrendsConfig)
    ranking: RankingConfig = Field(default_factory=RankingConfig)

    @property
    def enabled_sources(self) -> list[NewsSource]:
        """Return only enabled news sources."""
        return [source for source in self.sources if source.enabled]

    @property
    def enabled_trend_sources(self) -> list[TrendSource]:
        """Return enabled trend feeds ordered by priority (India first)."""
        if not self.trends.enabled:
            return []
        enabled = [src for src in self.trends.sources if src.enabled]
        # Rank Indian feeds ahead of global feeds before comparing priority ints.
        return sorted(
            enabled,
            key=lambda s: (0 if s.region.upper() == "IN" else 1, s.priority),
        )


class PronunciationConfig(BaseModel):
    """Validated schema for `config/pronunciation.json`."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    # Allow _comment documentation keys inside config/pronunciation.json.
    comment: Optional[str] = Field(default=None, alias="_comment")
    exact_replacements: dict[str, str] = Field(default_factory=dict)

    @field_validator("exact_replacements")
    @classmethod
    def _validate_entries(cls, value: dict[str, str]) -> dict[str, str]:
        for term, spoken in value.items():
            if not term.strip() or not spoken.strip():
                raise ValueError("Pronunciation keys and values must be non-empty")
        return value


class AppConfig(BaseModel):
    """Unified validated configuration bundle for TubeProject."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    project_root: Path
    env: EnvSettings
    channel: ChannelConfig
    sources: SourcesConfig
    pronunciation: PronunciationConfig
    theme: Optional[ThemeConfig] = None


def default_project_root() -> Path:
    """Resolve the repository root relative to `src/config_loader.py`."""
    return Path(__file__).resolve().parent.parent


def load_env_settings(env_file: Optional[Path] = None) -> EnvSettings:
    """Load and validate environment settings from `.env` and OS env."""
    if env_file is None:
        # Disable implicit CWD .env lookup so tests don't leak local secrets.
        return EnvSettings(_env_file=None)
    if not env_file.is_file():
        raise FileNotFoundError(f"Environment file not found: {env_file}")
    return EnvSettings(_env_file=env_file)


def load_channel_config(path: Path) -> ChannelConfig:
    """Load and validate `config/channel.yaml`."""
    return ChannelConfig.model_validate(_read_yaml_mapping(path))


def load_sources_config(path: Path) -> SourcesConfig:
    """Load and validate `config/sources.yaml`."""
    return SourcesConfig.model_validate(_read_yaml_mapping(path))


def load_pronunciation_config(path: Path) -> PronunciationConfig:
    """Load and validate `config/pronunciation.json`."""
    return PronunciationConfig.model_validate(_read_json_mapping(path))


def load_config(
    project_root: Optional[Path] = None,
    env_file: Optional[Path] = None,
) -> AppConfig:
    """Load and validate all TubeProject configuration files."""
    root = (project_root or default_project_root()).resolve()
    # Default to <project_root>/.env when present, independent of current CWD.
    resolved_env = env_file
    if resolved_env is None:
        candidate = root / ".env"
        if candidate.is_file():
            resolved_env = candidate

    config_dir = root / "config"
    theme_path = config_dir / "theme.yaml"
    theme_cfg = load_theme_config(theme_path) if theme_path.is_file() else None
    return AppConfig(
        project_root=root,
        env=load_env_settings(resolved_env),
        channel=load_channel_config(config_dir / "channel.yaml"),
        sources=load_sources_config(config_dir / "sources.yaml"),
        pronunciation=load_pronunciation_config(config_dir / "pronunciation.json"),
        theme=theme_cfg,
    )
