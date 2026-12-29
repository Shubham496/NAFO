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

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import json
import mimetypes
import os
from pathlib import Path
import re
import time
from typing import Any, Literal, Optional, TYPE_CHECKING
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import load_config

if TYPE_CHECKING:
    from src.social_export import SocialExportReport

DEFAULT_QUEUE_KEY = "queues/social_queue.json"
DEFAULT_GRAPH_VERSION = "v22.0"
_GRAPH_HOST = "https://graph.facebook.com"
_VIDEO_POLL_INTERVAL_SEC = 5.0
# 36 * 5s = 3 minutes max wait for Meta server-side Reel/Carousel processing.
_VIDEO_POLL_MAX_ATTEMPTS = 36
DEFAULT_FAILED_MEDIA_RETENTION_DAYS = 7
DEFAULT_QUEUE_HISTORY_RETENTION_DAYS = 30
_ACCESS_TOKEN_RE = re.compile(r"(access_token=)[^&\s'\"]+", re.IGNORECASE)


def _redact_secret(text: str, secret: str = "") -> str:
    """Redact Meta access tokens from exception strings before logging/persisting."""
    cleaned = _ACCESS_TOKEN_RE.sub(r"\1***", text)
    if secret:
        cleaned = cleaned.replace(secret, "***")
    return cleaned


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


def build_social_queue(
    export: SocialExportReport,
    *,
    start_local: datetime,
    step_minutes: int = 60,
    start_index: int = 1,
    end_index: Optional[int] = None,
    timezone_name: str = "Asia/Kolkata",
) -> SocialQueue:
    """Build alternating Reel/Carousel schedule entries from ``SocialExportReport``.

    ``start_index`` and ``end_index`` are 1-based positions matching
    ``UPLOAD_SCHEDULE.md`` (e.g. ``start_index=8`` starts at Carousel #4).
    """
    tz = _resolve_tz(timezone_name)
    entries: list[tuple[Literal["reel", "carousel"], str, str, str, list[str]]] = []
    max_stories = max(len(export.shorts), len(export.posts))
    # Interleave Reel and Carousel per story so consecutive feed slots alternate format.
    for i in range(max_stories):
        if i < len(export.shorts):
            short = export.shorts[i]
            entries.append(
                (
                    "reel",
                    short.story_id,
                    short.title,
                    short.caption_text_path,
                    [short.video_path],
                )
            )
        if i < len(export.posts):
            post = export.posts[i]
            entries.append(
                (
                    "carousel",
                    post.story_id,
                    post.title,
                    post.caption_text_path,
                    list(post.slide_paths),
                )
            )

    if start_index < 1:
        raise ValueError(f"start_index must be >= 1, got {start_index}")
    # 1-based slice matches UPLOAD_SCHEDULE.md numbering for partial re-schedules.
    selected = entries[start_index - 1 : end_index]

    items: list[SocialQueueItem] = []
    for offset, (media_type, story_id, title, caption_path, paths) in enumerate(
        selected
    ):
        slot_local = (
            start_local + timedelta(minutes=step_minutes * offset)
        ).astimezone(tz)
        slot_utc = slot_local.astimezone(timezone.utc)
        # Key by date/type/story so reordering stories never creates duplicate IDs.
        item_id = f"{export.run_date.isoformat()}-{media_type}-{story_id}"
        items.append(
            SocialQueueItem(
                item_id=item_id,
                run_date=export.run_date,
                story_id=story_id,
                title=title,
                media_type=media_type,
                scheduled_at_utc=slot_utc.isoformat(),
                scheduled_at_local=slot_local.isoformat(),
                caption=_read_caption(caption_path),
                local_paths=paths,
            )
        )

    return SocialQueue(
        updated_at_utc=datetime.now(timezone.utc).isoformat(),
        timezone_name=timezone_name,
        items=items,
    )


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def sign_s3_request(
    *,
    method: str,
    url: str,
    access_key_id: str,
    secret_access_key: str,
    region: str = "auto",
    service: str = "s3",
    payload: bytes = b"",
    content_type: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> dict[str, str]:
    """Compute AWS SigV4 authorization headers for Cloudflare R2 / S3."""
    ts = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = ts.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    parts = urlsplit(url)
    host = parts.netloc
    canonical_uri = quote(parts.path or "/", safe="/-_.~")
    canonical_querystring = parts.query

    # Lowercased header names in sorted order are required by AWS SigV4.
    headers_to_sign: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers_to_sign["content-type"] = content_type

    sorted_keys = sorted(headers_to_sign)
    canonical_headers = "".join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_querystring,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    # Derive the date/region/service-scoped signing key per AWS SigV4 spec.
    k_date = _hmac_sha256(f"AWS4{secret_access_key}".encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(
        k_signing, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    out = {
        "Authorization": auth_header,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        out["Content-Type"] = content_type
    return out


class R2Client:
    """Minimal S3-compatible client for Cloudflare R2 using pure stdlib + httpx."""

    def __init__(self, config: R2Config, client: Optional[httpx.Client] = None) -> None:
        self.config = config
        self._client = client or httpx.Client(timeout=120.0)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="PUT",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
            payload=data,
            content_type=content_type,
        )
        resp = self._client.put(url, content=data, headers=headers)
        resp.raise_for_status()
        return self.config.public_url(key)

    def put_file(self, key: str, path: Path) -> str:
        guessed, _ = mimetypes.guess_type(str(path))
        content_type = guessed or "application/octet-stream"
        return self.put_bytes(key, path.read_bytes(), content_type)

    def get_bytes(self, key: str) -> Optional[bytes]:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="GET",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
        )
        resp = self._client.get(url, headers=headers)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def delete_object(self, key: str) -> None:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="DELETE",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
        )
        resp = self._client.delete(url, headers=headers)
        # Treat 404 as success so queue cleanup stays idempotent across retries.
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()

    def load_queue(self, key: str = DEFAULT_QUEUE_KEY) -> SocialQueue:
        raw = self.get_bytes(key)
        if raw is None:
            return SocialQueue(updated_at_utc=datetime.now(timezone.utc).isoformat())
        return SocialQueue.model_validate_json(raw.decode("utf-8"))

    def save_queue(self, queue: SocialQueue, key: str = DEFAULT_QUEUE_KEY) -> str:
        queue.updated_at_utc = datetime.now(timezone.utc).isoformat()
        payload = queue.model_dump_json(indent=2).encode("utf-8")
        return self.put_bytes(key, payload, "application/json")


def _unix_ts(iso_utc: str) -> int:
    return int(datetime.fromisoformat(iso_utc).astimezone(timezone.utc).timestamp())


def schedule_facebook_carousel(
    meta: MetaConfig,
    item: SocialQueueItem,
    client: Optional[httpx.Client] = None,
) -> str:
    """Schedule a multi-photo Facebook Page post natively via Graph API."""
    if not meta.fb_page_id:
        raise ValueError("META_FB_PAGE_ID is required for Facebook scheduling.")
    http = client or httpx.Client(timeout=120.0)
    media_ids: list[dict[str, str]] = []
    # Upload slides unpublished first, then attach their fbids to one scheduled post.
    for path_str in item.local_paths:
        path = Path(path_str)
        with path.open("rb") as fh:
            resp = http.post(
                f"{meta.base_url}/{meta.fb_page_id}/photos",
                data={
                    "published": "false",
                    "access_token": meta.page_access_token,
                },
                files={"source": (path.name, fh, "image/png")},
            )
        resp.raise_for_status()
        media_ids.append({"media_fbid": resp.json()["id"]})

    feed_payload: dict[str, Any] = {
        "message": item.caption,
        "published": "false",
        "scheduled_publish_time": str(_unix_ts(item.scheduled_at_utc)),
        "access_token": meta.page_access_token,
    }
    for idx, entry in enumerate(media_ids):
        feed_payload[f"attached_media[{idx}]"] = json.dumps(entry)

    resp = http.post(
        f"{meta.base_url}/{meta.fb_page_id}/feed",
        data=feed_payload,
    )
    resp.raise_for_status()
    return str(resp.json()["id"])


def schedule_facebook_reel(
    meta: MetaConfig,
    item: SocialQueueItem,
    client: Optional[httpx.Client] = None,
) -> str:
    """Schedule a Facebook Page Reel natively via the 3-step Reels upload API."""
    if not meta.fb_page_id:
        raise ValueError("META_FB_PAGE_ID is required for Facebook scheduling.")
    http = client or httpx.Client(timeout=180.0)
    video_path = Path(item.local_paths[0])
    video_bytes = video_path.read_bytes()

    # Graph Reels API requires 3 phases: start session -> binary upload -> finish.
    start_resp = http.post(
        f"{meta.base_url}/{meta.fb_page_id}/video_reels",
        data={
            "upload_phase": "start",
            "access_token": meta.page_access_token,
        },
    )
    start_resp.raise_for_status()
    start_data = start_resp.json()
    video_id = str(start_data["video_id"])
    upload_url = str(start_data["upload_url"])

    upload_resp = http.post(
        upload_url,
        content=video_bytes,
        headers={
            "Authorization": f"OAuth {meta.page_access_token}",
            "offset": "0",
            "file_size": str(len(video_bytes)),
            "Content-Type": "application/octet-stream",
        },
    )
    upload_resp.raise_for_status()

    finish_resp = http.post(
        f"{meta.base_url}/{meta.fb_page_id}/video_reels",
        data={
            "video_id": video_id,
            "upload_phase": "finish",
            "video_state": "SCHEDULED",
            "scheduled_publish_time": str(_unix_ts(item.scheduled_at_utc)),
            "description": item.caption,
            "access_token": meta.page_access_token,
        },
    )
    finish_resp.raise_for_status()
    return video_id


def _wait_for_ig_container(
    meta: MetaConfig,
    creation_id: str,
    http: httpx.Client,
    *,
    poll_interval_sec: float = _VIDEO_POLL_INTERVAL_SEC,
    max_attempts: int = _VIDEO_POLL_MAX_ATTEMPTS,
) -> None:
    """Poll Instagram media container until Meta finishes transcoding it."""
    for _ in range(max_attempts):
        resp = http.get(
            f"{meta.base_url}/{creation_id}",
            params={
                "fields": "status_code,status",
                "access_token": meta.page_access_token,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        code = str(data.get("status_code", "")).upper()
        if code in ("FINISHED", "PUBLISHED"):
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"IG container {creation_id} failed: {data}")
        if poll_interval_sec > 0:
            time.sleep(poll_interval_sec)
    raise TimeoutError(f"IG container {creation_id} did not finish in time.")


def publish_instagram_item(
    meta: MetaConfig,
    item: SocialQueueItem,
    client: Optional[httpx.Client] = None,
    *,
    poll_interval_sec: float = _VIDEO_POLL_INTERVAL_SEC,
) -> tuple[str, str]:
    """Publish a queued Instagram Reel or Carousel using public R2 URLs.

    Returns ``(creation_id, media_id)``.
    """
    if not meta.ig_user_id:
        raise ValueError("META_IG_USER_ID is required for Instagram publishing.")
    if not item.public_urls:
        raise ValueError(f"Queue item {item.item_id} has no public_urls for IG.")

    http = client or httpx.Client(timeout=120.0)
    if item.media_type == "reel":
        create_resp = http.post(
            f"{meta.base_url}/{meta.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": item.public_urls[0],
                "caption": item.caption,
                "share_to_feed": "true",
                "access_token": meta.page_access_token,
            },
        )
        create_resp.raise_for_status()
        creation_id = str(create_resp.json()["id"])
        _wait_for_ig_container(
            meta, creation_id, http, poll_interval_sec=poll_interval_sec
        )
    else:
        # Children must be created before the parent CAROUSEL container references them.
        child_ids: list[str] = []
        for img_url in item.public_urls:
            child_resp = http.post(
                f"{meta.base_url}/{meta.ig_user_id}/media",
                data={
                    "image_url": img_url,
                    "is_carousel_item": "true",
                    "access_token": meta.page_access_token,
                },
            )
            child_resp.raise_for_status()
            child_ids.append(str(child_resp.json()["id"]))

        parent_resp = http.post(
            f"{meta.base_url}/{meta.ig_user_id}/media",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "caption": item.caption,
                "access_token": meta.page_access_token,
            },
        )
        parent_resp.raise_for_status()
        creation_id = str(parent_resp.json()["id"])
        _wait_for_ig_container(
            meta, creation_id, http, poll_interval_sec=poll_interval_sec
        )

    pub_resp = http.post(
        f"{meta.base_url}/{meta.ig_user_id}/media_publish",
        data={
            "creation_id": creation_id,
            "access_token": meta.page_access_token,
        },
    )
    pub_resp.raise_for_status()
    return creation_id, str(pub_resp.json()["id"])


def stage_ig_media_to_r2(r2: R2Client, item: SocialQueueItem) -> SocialQueueItem:
    """Upload all local media files for ``item`` to R2 and attach URLs/keys."""
    r2_keys: list[str] = []
    public_urls: list[str] = []
    for path_str in item.local_paths:
        path = Path(path_str)
        key = f"social/{item.run_date.isoformat()}/{item.item_id}/{path.name}"
        public_urls.append(r2.put_file(key, path))
        r2_keys.append(key)
    item.r2_keys = r2_keys
    item.public_urls = public_urls
    item.ig_status = "queued"
    return item


def prune_queue_and_r2(
    queue: SocialQueue,
    r2: R2Client,
    *,
    now_utc: datetime,
    failed_retention_days: int = DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
    history_retention_days: int = DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
) -> tuple[int, int]:
    """Delete stale failed media and trim old terminal queue history.

    Never touches ``pending`` or ``queued`` items. Returns
    ``(deleted_r2_objects, pruned_queue_items)``; callers save the queue only
    when either count is non-zero.
    """
    current = now_utc.astimezone(timezone.utc)
    failed_cutoff = current - timedelta(days=failed_retention_days)
    history_cutoff = current - timedelta(days=history_retention_days)
    kept_items: list[SocialQueueItem] = []
    deleted_objects = 0
    pruned_items = 0

    for item in queue.items:
        if item.ig_status not in ("published", "skipped", "failed"):
            kept_items.append(item)
            continue

        if item.ig_status == "failed":
            # Age failed items from failure time, not scheduled slot (legacy fallback).
            ref_iso = item.failed_at_utc or item.scheduled_at_utc
        else:
            ref_iso = item.published_at_utc or item.scheduled_at_utc
        ref_dt = datetime.fromisoformat(ref_iso).astimezone(timezone.utc)

        if history_retention_days >= 0 and ref_dt <= history_cutoff:
            for key in item.r2_keys:
                r2.delete_object(key)
                deleted_objects += 1
            pruned_items += 1
            continue

        if (
            item.ig_status == "failed"
            and item.r2_keys
            and failed_retention_days >= 0
            and ref_dt <= failed_cutoff
        ):
            for key in item.r2_keys:
                r2.delete_object(key)
                deleted_objects += 1
            print(
                f"[CLEANUP] Deleted {len(item.r2_keys)} stale R2 object(s) "
                f"for failed IG {item.item_id}",
                flush=True,
            )
            item.r2_keys = []
            item.public_urls = []

        kept_items.append(item)

    if pruned_items:
        queue.items = kept_items
    return deleted_objects, pruned_items


def publish_due_items(
    meta: MetaConfig,
    r2: R2Client,
    *,
    queue_key: str = DEFAULT_QUEUE_KEY,
    now_utc: Optional[datetime] = None,
    cleanup_r2: bool = True,
    dry_run: bool = False,
    max_per_run: Optional[int] = None,
    failed_retention_days: int = DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
    history_retention_days: int = DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
    http_client: Optional[httpx.Client] = None,
    poll_interval_sec: float = _VIDEO_POLL_INTERVAL_SEC,
) -> tuple[SocialQueue, int, int]:
    """Publish every queued Instagram item whose ``scheduled_at_utc <= now_utc``.

    Saves the queue to R2 immediately after each item finishes so a timeout or
    crash mid-batch never causes an already-published post to be re-published.
    Returns ``(updated_queue, published_count, failed_count)``.
    """
    current = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    queue = r2.load_queue(queue_key)
    published_count = 0
    failed_count = 0
    processed_count = 0

    for item in queue.items:
        if max_per_run is not None and processed_count >= max_per_run:
            break
        if item.ig_status != "queued":
            continue
        due_at = datetime.fromisoformat(item.scheduled_at_utc).astimezone(timezone.utc)
        if due_at > current:
            continue
        if dry_run:
            print(f"[DRY-RUN] Would publish IG {item.item_id} ({item.title})")
            processed_count += 1
            continue
        try:
            creation_id, media_id = publish_instagram_item(
                meta,
                item,
                client=http_client,
                poll_interval_sec=poll_interval_sec,
            )
        except Exception as exc:  # pragma: no cover - surfaced in queue JSON
            err_text = _redact_secret(str(exc), meta.page_access_token)
            item.ig_status = "failed"
            item.ig_error = err_text
            item.failed_at_utc = current.isoformat()
            print(
                f"[ERROR] Failed to publish IG {item.item_id} ({item.title}): "
                f"{err_text}",
                flush=True,
            )
            failed_count += 1
            r2.save_queue(queue, queue_key)
        else:
            item.ig_creation_id = creation_id
            item.ig_media_id = media_id
            item.ig_status = "published"
            item.ig_error = None
            item.published_at_utc = current.isoformat()
            item.failed_at_utc = None
            published_count += 1
            # Keep post-publish persistence/cleanup isolated so a storage error
            # never flips an already-published post back to failed.
            try:
                r2.save_queue(queue, queue_key)
            except Exception as exc:
                err_text = _redact_secret(str(exc), meta.page_access_token)
                print(
                    f"[WARN] Published IG {item.item_id} ({item.title}) but failed "
                    f"to save queue state: {err_text}",
                    flush=True,
                )
            if cleanup_r2:
                # Delete staged media once IG ingests it to stay within R2 free tier.
                for key in item.r2_keys:
                    try:
                        r2.delete_object(key)
                    except Exception as exc:
                        err_text = _redact_secret(str(exc), meta.page_access_token)
                        print(
                            f"[WARN] Published IG {item.item_id} ({item.title}) but "
                            f"failed to delete R2 object {key}: {err_text}",
                            flush=True,
                        )
        processed_count += 1

    if cleanup_r2 and not dry_run:
        deleted_objs, pruned_items = prune_queue_and_r2(
            queue,
            r2,
            now_utc=current,
            failed_retention_days=failed_retention_days,
            history_retention_days=history_retention_days,
        )
        if deleted_objs or pruned_items:
            r2.save_queue(queue, queue_key)
            print(
                f"[CLEANUP] R2 deleted={deleted_objs}, " f"queue_pruned={pruned_items}",
                flush=True,
            )

    return queue, published_count, failed_count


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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Meta Graph API scheduler (Facebook native + Instagram R2 queue)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sched = sub.add_parser(
        "schedule",
        help="Schedule FB natively and queue IG posts on Cloudflare R2.",
    )
    sched.add_argument("--date", required=True, help="Episode run date (YYYY-MM-DD).")
    sched.add_argument(
        "--start",
        required=True,
        help="First post local timestamp, e.g. '2026-12-24 03:00'.",
    )
    sched.add_argument(
        "--step-minutes",
        type=int,
        default=60,
        help="Gap between scheduled posts in minutes (default: 60).",
    )
    sched.add_argument("--start-index", type=int, default=1)
    sched.add_argument("--end-index", type=int, default=None)
    sched.add_argument("--timezone", default="Asia/Kolkata")
    sched.add_argument("--fb-only", action="store_true")
    sched.add_argument("--ig-only", action="store_true")
    sched.add_argument("--dry-run", action="store_true")

    pub = sub.add_parser(
        "publish-due",
        help="Publish queued Instagram items whose scheduled time has arrived.",
    )
    pub.add_argument("--queue-key", default=DEFAULT_QUEUE_KEY)
    pub.add_argument(
        "--max-per-run",
        type=int,
        default=None,
        help="Optional cap on due items processed per run (e.g. 1).",
    )
    pub.add_argument("--no-cleanup", action="store_true")
    pub.add_argument(
        "--failed-retention-days",
        type=int,
        default=DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
        help="Days to retain failed IG media on R2 before cleanup (default: 7).",
    )
    pub.add_argument(
        "--history-retention-days",
        type=int,
        default=DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
        help="Days to keep terminal IG entries in queue JSON (default: 30).",
    )
    pub.add_argument("--dry-run", action="store_true")
    return parser


def _item_identity(item: SocialQueueItem) -> tuple[date, str, str]:
    """Stable logical key independent of list position or legacy ``seq_num``."""
    return (item.run_date, item.media_type, item.story_id)


def _load_local_queue(path: Path) -> Optional[SocialQueue]:
    """Load an existing local ``social_queue.json`` if present and valid."""
    if not path.is_file():
        return None
    try:
        return SocialQueue.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def schedule_social_items(
    queue: SocialQueue,
    *,
    meta: MetaConfig,
    r2: Optional[R2Client] = None,
    queue_key: str = DEFAULT_QUEUE_KEY,
    local_queue_path: Optional[Path] = None,
    do_fb: bool = True,
    do_ig: bool = True,
    http_client: Optional[httpx.Client] = None,
) -> SocialQueue:
    """Schedule FB posts and stage/update IG queue items idempotently.

    Skips Facebook scheduling for items that already have a persisted
    ``fb_post_id`` (from local ``social_queue.json`` or R2), and updates
    still-``queued`` Instagram entries on reschedule without re-uploading media.
    """
    prev_local = _load_local_queue(local_queue_path) if local_queue_path else None
    existing = r2.load_queue(queue_key) if (do_ig and r2 is not None) else None

    existing_by_key: dict[tuple[date, str, str], SocialQueueItem] = {}
    if existing is not None:
        for it in existing.items:
            existing_by_key[_item_identity(it)] = it

    fb_post_ids_by_key: dict[tuple[date, str, str], str] = {}
    for source_q in (prev_local, existing):
        if source_q is None:
            continue
        for it in source_q.items:
            if it.fb_post_id:
                fb_post_ids_by_key[_item_identity(it)] = it.fb_post_id

    dirty = False
    for item in queue.items:
        key = _item_identity(item)
        existing_item = existing_by_key.get(key)

        if do_fb:
            prior_fb_id = fb_post_ids_by_key.get(key)
            if prior_fb_id:
                item.fb_post_id = prior_fb_id
                item.fb_status = "scheduled"
                item.fb_error = None
                print(
                    f"[SKIP] FB already scheduled for {item.item_id} "
                    f"(fb_post_id={prior_fb_id})",
                    flush=True,
                )
            else:
                try:
                    if item.media_type == "reel":
                        item.fb_post_id = schedule_facebook_reel(
                            meta, item, client=http_client
                        )
                    else:
                        item.fb_post_id = schedule_facebook_carousel(
                            meta, item, client=http_client
                        )
                    item.fb_status = "scheduled"
                    fb_post_ids_by_key[key] = item.fb_post_id
                    if existing_item is not None and not existing_item.fb_post_id:
                        existing_item.fb_post_id = item.fb_post_id
                        existing_item.fb_status = "scheduled"
                        existing_item.fb_error = None
                        dirty = True
                except Exception as exc:
                    item.fb_status = "failed"
                    item.fb_error = str(exc)
        else:
            item.fb_status = "skipped"

        if do_ig and r2 is not None and existing is not None:
            if existing_item is None:
                try:
                    stage_ig_media_to_r2(r2, item)
                    existing.items.append(item)
                    existing_by_key[key] = item
                    dirty = True
                except Exception as exc:
                    item.ig_status = "failed"
                    item.ig_error = str(exc)
            elif existing_item.ig_status == "queued":
                try:
                    if not (existing_item.r2_keys and existing_item.public_urls):
                        stage_ig_media_to_r2(r2, item)
                        existing_item.r2_keys = list(item.r2_keys)
                        existing_item.public_urls = list(item.public_urls)
                        dirty = True
                    changed = (
                        existing_item.scheduled_at_utc != item.scheduled_at_utc
                        or existing_item.scheduled_at_local != item.scheduled_at_local
                        or existing_item.caption != item.caption
                        or existing_item.title != item.title
                    )
                    if changed:
                        existing_item.scheduled_at_utc = item.scheduled_at_utc
                        existing_item.scheduled_at_local = item.scheduled_at_local
                        existing_item.caption = item.caption
                        existing_item.title = item.title
                        dirty = True
                        print(
                            f"[RESCHEDULED] Updated queued IG {existing_item.item_id} "
                            f"-> {item.scheduled_at_local}",
                            flush=True,
                        )
                    else:
                        print(
                            f"[SKIP] IG already queued for {existing_item.item_id} "
                            f"at {existing_item.scheduled_at_local}",
                            flush=True,
                        )
                    if item.fb_post_id and not existing_item.fb_post_id:
                        existing_item.fb_post_id = item.fb_post_id
                        existing_item.fb_status = "scheduled"
                        existing_item.fb_error = None
                        dirty = True
                    item.r2_keys = list(existing_item.r2_keys)
                    item.public_urls = list(existing_item.public_urls)
                    item.ig_status = "queued"
                    item.ig_error = None
                except Exception as exc:
                    item.ig_status = "failed"
                    item.ig_error = str(exc)
            else:
                item.r2_keys = list(existing_item.r2_keys)
                item.public_urls = list(existing_item.public_urls)
                item.ig_status = existing_item.ig_status
                item.ig_creation_id = existing_item.ig_creation_id
                item.ig_media_id = existing_item.ig_media_id
                item.ig_error = existing_item.ig_error
                item.published_at_utc = existing_item.published_at_utc
                item.failed_at_utc = existing_item.failed_at_utc
                print(
                    f"[SKIP] IG {existing_item.item_id} already "
                    f"{existing_item.ig_status}; leaving unchanged.",
                    flush=True,
                )
        else:
            item.ig_status = "skipped"

    if local_queue_path is not None:
        # Preserve prior local entries outside this slice so fb_post_id persists.
        merged_local = list(queue.items)
        if prev_local is not None:
            current_keys = {_item_identity(it) for it in queue.items}
            for old_item in prev_local.items:
                if _item_identity(old_item) not in current_keys:
                    merged_local.append(old_item)
        persisted_local = SocialQueue(
            updated_at_utc=datetime.now(timezone.utc).isoformat(),
            timezone_name=queue.timezone_name,
            items=merged_local,
        )
        local_queue_path.write_text(
            persisted_local.model_dump_json(indent=2), encoding="utf-8"
        )
    if r2 is not None and existing is not None and dirty:
        r2.save_queue(existing, queue_key)
    return queue


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for ``schedule`` and ``publish-due`` social commands."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "publish-due":
        meta = _load_meta_config_from_env()
        r2 = R2Client(_load_r2_config_from_env())
        _, published, failed = publish_due_items(
            meta,
            r2,
            queue_key=args.queue_key,
            cleanup_r2=not args.no_cleanup,
            dry_run=args.dry_run,
            max_per_run=args.max_per_run,
            failed_retention_days=args.failed_retention_days,
            history_retention_days=args.history_retention_days,
        )
        print(f"Instagram publish-due finished: published={published}, failed={failed}")
        return 1 if failed else 0

    cfg = load_config()
    export_path = (
        cfg.project_root / "output" / args.date / "social" / "social_export.json"
    )
    from src.social_export import SocialExportReport

    export = SocialExportReport.model_validate_json(
        export_path.read_text(encoding="utf-8")
    )
    start_local = _parse_local_start(args.start, args.timezone)
    queue = build_social_queue(
        export,
        start_local=start_local,
        step_minutes=args.step_minutes,
        start_index=args.start_index,
        end_index=args.end_index,
        timezone_name=args.timezone,
    )
    local_queue_path = export_path.parent / "social_queue.json"

    if args.dry_run:
        if not local_queue_path.is_file():
            local_queue_path.write_text(
                queue.model_dump_json(indent=2), encoding="utf-8"
            )
        print(f"[DRY-RUN] Built {len(queue.items)} queue items -> {local_queue_path}")
        for item in queue.items:
            print(
                f"  - {item.scheduled_at_local} | {item.media_type:8s} | {item.title}"
            )
        return 0

    do_fb = not args.ig_only
    do_ig = not args.fb_only
    meta = _load_meta_config_from_env()
    r2 = R2Client(_load_r2_config_from_env()) if do_ig else None
    schedule_social_items(
        queue,
        meta=meta,
        r2=r2,
        local_queue_path=local_queue_path,
        do_fb=do_fb,
        do_ig=do_ig,
    )
    print(f"Processed {len(queue.items)} items. Saved queue to {local_queue_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
