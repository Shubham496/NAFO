"""Meta Graph API scheduler & Instagram queue worker (Facebook + Instagram).

Automates scheduling from ``output/YYYY-MM-DD/social/social_export.json``:
- **Facebook Page**: Native server-side scheduling via ``published=false`` and
  ``scheduled_publish_time`` (direct binary upload; no external storage needed).
- **Instagram Business**: Uploads media to Cloudflare R2 (S3-compatible public
  HTTPS URLs) and persists a JSON queue at ``queues/social_queue.json`` in R2.
  A scheduled GitHub Actions workflow runs ``publish-due`` to execute the
  official 3-step container flow (``media`` -> poll ``FINISHED`` ->
  ``media_publish``) when each slot is due, then optionally cleans up R2 files.
"""

from __future__ import annotations

from .cli import _build_parser, main
from .graph import (
    _wait_for_ig_container,
    publish_instagram_item,
    schedule_facebook_carousel,
    schedule_facebook_reel,
)
from .models import (
    DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
    DEFAULT_GRAPH_VERSION,
    DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
    DEFAULT_QUEUE_KEY,
    MetaConfig,
    R2Config,
    SocialQueue,
    SocialQueueItem,
    _GRAPH_HOST,
    _VIDEO_POLL_INTERVAL_SEC,
    _VIDEO_POLL_MAX_ATTEMPTS,
    _canonical_item_id,
    _item_identity,
    _load_meta_config_from_env,
    _load_r2_config_from_env,
    _parse_local_start,
    _read_caption,
    _redact_secret,
    _resolve_tz,
    _unix_ts,
)
from .queue import (
    _load_local_queue,
    build_social_queue,
    prune_queue_and_r2,
    publish_due_items,
    schedule_social_items,
)
from .r2 import (
    QueueConflictError,
    R2Client,
    _hmac_sha256,
    sign_s3_request,
    stage_ig_media_to_r2,
)

__all__ = [
    "DEFAULT_FAILED_MEDIA_RETENTION_DAYS",
    "DEFAULT_GRAPH_VERSION",
    "DEFAULT_QUEUE_HISTORY_RETENTION_DAYS",
    "DEFAULT_QUEUE_KEY",
    "MetaConfig",
    "QueueConflictError",
    "R2Client",
    "R2Config",
    "SocialQueue",
    "SocialQueueItem",
    "_GRAPH_HOST",
    "_VIDEO_POLL_INTERVAL_SEC",
    "_VIDEO_POLL_MAX_ATTEMPTS",
    "_build_parser",
    "_canonical_item_id",
    "_hmac_sha256",
    "_item_identity",
    "_load_local_queue",
    "_load_meta_config_from_env",
    "_load_r2_config_from_env",
    "_parse_local_start",
    "_read_caption",
    "_redact_secret",
    "_resolve_tz",
    "_unix_ts",
    "_wait_for_ig_container",
    "build_social_queue",
    "main",
    "prune_queue_and_r2",
    "publish_due_items",
    "publish_instagram_item",
    "schedule_facebook_carousel",
    "schedule_facebook_reel",
    "schedule_social_items",
    "sign_s3_request",
    "stage_ig_media_to_r2",
]
