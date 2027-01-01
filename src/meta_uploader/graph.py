"""Meta Graph API calls for Facebook native scheduling and IG publishing."""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any, Optional

import httpx

from .models import (
    MetaConfig,
    SocialQueueItem,
    _VIDEO_POLL_INTERVAL_SEC,
    _VIDEO_POLL_MAX_ATTEMPTS,
    _format_error_detail,
    _unix_ts,
)


def _raise_for_graph_status(resp: httpx.Response, secret: str = "") -> None:
    """Raise ``HTTPStatusError`` with the redacted Graph API response body."""
    if resp.is_success:
        return
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # Use ``from None`` so tracebacks never expose an unredacted token URL.
        raise httpx.HTTPStatusError(
            _format_error_detail(exc, secret),
            request=exc.request,
            response=exc.response,
        ) from None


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
        _raise_for_graph_status(resp, meta.page_access_token)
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
    _raise_for_graph_status(resp, meta.page_access_token)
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
    _raise_for_graph_status(start_resp, meta.page_access_token)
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
    _raise_for_graph_status(upload_resp, meta.page_access_token)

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
    _raise_for_graph_status(finish_resp, meta.page_access_token)
    return video_id


_POLL_MAX_TRANSIENT_ERRORS = 3


def _wait_for_ig_container(
    meta: MetaConfig,
    creation_id: str,
    http: httpx.Client,
    *,
    poll_interval_sec: float = _VIDEO_POLL_INTERVAL_SEC,
    max_attempts: int = _VIDEO_POLL_MAX_ATTEMPTS,
    max_transient_errors: int = _POLL_MAX_TRANSIENT_ERRORS,
) -> None:
    """Poll Instagram media container until Meta finishes transcoding it."""
    transient_errors = 0
    for _ in range(max_attempts):
        try:
            resp = http.get(
                f"{meta.base_url}/{creation_id}",
                params={
                    "fields": "status_code,status",
                    "access_token": meta.page_access_token,
                },
            )
            _raise_for_graph_status(resp, meta.page_access_token)
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code < 500:
                raise
            transient_errors += 1
            if transient_errors >= max_transient_errors:
                raise
            if poll_interval_sec > 0:
                time.sleep(poll_interval_sec)
            continue
        except httpx.TransportError:
            transient_errors += 1
            if transient_errors >= max_transient_errors:
                raise
            if poll_interval_sec > 0:
                time.sleep(poll_interval_sec)
            continue
        transient_errors = 0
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
        _raise_for_graph_status(create_resp, meta.page_access_token)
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
            _raise_for_graph_status(child_resp, meta.page_access_token)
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
        _raise_for_graph_status(parent_resp, meta.page_access_token)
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
    _raise_for_graph_status(pub_resp, meta.page_access_token)
    return creation_id, str(pub_resp.json()["id"])
