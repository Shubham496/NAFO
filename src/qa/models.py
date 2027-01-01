"""Pydantic schemas and callback aliases for Stage 6 pre-publish QA."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable, Optional

from pydantic import BaseModel, ConfigDict, Field


class StreamProbeInfo(BaseModel):
    """Parsed stream and decode summary for a rendered MP4."""

    model_config = ConfigDict(extra="forbid")

    video_codec: Optional[str] = None
    width: int = 0
    height: int = 0
    fps: float = 0.0
    audio_codec: Optional[str] = None
    sample_rate: int = 0
    channel_layout: Optional[str] = None
    duration_sec: float = 0.0
    decode_errors: list[str] = Field(default_factory=list)


class LoudnessMetrics(BaseModel):
    """EBU R128 loudness measurements for a rendered MP4."""

    model_config = ConfigDict(extra="forbid")

    integrated_lufs: float
    lra_lu: float
    true_peak_dbfs: float


class QaCheckResult(BaseModel):
    """Outcome of a single pre-publish QA check group."""

    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    details: dict[str, object] = Field(default_factory=dict)


class PrePublishQaReport(BaseModel):
    """Complete pre-publish QA report written to ``qa_report.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: Optional[date] = None
    episode_dir: str
    passed: bool
    strict_approved: bool = True
    checks: list[QaCheckResult] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stream_info: Optional[StreamProbeInfo] = None
    loudness: Optional[LoudnessMetrics] = None


StreamProbeFn = Callable[[Path, bool], StreamProbeInfo]
LoudnessFn = Callable[[Path], LoudnessMetrics]
