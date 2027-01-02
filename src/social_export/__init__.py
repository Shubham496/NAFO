"""Per-story social media exporters: Instagram Reels / YouTube Shorts & IG Carousels.

Reuses already-synthesized ``audio/beat_*.wav`` (zero extra Gemini TTS calls)
and resolved stock visuals from ``output/YYYY-MM-DD/manifest.json`` to emit:
  - ``social/shorts/<idx>_<story_id>/final.mp4`` (``1080x1920`` ``mews_9x16``, <= 60s)
  - ``social/posts/<idx>_<story_id>/slide_*.png`` (``1080x1350`` 4:5 carousel PNGs)
  - ``social/social_export.json`` summary manifest
"""

from __future__ import annotations

from .carousel import (
    _draw_slide_footer,
    _render_photo_carousel_slide,
    _render_sources_carousel_slide,
    _render_stat_carousel_slide,
    export_story_carousel,
)
from .cli import export_episode_social, main
from .models import (
    DEFAULT_SOCIAL_EXPORT_WORKERS,
    SocialExportReport,
    StoryPostExport,
    StoryShortExport,
    _POST_H,
    _POST_W,
    _SHORTS_LEAD_DELAY_SEC,
    _SHORTS_MAX_SEC,
    _SHORTS_OUTRO_SEC,
    _cover_photo_key,
    _merge_social_report,
    _parse_story_ids,
    _select_reel_cover_beat,
    _write_story_caption,
    extract_story_groups,
)
from .shorts import (
    _build_shorts_outro_beat,
    _prepend_silence_to_wav,
    _select_beats_for_shorts_cap,
    _write_silence_wav,
    export_story_short,
)

__all__ = [
    "DEFAULT_SOCIAL_EXPORT_WORKERS",
    "SocialExportReport",
    "StoryPostExport",
    "StoryShortExport",
    "_POST_H",
    "_POST_W",
    "_SHORTS_LEAD_DELAY_SEC",
    "_SHORTS_MAX_SEC",
    "_SHORTS_OUTRO_SEC",
    "_build_shorts_outro_beat",
    "_cover_photo_key",
    "_draw_slide_footer",
    "_merge_social_report",
    "_parse_story_ids",
    "_prepend_silence_to_wav",
    "_render_photo_carousel_slide",
    "_render_sources_carousel_slide",
    "_render_stat_carousel_slide",
    "_select_beats_for_shorts_cap",
    "_select_reel_cover_beat",
    "_write_silence_wav",
    "_write_story_caption",
    "export_episode_social",
    "export_story_carousel",
    "export_story_short",
    "extract_story_groups",
    "main",
]
