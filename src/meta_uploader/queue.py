"""Queue builder, idempotent scheduler, due-item publisher, and retention."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import time
from typing import Literal, Optional, TYPE_CHECKING

import httpx

from .graph import (
    publish_instagram_item,
    schedule_facebook_carousel,
    schedule_facebook_reel,
)
from .models import (
    DEFAULT_FAILED_MEDIA_RETENTION_DAYS,
    DEFAULT_QUEUE_HISTORY_RETENTION_DAYS,
    DEFAULT_QUEUE_KEY,
    MetaConfig,
    SocialQueue,
    SocialQueueItem,
    _VIDEO_POLL_INTERVAL_SEC,
    _canonical_item_id,
    _format_error_detail,
    _item_identity,
    _read_caption,
    _redact_secret,
    _resolve_tz,
)
from .r2 import R2Client, stage_ig_media_to_r2

if TYPE_CHECKING:
    from src.social_export import SocialExportReport

_POST_PUBLISH_SAVE_ATTEMPTS = 3
_POST_PUBLISH_SAVE_RETRY_SEC = 0.5
DEFAULT_STEP_MINUTES = 120


def _save_queue_with_retry(
    r2: R2Client,
    queue: SocialQueue,
    queue_key: str,
    *,
    attempts: int = _POST_PUBLISH_SAVE_ATTEMPTS,
    retry_delay_sec: float = _POST_PUBLISH_SAVE_RETRY_SEC,
) -> Optional[Exception]:
    """Retry ``r2.save_queue()`` after publish; return the last error on failure."""
    last_exc: Optional[Exception] = None
    for attempt in range(1, max(1, attempts) + 1):
        try:
            r2.save_queue(queue, queue_key)
            return None
        except Exception as exc:
            last_exc = exc
            if attempt < attempts and retry_delay_sec > 0:
                time.sleep(retry_delay_sec * attempt)
    return last_exc


def build_social_queue(
    export: SocialExportReport,
    *,
    start_local: datetime,
    step_minutes: int = DEFAULT_STEP_MINUTES,
    start_index: int = 1,
    end_index: Optional[int] = None,
    timezone_name: str = "Asia/Kolkata",
    media_filter: Literal["all", "reel", "carousel"] = "all",
) -> SocialQueue:
    """Build scheduled Reel/Carousel queue entries from ``SocialExportReport``.

    ``start_index`` and ``end_index`` are 1-based positions matching
    ``UPLOAD_SCHEDULE.md``. When ``media_filter == "all"`` and multiple stories
    exist, carousels are rotated so the same ``story_id`` is never queued
    back-to-back as both a Reel and a Carousel.
    """
    tz = _resolve_tz(timezone_name)
    reel_entries: list[tuple[Literal["reel", "carousel"], str, str, str, list[str]]] = (
        [
            ("reel", s.story_id, s.title, s.caption_text_path, [s.video_path])
            for s in export.shorts
        ]
        if media_filter in {"all", "reel"}
        else []
    )
    post_entries: list[tuple[Literal["reel", "carousel"], str, str, str, list[str]]] = (
        [
            ("carousel", p.story_id, p.title, p.caption_text_path, list(p.slide_paths))
            for p in export.posts
        ]
        if media_filter in {"all", "carousel"}
        else []
    )
    entries: list[tuple[Literal["reel", "carousel"], str, str, str, list[str]]] = []
    # Prefer alternating Reel/Carousel while never placing the same story_id
    # in adjacent slots when another distinct story is available.
    rem_reels = list(reel_entries)
    rem_posts = list(post_entries)
    last_sid: Optional[str] = None
    prefer_reel = True
    while rem_reels or rem_posts:
        primary, secondary = (
            (rem_reels, rem_posts) if prefer_reel else (rem_posts, rem_reels)
        )
        chosen_list = None
        chosen_idx = 0
        for candidate_list in (primary, secondary):
            for idx, entry in enumerate(candidate_list):
                if entry[1] != last_sid:
                    chosen_list = candidate_list
                    chosen_idx = idx
                    break
            if chosen_list is not None:
                break
        if chosen_list is None:
            chosen_list = primary if primary else secondary
        picked = chosen_list.pop(chosen_idx)
        entries.append(picked)
        last_sid = picked[1]
        prefer_reel = picked[0] != "reel"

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
            tombstone = _canonical_item_id(item)
            if tombstone not in queue.pruned_item_ids:
                queue.pruned_item_ids.append(tombstone)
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
    save_retry_delay_sec: float = _POST_PUBLISH_SAVE_RETRY_SEC,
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
    save_failed = False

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
            err_text = _format_error_detail(exc, meta.page_access_token)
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
            # Retry post-publish persistence in isolation so a storage error
            # never flips an already-published post back to failed.
            save_exc = _save_queue_with_retry(
                r2,
                queue,
                queue_key,
                retry_delay_sec=save_retry_delay_sec,
            )
            if save_exc is not None:
                err_text = _redact_secret(str(save_exc), meta.page_access_token)
                print(
                    f"[WARN] Published IG {item.item_id} ({item.title}) but failed "
                    f"to save queue state after {_POST_PUBLISH_SAVE_ATTEMPTS} "
                    f"attempts; skipping R2 delete and halting run: {err_text}",
                    flush=True,
                )
                save_failed = True
                break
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

    if cleanup_r2 and not dry_run and not save_failed:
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
                f"[CLEANUP] R2 deleted={deleted_objs}, queue_pruned={pruned_items}",
                flush=True,
            )

    return queue, published_count, failed_count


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

    pruned_ids = set(existing.pruned_item_ids) if existing is not None else set()

    dirty = False
    for item in queue.items:
        key = _item_identity(item)
        if item.item_id in pruned_ids or _canonical_item_id(item) in pruned_ids:
            item.fb_status = "skipped"
            item.ig_status = "skipped"
            print(
                f"[SKIP] Item {item.item_id} was previously pruned; "
                f"ignoring old export.",
                flush=True,
            )
            continue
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
                    err_text = _format_error_detail(exc, meta.page_access_token)
                    item.fb_status = "failed"
                    item.fb_error = err_text
                    print(
                        f"[ERROR] Failed to schedule FB {item.item_id} "
                        f"({item.title}): {err_text}",
                        flush=True,
                    )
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
                    err_text = _format_error_detail(exc, meta.page_access_token)
                    item.ig_status = "failed"
                    item.ig_error = err_text
                    print(
                        f"[ERROR] Failed to stage IG {item.item_id} "
                        f"({item.title}): {err_text}",
                        flush=True,
                    )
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
                    err_text = _format_error_detail(exc, meta.page_access_token)
                    item.ig_status = "failed"
                    item.ig_error = err_text
                    print(
                        f"[ERROR] Failed to stage IG {item.item_id} "
                        f"({item.title}): {err_text}",
                        flush=True,
                    )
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
