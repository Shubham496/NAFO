"""Models, constants, timezone/redaction helpers, and env config loaders."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import re
from typing import Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import load_config

DEFAULT_QUEUE_KEY = "queues/social_queue.json"
DEFAULT_GRAPH_VERSION = "v22.0"
_GRAPH_HOST = "https://graph.facebook.com"
_VIDEO_POLL_INTERVAL_SEC = 5.0
# 36 * 5s = 3 minutes max wait for Meta server-side Reel/Carousel processing.
_VIDEO_POLL_MAX_ATTEMPTS = 36
DEFAULT_FAILED_MEDIA_RETENTION_DAYS = 7
DEFAULT_QUEUE_HISTORY_RETENTION_DAYS = 30
_MAX_ERROR_BODY_CHARS = 1000
_ACCESS_TOKEN_RE = re.compile(r"(access_token=)[^&\s'\"]+", re.IGNORECASE)


def _redact_secret(text: str, secret: str = "") -> str:
    """Redact Meta access tokens from exception strings before logging/persisting."""
    cleaned = _ACCESS_TOKEN_RE.sub(r"\1***", text)
    if secret:
        cleaned = cleaned.replace(secret, "***")
    return cleaned


def _format_error_detail(exc: Exception, secret: str = "") -> str:
    """Format a redacted exception message including any HTTP response body."""
    msg = _redact_secret(str(exc), secret)
    if isinstance(exc, httpx.HTTPStatusError) and " | response=" not in msg:
        try:
            body = " ".join(exc.response.text.split())
        except Exception:
            body = ""
        if body:
            if len(body) > _MAX_ERROR_BODY_CHARS:
                body = f"{body[:_MAX_ERROR_BODY_CHARS]}..."
            msg = f"{msg} | response={_redact_secret(body, secret)}"
    return msg


class SocialQueueItem(BaseModel):
    """Single scheduled social post entry (Reel or Carousel)."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    run_date: date
    story_id: str
    title: str
    media_type: Literal["reel", "carousel"]
    scheduled_at_utc: str
    scheduled_at_local: str
    caption: str
    local_paths: list[str] = Field(min_length=1)
    r2_keys: list[str] = Field(default_factory=list)
    public_urls: list[str] = Field(default_factory=list)
    fb_status: Literal["pending", "scheduled", "skipped", "failed"] = "pending"
    fb_post_id: Optional[str] = None
    fb_error: Optional[str] = None
    ig_status: Literal["pending", "queued", "published", "skipped", "failed"] = (
        "pending"
    )
    ig_creation_id: Optional[str] = None
    ig_media_id: Optional[str] = None
    ig_error: Optional[str] = None
    published_at_utc: Optional[str] = None
    failed_at_utc: Optional[str] = None


class SocialQueue(BaseModel):
    """Persisted queue document stored locally and on R2."""

    model_config = ConfigDict(extra="forbid")

    updated_at_utc: str
    timezone_name: str = "Asia/Kolkata"
    items: list[SocialQueueItem] = Field(default_factory=list)
    pruned_item_ids: list[str] = Field(default_factory=list)


class MetaConfig(BaseModel):
    """Validated runtime settings for Meta Graph API calls."""

    model_config = ConfigDict(extra="forbid")

    fb_page_id: Optional[str] = None
    ig_user_id: Optional[str] = None
    page_access_token: str
    graph_version: str = DEFAULT_GRAPH_VERSION

    @property
    def base_url(self) -> str:
        return f"{_GRAPH_HOST}/{self.graph_version}"


class R2Config(BaseModel):
    """Validated runtime settings for Cloudflare R2 (S3-compatible API)."""

    model_config = ConfigDict(extra="forbid")

    endpoint_url: str
    access_key_id: str
    secret_access_key: str
    bucket_name: str
    public_base_url: str
    region: str = "auto"

    def object_url(self, key: str) -> str:
        clean_key = key.lstrip("/")
        return f"{self.endpoint_url.rstrip('/')}/{self.bucket_name}/{clean_key}"

    def public_url(self, key: str) -> str:
        clean_key = key.lstrip("/")
        return f"{self.public_base_url.rstrip('/')}/{clean_key}"


def _read_caption(path_str: str) -> str:
    return Path(path_str).read_text(encoding="utf-8").strip()


def _resolve_tz(tz_name: str) -> timezone | ZoneInfo:
    """Resolve IANA timezone, falling back to fixed IST/UTC on minimal Windows."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        # Windows/CI runners sometimes lack the tzdata package for Asia/Kolkata.
        if tz_name == "Asia/Kolkata":
            return timezone(timedelta(hours=5, minutes=30), name="IST")
        if tz_name in ("UTC", "Etc/UTC"):
            return timezone.utc
        raise


def _parse_local_start(start_str: str, tz_name: str) -> datetime:
    """Parse local schedule start timestamp and attach the target timezone."""
    tz = _resolve_tz(tz_name)
    cleaned = start_str.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def _unix_ts(iso_utc: str) -> int:
    return int(datetime.fromisoformat(iso_utc).astimezone(timezone.utc).timestamp())


def _item_identity(item: SocialQueueItem) -> tuple[date, str, str]:
    """Stable logical key independent of list position or legacy ``seq_num``."""
    return (item.run_date, item.media_type, item.story_id)


def _canonical_item_id(item: SocialQueueItem) -> str:
    """Stable string ID used for queue entries and pruning tombstones."""
    return f"{item.run_date.isoformat()}-{item.media_type}-{item.story_id}"


def _load_meta_config_from_env() -> MetaConfig:
    """Load Meta credentials from process env (CI) with ``.env`` config fallback."""
    token = os.getenv("META_PAGE_ACCESS_TOKEN", "").strip()
    if not token:
        cfg = load_config()
        token = cfg.env.get_secret("META_PAGE_ACCESS_TOKEN") or ""
        fb_page_id = cfg.env.get_secret("META_FB_PAGE_ID")
        ig_user_id = cfg.env.get_secret("META_IG_USER_ID")
        graph_version = cfg.env.META_GRAPH_API_VERSION
    else:
        fb_page_id = os.getenv("META_FB_PAGE_ID", "").strip() or None
        ig_user_id = os.getenv("META_IG_USER_ID", "").strip() or None
        graph_version = (
            os.getenv("META_GRAPH_API_VERSION", DEFAULT_GRAPH_VERSION).strip()
            or DEFAULT_GRAPH_VERSION
        )
    if not token:
        raise ValueError("META_PAGE_ACCESS_TOKEN is not configured.")
    return MetaConfig(
        fb_page_id=fb_page_id,
        ig_user_id=ig_user_id,
        page_access_token=token,
        graph_version=graph_version,
    )


def _load_r2_config_from_env() -> R2Config:
    """Load Cloudflare R2 settings from process env (CI) with ``.env`` fallback."""

    def _env_or_cfg(name: str) -> str:
        val = os.getenv(name, "").strip()
        if val:
            return val
        cfg = load_config()
        return cfg.env.get_secret(name) or ""

    endpoint = _env_or_cfg("R2_ENDPOINT_URL")
    key_id = _env_or_cfg("R2_ACCESS_KEY_ID")
    secret = _env_or_cfg("R2_SECRET_ACCESS_KEY")
    bucket = _env_or_cfg("R2_BUCKET_NAME")
    public_base = _env_or_cfg("R2_PUBLIC_BASE_URL")
    missing = [
        name
        for name, val in [
            ("R2_ENDPOINT_URL", endpoint),
            ("R2_ACCESS_KEY_ID", key_id),
            ("R2_SECRET_ACCESS_KEY", secret),
            ("R2_BUCKET_NAME", bucket),
            ("R2_PUBLIC_BASE_URL", public_base),
        ]
        if not val
    ]
    if missing:
        raise ValueError(f"Missing R2 config values: {', '.join(missing)}")
    return R2Config(
        endpoint_url=endpoint,
        access_key_id=key_id,
        secret_access_key=secret,
        bucket_name=bucket,
        public_base_url=public_base,
    )
