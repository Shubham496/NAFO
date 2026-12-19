"""Core typed Pydantic v2 data models and stage contracts for TubeProject.

Defines the serialized JSON contracts passed between decoupled pipeline stages
under ``output/YYYY-MM-DD/``:
  - ``stories.json`` (``StoriesBundle``, ``StoryItem``)
  - ``script.json`` (``EpisodeScript``, ``ScriptBeat``, ``StorySourceRef``)
  - ``manifest.json`` (``EpisodeManifest``, ``BeatTiming``, ``VisualAsset``)
"""

from __future__ import annotations

import logging
import warnings
from datetime import date, datetime
from typing import Annotated, Any, Literal, Optional

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

StylePreset = Literal["mews_9x16", "briefing_16x9"]
LanguageMode = Literal["hinglish_audio_en_text", "en_audio_en_text"]
_LANGUAGE_MODE_LOGGER = logging.getLogger(__name__)


def normalize_language_mode(value: Any) -> Any:
    """Map deprecated ``hi_audio_en_text`` to ``hinglish_audio_en_text``."""
    if value == "hi_audio_en_text":
        msg = (
            "language_mode='hi_audio_en_text' is deprecated; "
            "mapping to 'hinglish_audio_en_text'"
        )
        _LANGUAGE_MODE_LOGGER.warning(msg)
        warnings.warn(msg, DeprecationWarning, stacklevel=2)
        return "hinglish_audio_en_text"
    return value


NormalizedLanguageMode = Annotated[
    LanguageMode, BeforeValidator(normalize_language_mode)
]
BeatSection = Literal["hook", "intro", "story", "context", "outro"]
VisualType = Literal[
    "stock_photo",
    "headline_card",
    "chapter_card",
    "stat_card",
    "quote_card",
]
MotionType = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "static"]
AssetProvider = Literal[
    "pixabay",
    "unsplash",
    "pexels",
    "public_domain",
    "local_card",
]
TtsStrategy = Literal["single_batch", "per_segment"]
VideoEncoder = Literal["h264_amf", "libx264", "h264_nvenc", "h264_qsv"]


def _require_non_blank(value: str, field_name: str) -> str:
    """Strip and validate that a required string field is non-empty."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


def _require_tz_aware(value: datetime, field_name: str) -> datetime:
    """Ensure datetime fields carry explicit timezone offset info."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware (ISO-8601)")
    return value


class StoryItem(BaseModel):
    """Single deduplicated news item gathered within the 24-hour window."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=4, max_length=64)
    title: str
    source_name: str
    url: HttpUrl
    published_at: datetime
    category: str = "general"
    trust_tier: int = Field(default=1, ge=1, le=5)
    summary_text: str = ""
    cluster_sources: list[HttpUrl] = Field(default_factory=list)
    trending_topic: Optional[str] = None
    trending_region: Optional[str] = None
    trend_rank: Optional[int] = Field(default=None, ge=1)

    @field_validator("id", "title", "source_name", "category")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))

    @field_validator("published_at")
    @classmethod
    def _check_tz(cls, value: datetime) -> datetime:
        return _require_tz_aware(value, "published_at")


class StoriesBundle(BaseModel):
    """Stage 1 output schema written to ``output/YYYY-MM-DD/stories.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    cutoff_utc: datetime
    stories: list[StoryItem] = Field(default_factory=list)

    @field_validator("cutoff_utc")
    @classmethod
    def _check_cutoff_tz(cls, value: datetime) -> datetime:
        return _require_tz_aware(value, "cutoff_utc")


class StorySourceRef(BaseModel):
    """Source citation record linking an episode script to gathered stories."""

    model_config = ConfigDict(extra="forbid")

    story_id: str
    title: str
    source_name: str
    url: HttpUrl

    @field_validator("story_id", "title", "source_name")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))


class ScriptBeat(BaseModel):
    """Single ordered narration and visual segment inside ``script.json``."""

    model_config = ConfigDict(extra="forbid")

    beat_id: str
    story_id: Optional[str] = None
    section: BeatSection
    chapter_title: Optional[str] = None
    category: Optional[str] = None
    narration: str
    tts_text: Optional[str] = None
    on_screen_text: Optional[str] = None
    visual_type: VisualType
    visual_query: str
    stat_value: Optional[str] = None
    stat_label: Optional[str] = None
    stat_note: Optional[str] = None
    on_screen_source: str
    source_url: Optional[HttpUrl] = None
    motion: MotionType = "zoom_in"

    @field_validator("beat_id", "narration", "visual_query", "on_screen_source")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))

    @model_validator(mode="after")
    def _validate_grounding_and_tts(self) -> ScriptBeat:
        if self.tts_text is None or not self.tts_text.strip():
            self.tts_text = self.narration
        if self.section in {"story", "context"}:
            if not self.story_id or not self.story_id.strip():
                raise ValueError(
                    f"Beat {self.beat_id!r} ({self.section}) requires story_id"
                )
            if self.source_url is None:
                raise ValueError(
                    f"Beat {self.beat_id!r} ({self.section}) requires source_url"
                )
        return self


class EpisodeScript(BaseModel):
    """Stage 2 output schema written to ``output/YYYY-MM-DD/script.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    approved: bool = False
    style_preset: StylePreset = "briefing_16x9"
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    voice: str = "Puck"
    episode_title: str
    stories_used: list[StorySourceRef] = Field(min_length=1)
    beats: list[ScriptBeat] = Field(min_length=1)

    @field_validator("voice", "episode_title")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))

    @model_validator(mode="after")
    def _check_story_references(self) -> EpisodeScript:
        known_ids = {ref.story_id for ref in self.stories_used}
        for beat in self.beats:
            if beat.story_id is not None and beat.story_id not in known_ids:
                raise ValueError(
                    f"Beat {beat.beat_id!r} references unknown "
                    f"story_id {beat.story_id!r}"
                )
        return self


class VisualAsset(BaseModel):
    """Copyright-safe visual asset and license metadata for one beat."""

    model_config = ConfigDict(extra="forbid")

    beat_id: str
    local_path: str
    provider: AssetProvider
    license: str
    source_url: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    story_source_url: Optional[HttpUrl] = None

    @field_validator("beat_id", "local_path", "license", "source_url")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))


class BeatTiming(BaseModel):
    """Exact audio duration and paired visual asset for an assembled beat."""

    model_config = ConfigDict(extra="forbid")

    beat_id: str
    audio_path: str
    duration_sec: float = Field(gt=0.0)
    tts_model: Optional[str] = None
    visual_asset: VisualAsset

    @field_validator("beat_id", "audio_path")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))

    @model_validator(mode="after")
    def _match_visual_beat(self) -> BeatTiming:
        if self.visual_asset.beat_id != self.beat_id:
            raise ValueError(
                f"BeatTiming {self.beat_id!r} does not match "
                f"visual_asset.beat_id {self.visual_asset.beat_id!r}"
            )
        return self


class EpisodeManifest(BaseModel):
    """Stages 3–5 audit manifest written to ``output/YYYY-MM-DD/manifest.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: date
    style_preset: StylePreset = "briefing_16x9"
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    voice_id: str = "Puck"
    tts_strategy: TtsStrategy = "single_batch"
    encoder: VideoEncoder = "h264_amf"
    total_duration_sec: float = Field(gt=0.0)
    output_video_path: Optional[str] = None
    thumbnail_path: Optional[str] = None
    captions_path: Optional[str] = None
    beats: list[BeatTiming] = Field(min_length=1)

    @field_validator("voice_id")
    @classmethod
    def _non_blank_voice(cls, value: str) -> str:
        return _require_non_blank(value, "voice_id")

    @model_validator(mode="after")
    def _check_timeline_consistency(self) -> EpisodeManifest:
        sum_beats = sum(beat.duration_sec for beat in self.beats)
        if self.total_duration_sec + 0.05 < sum_beats:
            raise ValueError(
                f"total_duration_sec ({self.total_duration_sec:.2f}) cannot be "
                f"less than sum of beat durations ({sum_beats:.2f})"
            )
        return self
