"""Stage 6 (Task 6.2): Automated pre-publish QA checks for rendered episodes.

Validates final deliverables under ``output/YYYY-MM-DD/`` before scheduled
YouTube upload:
  1. Stream & artifact integrity (``final.mp4`` video/audio codecs, resolution,
     decode check, ``thumbnail.png``, ``captions.srt``, ``metadata.json``)
  2. Loudness range & true peak via ``ffmpeg`` ``ebur128`` filter
  3. Duration sanity (manifest vs probed stream, beat bounds, Hindi audio)
  4. Fact-grounding & source citations (approved script, per-beat source URLs,
     visual asset licenses/paths, and YouTube description source credits)
"""

from __future__ import annotations

from src.qa.cli import build_arg_parser, format_qa_report, main, run_prepublish_qa
from src.qa.content import (
    _NUMBER_RE,
    _PLACEHOLDER_SOURCES,
    _WORD_NUM_TOKEN_RE,
    _WORD_TENS,
    _WORD_UNITS,
    _check_stat_card_numbers,
    _extract_normalized_numbers,
    _extract_word_numbers,
    check_duration_sanity,
    check_source_citations,
)
from src.qa.image_gaps import (
    check_image_gaps,
    estimate_beat_durations,
    evaluate_image_gaps,
)
from src.qa.media import (
    _AUDIO_RE,
    _DURATION_RE,
    _EBUR_I_RE,
    _EBUR_LRA_RE,
    _EBUR_PEAK_RE,
    _FPS_RE,
    _SRT_ARROW_RE,
    _VIDEO_RE,
    _check_companion_artifacts,
    _expected_dimensions,
    _parse_duration_sec,
    check_loudness_range,
    check_stream_integrity,
    measure_audio_loudness,
    probe_video_streams,
)
from src.qa.models import (
    LoudnessFn,
    LoudnessMetrics,
    PrePublishQaReport,
    QaCheckResult,
    StreamProbeFn,
    StreamProbeInfo,
)

__all__ = [
    "LoudnessFn",
    "LoudnessMetrics",
    "PrePublishQaReport",
    "QaCheckResult",
    "StreamProbeFn",
    "StreamProbeInfo",
    "_AUDIO_RE",
    "_DURATION_RE",
    "_EBUR_I_RE",
    "_EBUR_LRA_RE",
    "_EBUR_PEAK_RE",
    "_FPS_RE",
    "_NUMBER_RE",
    "_PLACEHOLDER_SOURCES",
    "_SRT_ARROW_RE",
    "_VIDEO_RE",
    "_WORD_NUM_TOKEN_RE",
    "_WORD_TENS",
    "_WORD_UNITS",
    "_check_companion_artifacts",
    "_check_stat_card_numbers",
    "_expected_dimensions",
    "_extract_normalized_numbers",
    "_extract_word_numbers",
    "_parse_duration_sec",
    "build_arg_parser",
    "check_duration_sanity",
    "check_image_gaps",
    "check_loudness_range",
    "check_source_citations",
    "check_stream_integrity",
    "estimate_beat_durations",
    "evaluate_image_gaps",
    "format_qa_report",
    "main",
    "measure_audio_loudness",
    "probe_video_streams",
    "run_prepublish_qa",
]
