"""Core typed Pydantic v2 data models and stage contracts for TubeProject.

Defines the serialized JSON contracts passed between decoupled pipeline stages
under ``output/YYYY-MM-DD/``:
  - ``stories.json`` (``StoriesBundle``, ``StoryItem``)
  - ``script.json`` (``EpisodeScript``, ``ScriptBeat``, ``StorySourceRef``)
  - ``visuals.json`` (``VisualsManifest``, ``VisualAsset``)
  - ``manifest.json`` (``EpisodeManifest``, ``BeatTiming``, ``VisualAsset``)
"""

from __future__ import annotations

import logging
import warnings
from datetime import date, datetime
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)

StylePreset = Literal["mews_9x16", "briefing_16x9"]
LanguageMode = Literal["hinglish_audio_en_text", "en_audio_en_text"]
_LANGUAGE_MODE_LOGGER = logging.getLogger(__name__)


def normalize_language_mode(value: Any) -> Any:
    """Map deprecated ``hi_audio_en_text`` to ``hinglish_audio_en_text``."""
    # Use BeforeValidator so deprecated aliases are normalized before Literal check.
    # Otherwise Pydantic rejects 'hi_audio_en_text' prior to model validation.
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
    "openverse",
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
    is_update: bool = False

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

    schema_version: int = Field(default=2, ge=1)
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


class CardSpec(BaseModel):
    """Explicit card payload for non-stock branded card beats (T-C2)."""

    model_config = ConfigDict(extra="forbid")

    headline: str
    stat_value: Optional[str] = None
    stat_label: Optional[str] = None
    stat_note: Optional[str] = None
    source_label: str = ""

    @field_validator("headline")
    @classmethod
    def _non_blank_headline(cls, value: str) -> str:
        return _require_non_blank(value, "card.headline")


class StockPhotoVisual(BaseModel):
    """Discriminated union branch for stock-photo beats."""

    model_config = ConfigDict(extra="forbid")

    visual_type: Literal["stock_photo"]
    stock_query: str

    @field_validator("stock_query")
    @classmethod
    def _non_blank_query(cls, value: str) -> str:
        return _require_non_blank(value, "stock_query")


class BrandedCardVisual(BaseModel):
    """Discriminated union branch for locally rendered card beats."""

    model_config = ConfigDict(extra="forbid")

    visual_type: Literal["headline_card", "chapter_card", "stat_card", "quote_card"]
    card: CardSpec


BeatVisualSpec = Annotated[
    Union[StockPhotoVisual, BrandedCardVisual],
    Field(discriminator="visual_type"),
]
_VISUAL_SPEC_ADAPTER: TypeAdapter[BeatVisualSpec] = TypeAdapter(BeatVisualSpec)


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
    caption_text: Optional[str] = None
    english_text: Optional[str] = None
    on_screen_headline: Optional[str] = None
    visual_type: VisualType
    stock_query: Optional[str] = None
    card: Optional[CardSpec] = None
    stat_value: Optional[str] = None
    stat_label: Optional[str] = None
    stat_note: Optional[str] = None
    on_screen_source: str
    source_url: Optional[HttpUrl] = None
    motion: MotionType = "zoom_in"

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy_beat(cls, data: Any) -> Any:
        """Accept legacy v1 ``visual_query`` / ``on_screen_text`` shapes."""
        if not isinstance(data, dict):
            return data
        raw = dict(data)
        # Pop deprecated keys up front because extra="forbid" rejects unknown fields.
        legacy_screen = raw.pop("on_screen_text", None)
        if (
            not raw.get("on_screen_headline")
            and isinstance(legacy_screen, str)
            and legacy_screen.strip()
        ):
            raw["on_screen_headline"] = legacy_screen.strip()

        legacy_vq = raw.pop("visual_query", None)
        vtype = raw.get("visual_type")
        if vtype == "stock_photo":
            if raw.get("stock_query") is None and legacy_vq is not None:
                if isinstance(legacy_vq, dict):
                    raw["stock_query"] = str(
                        legacy_vq.get("query")
                        or legacy_vq.get("stock_query")
                        or legacy_vq.get("headline")
                        or ""
                    )
                else:
                    raw["stock_query"] = str(legacy_vq)
        elif vtype in {"headline_card", "chapter_card", "stat_card", "quote_card"}:
            if raw.get("card") is None:
                if isinstance(legacy_vq, dict):
                    headline = str(
                        legacy_vq.get("headline")
                        or raw.get("on_screen_headline")
                        or raw.get("chapter_title")
                        or ""
                    ).strip()
                    raw["card"] = {
                        "headline": headline,
                        "stat_value": legacy_vq.get("stat_value")
                        or raw.get("stat_value"),
                        "stat_label": legacy_vq.get("stat_label")
                        or raw.get("stat_label"),
                        "stat_note": legacy_vq.get("stat_note") or raw.get("stat_note"),
                        "source_label": str(
                            legacy_vq.get("source_label")
                            or raw.get("on_screen_source")
                            or ""
                        ),
                    }
                else:
                    # Preserve an explicit empty string so downstream validation fails
                    # loudly instead of silently masking it with on_screen_headline.
                    vq_str = str(legacy_vq).strip() if legacy_vq is not None else ""
                    if legacy_vq is not None and not vq_str:
                        headline = ""
                    else:
                        headline = (
                            raw.get("on_screen_headline")
                            or raw.get("chapter_title")
                            or vq_str
                            or ""
                        ).strip()
                    if headline:
                        raw["card"] = {
                            "headline": headline,
                            "stat_value": raw.get("stat_value"),
                            "stat_label": raw.get("stat_label"),
                            "stat_note": raw.get("stat_note"),
                            "source_label": str(raw.get("on_screen_source") or ""),
                        }
        return raw

    @field_validator("beat_id", "narration", "on_screen_source")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))

    @model_validator(mode="after")
    def _validate_grounding_and_tts(self) -> ScriptBeat:
        """Backfill TTS/caption defaults and enforce visual/source contracts."""
        if self.tts_text is None or not self.tts_text.strip():
            self.tts_text = self.narration
        if self.caption_text is None or not self.caption_text.strip():
            self.caption_text = self.narration
        if (
            self.on_screen_headline is None or not self.on_screen_headline.strip()
        ) and self.card is not None:
            self.on_screen_headline = self.card.headline

        # Enforce mutual exclusivity between stock queries and card payloads so
        # downstream renderers never mix a stock image with card-only fields.
        if self.visual_type == "stock_photo":
            if self.card is not None:
                raise ValueError("stock_photo beat must not define card payload")
            _VISUAL_SPEC_ADAPTER.validate_python(
                {"visual_type": "stock_photo", "stock_query": self.stock_query}
            )
        else:
            if self.stock_query is not None and self.stock_query.strip():
                raise ValueError(f"{self.visual_type} beat must not define stock_query")
            self.stock_query = None
            _VISUAL_SPEC_ADAPTER.validate_python(
                {"visual_type": self.visual_type, "card": self.card}
            )
            assert self.card is not None
            # Keep top-level stat fields mirrored for legacy card/caption callers.
            if self.stat_value is None and self.card.stat_value is not None:
                self.stat_value = self.card.stat_value
            if self.stat_label is None and self.card.stat_label is not None:
                self.stat_label = self.card.stat_label
            if self.stat_note is None and self.card.stat_note is not None:
                self.stat_note = self.card.stat_note

        # News body beats must carry both story_id and source_url for grounding QA.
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

    @property
    def visual_query(self) -> str:
        """Legacy read accessor returning ``stock_query`` or ``card.headline``."""
        if self.visual_type == "stock_photo":
            return self.stock_query or ""
        return self.card.headline if self.card is not None else ""

    @property
    def on_screen_text(self) -> Optional[str]:
        """Legacy read accessor mapped to ``on_screen_headline``."""
        return self.on_screen_headline

    @on_screen_text.setter
    def on_screen_text(self, value: Optional[str]) -> None:
        self.on_screen_headline = value
        if value and self.card is not None:
            self.card.headline = value.strip()

    @property
    def visual_spec(self) -> BeatVisualSpec:
        """Return validated Pydantic discriminated union for this beat's visual."""
        if self.visual_type == "stock_photo":
            return StockPhotoVisual(
                visual_type="stock_photo",
                stock_query=self.stock_query or "",
            )
        assert self.card is not None
        return BrandedCardVisual(visual_type=self.visual_type, card=self.card)


class EpisodeScript(BaseModel):
    """Stage 2 output schema written to ``output/YYYY-MM-DD/script.json``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=2, ge=1)
    run_date: date
    approved: bool = False
    style_preset: StylePreset = "briefing_16x9"
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    voice: str = "Puck"
    voice_style_prompt: Optional[str] = None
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
        """Reject beats that cite a story_id absent from ``stories_used``."""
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
    catalog_asset_id: Optional[int] = Field(default=None, ge=1)
    story_source_url: Optional[HttpUrl] = None

    @field_validator("beat_id", "local_path", "license", "source_url")
    @classmethod
    def _non_blank(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        return _require_non_blank(value, str(field_name))


class VisualsManifest(BaseModel):
    """Stage 4 output schema written to ``output/YYYY-MM-DD/visuals/visuals.json``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=2, ge=1)
    run_date: date
    style_preset: StylePreset = "briefing_16x9"
    assets: list[VisualAsset] = Field(min_length=1)
    vision_qa_checked: Optional[int] = Field(default=None, ge=0)
    vision_qa_cache_hits: Optional[int] = Field(default=None, ge=0)
    vision_qa_unavailable_count: Optional[int] = Field(default=None, ge=0)


class BeatTiming(BaseModel):
    """Exact audio duration and paired visual asset for an assembled beat."""

    model_config = ConfigDict(extra="forbid")

    beat_id: str
    audio_path: str
    duration_sec: float = Field(gt=0.0)
    start_sec: Optional[float] = Field(default=None, ge=0.0)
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

    schema_version: int = Field(default=2, ge=1)
    run_date: date
    style_preset: StylePreset = "briefing_16x9"
    language_mode: NormalizedLanguageMode = "hinglish_audio_en_text"
    voice_id: str = "Puck"
    voice_style_prompt: Optional[str] = None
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
        """Guard against manifests shorter than the sum of beat audio clips."""
        sum_beats = sum(beat.duration_sec for beat in self.beats)
        # Allow 50 ms tolerance for floating-point rounding across WAV durations.
        if self.total_duration_sec + 0.05 < sum_beats:
            raise ValueError(
                f"total_duration_sec ({self.total_duration_sec:.2f}) cannot be "
                f"less than sum of beat durations ({sum_beats:.2f})"
            )
        return self
