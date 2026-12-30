"""Unit tests for src.meta_uploader (Meta Graph API + Cloudflare R2 queue)."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path

import httpx
import pytest

from src.meta_uploader import (
    DEFAULT_QUEUE_KEY,
    MetaConfig,
    R2Client,
    R2Config,
    SocialQueue,
    build_social_queue,
    prune_queue_and_r2,
    publish_due_items,
    publish_instagram_item,
    schedule_facebook_carousel,
    schedule_facebook_reel,
    schedule_social_items,
    sign_s3_request,
)
from src.social_export import SocialExportReport, StoryPostExport, StoryShortExport


def _make_export(tmp_path: Path) -> SocialExportReport:
    short_dir = tmp_path / "shorts" / "01_abc"
    post_dir = tmp_path / "posts" / "01_abc"
    short_dir.mkdir(parents=True)
    post_dir.mkdir(parents=True)

    video = short_dir / "final.mp4"
    video.write_bytes(b"fake-mp4")
    srt = short_dir / "captions.srt"
    srt.write_text("", encoding="utf-8")
    short_cap = short_dir / "caption.txt"
    short_cap.write_text("Reel caption #Shorts", encoding="utf-8")

    s1 = post_dir / "slide_01_cover.png"
    s2 = post_dir / "slide_02_sources.png"
    s1.write_bytes(b"png1")
    s2.write_bytes(b"png2")
    post_cap = post_dir / "caption.txt"
    post_cap.write_text("Carousel caption #NewsCarousel", encoding="utf-8")

    return SocialExportReport(
        run_date=date(2026, 12, 23),
        social_dir=str(tmp_path),
        shorts=[
            StoryShortExport(
                story_id="abc123",
                title="Test Headline",
                output_dir=str(short_dir),
                video_path=str(video),
                captions_path=str(srt),
                caption_text_path=str(short_cap),
                duration_sec=45.0,
            )
        ],
        posts=[
            StoryPostExport(
                story_id="abc123",
                title="Test Headline",
                output_dir=str(post_dir),
                slide_paths=[str(s1), str(s2)],
                caption_text_path=str(post_cap),
            )
        ],
    )


def test_build_social_queue_alternates_and_converts_tz(tmp_path: Path) -> None:
    export = _make_export(tmp_path)
    start = datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)
    queue = build_social_queue(
        export,
        start_local=start,
        step_minutes=60,
        timezone_name="Asia/Kolkata",
    )
    assert len(queue.items) == 2
    assert queue.items[0].media_type == "reel"
    assert queue.items[1].media_type == "carousel"
    assert queue.items[0].caption == "Reel caption #Shorts"
    assert queue.items[1].caption == "Carousel caption #NewsCarousel"
    assert queue.items[0].scheduled_at_local.endswith("+05:30")
    assert "08:30:00" in queue.items[0].scheduled_at_local
    assert "09:30:00" in queue.items[1].scheduled_at_local


def test_build_social_queue_start_index_validation(tmp_path: Path) -> None:
    export = _make_export(tmp_path)
    with pytest.raises(ValueError, match="start_index"):
        build_social_queue(
            export,
            start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
            start_index=0,
        )


def test_sign_s3_request_produces_sigv4_headers() -> None:
    headers = sign_s3_request(
        method="PUT",
        url="https://acct.r2.cloudflarestorage.com/my-bucket/social/test.mp4",
        access_key_id="AKIAEXAMPLE",
        secret_access_key="SECRETEXAMPLE",
        payload=b"hello",
        content_type="video/mp4",
        now_utc=datetime(2026, 12, 24, 0, 0, 0, tzinfo=timezone.utc),
    )
    assert headers["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/20261224/auto/s3/aws4_request"
    )
    assert (
        "content-type;host;x-amz-content-sha256;x-amz-date" in headers["Authorization"]
    )
    assert headers["x-amz-date"] == "20261224T000000Z"
    assert headers["Content-Type"] == "video/mp4"


def test_schedule_facebook_carousel_and_reel(tmp_path: Path) -> None:
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    reel_item, carousel_item = queue.items
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        url = str(request.url)
        if url.endswith("/photos"):
            return httpx.Response(200, json={"id": f"photo_{len(seen)}"})
        if url.endswith("/feed"):
            return httpx.Response(200, json={"id": "fb_post_99"})
        if url.endswith("/video_reels"):
            body = request.content.decode("utf-8", errors="ignore")
            if "upload_phase=start" in body:
                return httpx.Response(
                    200,
                    json={
                        "video_id": "vid_77",
                        "upload_url": "https://rupload.facebook.com/upload/vid_77",
                    },
                )
            return httpx.Response(200, json={"success": True})
        if url.startswith("https://rupload.facebook.com/"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)

    meta = MetaConfig(
        fb_page_id="12345",
        ig_user_id="67890",
        page_access_token="tok",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    post_id = schedule_facebook_carousel(meta, carousel_item, client=client)
    video_id = schedule_facebook_reel(meta, reel_item, client=client)
    assert post_id == "fb_post_99"
    assert video_id == "vid_77"
    assert any(u.endswith("/photos") for _, u in seen)
    assert any(u.endswith("/feed") for _, u in seen)
    assert any(u.startswith("https://rupload.facebook.com/") for _, u in seen)


def test_publish_instagram_reel_and_carousel(tmp_path: Path) -> None:
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    reel_item, carousel_item = queue.items
    reel_item.public_urls = ["https://cdn.example.com/reel.mp4"]
    carousel_item.public_urls = [
        "https://cdn.example.com/s1.png",
        "https://cdn.example.com/s2.png",
    ]
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        counter["n"] += 1
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": f"ig_pub_{counter['n']}"})
        return httpx.Response(200, json={"id": f"ig_cont_{counter['n']}"})

    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    client = httpx.Client(transport=httpx.MockTransport(handler))

    reel_cid, reel_mid = publish_instagram_item(
        meta, reel_item, client=client, poll_interval_sec=0.0
    )
    car_cid, car_mid = publish_instagram_item(
        meta, carousel_item, client=client, poll_interval_sec=0.0
    )
    assert reel_cid == "ig_cont_1"
    assert reel_mid == "ig_pub_2"
    assert car_cid == "ig_cont_5"
    assert car_mid == "ig_pub_6"


def test_publish_due_items_publishes_only_due_and_cleans_r2(tmp_path: Path) -> None:
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    due_item, future_item = queue.items
    due_item.ig_status = "queued"
    due_item.r2_keys = ["social/reel.mp4"]
    due_item.public_urls = ["https://cdn.example.com/reel.mp4"]
    future_item.ig_status = "queued"
    future_item.r2_keys = ["social/s1.png", "social/s2.png"]
    future_item.public_urls = [
        "https://cdn.example.com/s1.png",
        "https://cdn.example.com/s2.png",
    ]

    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
        "social/reel.mp4": b"mp4",
    }

    def r2_handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404)
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            store.pop(key, None)
            return httpx.Response(204)
        return httpx.Response(405)

    def meta_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "ig_live_1"})
        return httpx.Response(200, json={"id": "ig_c_1"})

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    updated, published, failed = publish_due_items(
        meta,
        r2,
        now_utc=datetime(2026, 12, 24, 3, 5, tzinfo=timezone.utc),
        http_client=httpx.Client(transport=httpx.MockTransport(meta_handler)),
        poll_interval_sec=0.0,
    )
    assert published == 1
    assert failed == 0
    assert updated.items[0].ig_status == "published"
    assert updated.items[0].ig_media_id == "ig_live_1"
    assert updated.items[1].ig_status == "queued"
    assert "social/reel.mp4" not in store
    persisted = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert persisted.items[0].ig_status == "published"


def test_publish_due_items_saves_per_item_and_respects_max_per_run(
    tmp_path: Path,
) -> None:
    """Prevent duplicate publishes on mid-batch crash and allow paced catch-up."""
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
        step_minutes=10,
    )
    for idx, item in enumerate(queue.items):
        item.ig_status = "queued"
        item.r2_keys = [f"social/item_{idx}.bin"]
        item.public_urls = [
            f"https://cdn.example.com/item_{idx}.bin",
        ]

    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
    }
    put_calls = 0

    def r2_handler(request: httpx.Request) -> httpx.Response:
        nonlocal put_calls
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404)
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            put_calls += 1
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            store.pop(key, None)
            return httpx.Response(204)
        return httpx.Response(405)

    def meta_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "ig_live"})
        return httpx.Response(200, json={"id": "ig_c"})

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    now = datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)

    # First run with max_per_run=1 publishes only the first overdue item.
    updated, published, failed = publish_due_items(
        meta,
        r2,
        now_utc=now,
        max_per_run=1,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_handler)),
        poll_interval_sec=0.0,
    )
    assert published == 1
    assert failed == 0
    assert put_calls == 1
    assert updated.items[0].ig_status == "published"
    assert updated.items[1].ig_status == "queued"

    # Full run publishes the remaining overdue item and saves immediately again.
    updated, published, failed = publish_due_items(
        meta,
        r2,
        now_utc=now,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_handler)),
        poll_interval_sec=0.0,
    )
    assert published == 1
    assert failed == 0
    assert put_calls == 2
    assert updated.items[1].ig_status == "published"


def test_social_publish_workflow_installs_pillow() -> None:
    """Regression guard: src.config_loader imports src.theme (PIL)."""
    wf = (
        Path(__file__).resolve().parent.parent
        / ".github"
        / "workflows"
        / "social_publish.yml"
    )
    text = wf.read_text(encoding="utf-8")
    for pkg in (
        "httpx",
        "pydantic",
        "pydantic-settings",
        "python-dotenv",
        "pyyaml",
        "pillow",
    ):
        assert pkg in text


def test_publish_due_items_logs_and_redacts_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Failure details must print to CI logs without leaking access_token."""
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    due_item = queue.items[0]
    due_item.ig_status = "queued"
    due_item.r2_keys = ["social/reel.mp4"]
    due_item.public_urls = ["https://cdn.example.com/reel.mp4"]
    queue.items[1].ig_status = "skipped"

    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
    }

    def r2_handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            store[key] = request.content
            return httpx.Response(200)
        return httpx.Response(405)

    secret_token = "SUPER_SECRET_META_TOKEN"

    def meta_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"id": "ig_c_fail"})

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token=secret_token)
    updated, published, failed = publish_due_items(
        meta,
        r2,
        now_utc=datetime(2026, 12, 24, 3, 5, tzinfo=timezone.utc),
        http_client=httpx.Client(transport=httpx.MockTransport(meta_handler)),
        poll_interval_sec=0.0,
    )
    assert published == 0
    assert failed == 1
    assert updated.items[0].ig_status == "failed"
    assert updated.items[0].ig_error is not None
    assert secret_token not in updated.items[0].ig_error
    assert "access_token=***" in updated.items[0].ig_error

    stdout = capsys.readouterr().out
    assert f"[ERROR] Failed to publish IG {due_item.item_id}" in stdout
    assert secret_token not in stdout
    assert "access_token=***" in stdout


def test_prune_queue_and_r2_retention_and_safety(tmp_path: Path) -> None:
    """Clean stale failed media (7d) & old history (30d); keep active items."""
    export = _make_export(tmp_path)
    base_queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc),
    )
    template_reel, template_car = base_queue.items

    def _clone(
        template,
        item_id: str,
        status: str,
        when_utc: str,
        r2_keys: list[str] | None = None,
        err: str | None = None,
    ):
        return template.model_copy(
            update={
                "item_id": item_id,
                "ig_status": status,
                "scheduled_at_utc": when_utc,
                "published_at_utc": when_utc if status == "published" else None,
                "r2_keys": list(r2_keys or []),
                "public_urls": (
                    [f"https://cdn.example.com/{k}" for k in (r2_keys or [])]
                ),
                "ig_error": err,
            }
        )

    queue = SocialQueue(
        updated_at_utc="2026-12-29T00:00:00+00:00",
        items=[
            _clone(
                template_reel,
                "recent-failed",
                "failed",
                "2026-12-26T00:00:00+00:00",
                ["social/recent_fail.mp4"],
                "err recent",
            ),
            _clone(
                template_reel,
                "stale-failed",
                "failed",
                "2026-12-20T00:00:00+00:00",
                ["social/stale_fail.mp4"],
                "err stale",
            ),
            _clone(
                template_car,
                "old-published",
                "published",
                "2026-11-20T00:00:00+00:00",
            ),
            _clone(
                template_car,
                "old-skipped",
                "skipped",
                "2026-11-20T00:00:00+00:00",
                ["social/old_skip.png"],
            ),
            _clone(
                template_reel,
                "old-failed",
                "failed",
                "2026-11-20T00:00:00+00:00",
                ["social/old_fail.mp4"],
                "err old",
            ),
            _clone(
                template_reel,
                "old-queued",
                "queued",
                "2026-11-01T00:00:00+00:00",
                ["social/old_queued.mp4"],
            ),
            _clone(
                template_car,
                "old-pending",
                "pending",
                "2026-11-01T00:00:00+00:00",
            ),
        ],
    )
    deleted: list[str] = []
    puts = 0
    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
    }

    def r2_handler(request: httpx.Request) -> httpx.Response:
        nonlocal puts
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            puts += 1
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            deleted.append(key)
            return httpx.Response(204)
        return httpx.Response(405)

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    now = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)
    deleted_count, pruned_count = prune_queue_and_r2(queue, r2, now_utc=now)
    assert deleted_count == 3
    assert pruned_count == 3
    assert set(deleted) == {
        "social/stale_fail.mp4",
        "social/old_skip.png",
        "social/old_fail.mp4",
    }
    remaining = {item.item_id: item for item in queue.items}
    assert set(remaining) == {
        "recent-failed",
        "stale-failed",
        "old-queued",
        "old-pending",
    }
    assert remaining["recent-failed"].r2_keys == ["social/recent_fail.mp4"]
    assert remaining["stale-failed"].r2_keys == []
    assert remaining["stale-failed"].public_urls == []
    assert remaining["stale-failed"].ig_error == "err stale"

    # Second pass is a no-op; publish_due_items should not write queue to R2.
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    publish_due_items(
        meta,
        r2,
        now_utc=datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc),
        dry_run=True,
    )
    assert puts == 0
    # Verify non-dry-run with nothing stale also skips saving queue.
    empty_queue = SocialQueue(updated_at_utc="2026-12-29T00:00:00+00:00", items=[])
    store[DEFAULT_QUEUE_KEY] = empty_queue.model_dump_json().encode("utf-8")
    publish_due_items(meta, r2, now_utc=now)
    assert puts == 0


def test_publish_due_items_f1_retention_counts_from_failure_time(
    tmp_path: Path,
) -> None:
    """Overdue items that fail today keep media for 7d and history for 30d."""
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc),
    )
    overdue = queue.items[0]
    overdue.ig_status = "queued"
    overdue.r2_keys = ["social/overdue.mp4"]
    overdue.public_urls = ["https://cdn.example.com/overdue.mp4"]
    queue.items[1].ig_status = "skipped"
    queue.items[1].published_at_utc = "2026-12-28T00:00:00+00:00"

    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
        "social/overdue.mp4": b"mp4",
    }
    deleted: list[str] = []

    def r2_handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            deleted.append(key)
            store.pop(key, None)
            return httpx.Response(204)
        return httpx.Response(405)

    def meta_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")

    fail_time = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)
    updated, published, failed = publish_due_items(
        meta,
        r2,
        now_utc=fail_time,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_handler)),
        poll_interval_sec=0.0,
    )
    assert (published, failed) == (0, 1)
    assert updated.items[0].failed_at_utc == fail_time.isoformat()
    assert updated.items[0].r2_keys == ["social/overdue.mp4"]
    assert deleted == []

    # +8 days: stale failed media deleted, record & error preserved.
    after_8d = datetime(2027, 1, 6, 0, 0, tzinfo=timezone.utc)
    updated, _, _ = publish_due_items(meta, r2, now_utc=after_8d)
    assert deleted == ["social/overdue.mp4"]
    assert updated.items[0].r2_keys == []
    assert updated.items[0].public_urls == []
    assert updated.items[0].ig_error

    # +31 days: terminal record pruned from queue JSON and saved.
    after_31d = datetime(2027, 1, 29, 0, 0, tzinfo=timezone.utc)
    updated, _, _ = publish_due_items(meta, r2, now_utc=after_31d)
    persisted = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert persisted.items == []
    assert updated.items == []


def test_publish_due_items_f2_isolated_post_publish_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Save or R2 delete failure after IG publish never flips status to failed."""
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    due_item = queue.items[0]
    due_item.ig_status = "queued"
    due_item.r2_keys = ["social/reel_a.mp4", "social/reel_b.mp4"]
    due_item.public_urls = ["https://cdn.example.com/reel_a.mp4"]
    queue.items[1].ig_status = "skipped"

    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
    }
    deleted: list[str] = []

    def r2_delete_fails_handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            if key == "social/reel_a.mp4":
                return httpx.Response(500, text="r2 delete boom")
            deleted.append(key)
            return httpx.Response(204)
        return httpx.Response(405)

    def meta_ok_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "ig_live_ok"})
        return httpx.Response(200, json={"id": "ig_c_ok"})

    r2_cfg = R2Config(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        access_key_id="AK",
        secret_access_key="SK",
        bucket_name="my-bucket",
        public_base_url="https://cdn.example.com",
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="SECRET_TOK")
    now = datetime(2026, 12, 24, 3, 5, tzinfo=timezone.utc)

    r2_del_fail = R2Client(
        r2_cfg,
        client=httpx.Client(transport=httpx.MockTransport(r2_delete_fails_handler)),
    )
    updated, published, failed = publish_due_items(
        meta,
        r2_del_fail,
        now_utc=now,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_ok_handler)),
        poll_interval_sec=0.0,
    )
    assert (published, failed) == (1, 0)
    assert updated.items[0].ig_status == "published"
    assert updated.items[0].ig_media_id == "ig_live_ok"
    assert deleted == ["social/reel_b.mp4"]
    persisted = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert persisted.items[0].ig_status == "published"
    assert "[WARN]" in capsys.readouterr().out

    # Save failure after IG accepts post also preserves published state.
    store[DEFAULT_QUEUE_KEY] = queue.model_dump_json().encode("utf-8")

    def r2_save_fails_handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            return httpx.Response(500, text="r2 put boom")
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(405)

    r2_put_fail = R2Client(
        r2_cfg,
        client=httpx.Client(transport=httpx.MockTransport(r2_save_fails_handler)),
    )
    updated, published, failed = publish_due_items(
        meta,
        r2_put_fail,
        now_utc=now,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_ok_handler)),
        poll_interval_sec=0.0,
        save_retry_delay_sec=0.0,
    )
    assert (published, failed) == (1, 0)
    assert updated.items[0].ig_status == "published"
    assert "failed to save queue state" in capsys.readouterr().out


def test_publish_due_items_f5_cleanup_deletes_and_saves_queue(
    tmp_path: Path,
) -> None:
    """Cleanup triggered through publish_due_items deletes media and saves R2."""
    export = _make_export(tmp_path)
    base_queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
    )
    stale_failed = base_queue.items[0].model_copy(
        update={
            "item_id": "stale-failed",
            "ig_status": "failed",
            "failed_at_utc": "2026-12-20T00:00:00+00:00",
            "r2_keys": ["social/stale.mp4"],
            "public_urls": ["https://cdn.example.com/social/stale.mp4"],
            "ig_error": "prior failure",
        }
    )
    old_published = base_queue.items[1].model_copy(
        update={
            "item_id": "old-published",
            "ig_status": "published",
            "published_at_utc": "2026-11-20T00:00:00+00:00",
            "r2_keys": [],
            "public_urls": [],
        }
    )
    queue = SocialQueue(
        updated_at_utc="2026-12-29T00:00:00+00:00",
        items=[stale_failed, old_published],
    )
    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
        "social/stale.mp4": b"mp4",
    }
    deleted: list[str] = []
    puts = 0

    def r2_handler(request: httpx.Request) -> httpx.Response:
        nonlocal puts
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            puts += 1
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            deleted.append(key)
            store.pop(key, None)
            return httpx.Response(204)
        return httpx.Response(405)

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    now = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)

    updated, published, failed = publish_due_items(meta, r2, now_utc=now)
    assert (published, failed) == (0, 0)
    assert deleted == ["social/stale.mp4"]
    assert puts == 1
    persisted = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert [it.item_id for it in persisted.items] == ["stale-failed"]
    assert persisted.items[0].r2_keys == []
    assert persisted.items[0].ig_error == "prior failure"
    assert [it.item_id for it in updated.items] == ["stale-failed"]


def test_build_social_queue_f15_item_id_independent_of_position(
    tmp_path: Path,
) -> None:
    """item_id depends only on run_date, media_type, and story_id (no seq_num)."""
    export = _make_export(tmp_path)
    start = datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)
    q_full = build_social_queue(export, start_local=start, start_index=1)
    q_shifted = build_social_queue(export, start_local=start, start_index=2)
    assert q_full.items[0].item_id == "2026-12-23-reel-abc123"
    assert q_full.items[1].item_id == "2026-12-23-carousel-abc123"
    assert q_shifted.items[0].item_id == "2026-12-23-carousel-abc123"


def test_schedule_social_items_f6_and_f14_idempotent_fb_and_ig_reschedule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Rerunning schedule never duplicates FB and updates queued IG in place."""
    export = _make_export(tmp_path)
    local_q = tmp_path / "social_queue.json"
    store: dict[str, bytes] = {}
    media_puts = 0
    fb_calls = 0

    def r2_handler(request: httpx.Request) -> httpx.Response:
        nonlocal media_puts
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404)
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            if key != DEFAULT_QUEUE_KEY:
                media_puts += 1
            store[key] = request.content
            return httpx.Response(200)
        return httpx.Response(405)

    def meta_handler(request: httpx.Request) -> httpx.Response:
        nonlocal fb_calls
        url = str(request.url)
        if url.endswith("/photos"):
            return httpx.Response(200, json={"id": "ph_1"})
        if url.endswith("/feed"):
            fb_calls += 1
            return httpx.Response(200, json={"id": f"fb_car_{fb_calls}"})
        if url.endswith("/video_reels"):
            body = request.content.decode("utf-8", errors="ignore")
            if "upload_phase=start" in body:
                return httpx.Response(
                    200,
                    json={
                        "video_id": f"fb_vid_{fb_calls + 1}",
                        "upload_url": "https://rupload.facebook.com/upload/v",
                    },
                )
            fb_calls += 1
            return httpx.Response(200, json={"success": True})
        if url.startswith("https://rupload.facebook.com/"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)

    r2 = R2Client(
        R2Config(
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            access_key_id="AK",
            secret_access_key="SK",
            bucket_name="my-bucket",
            public_base_url="https://cdn.example.com",
        ),
        client=httpx.Client(transport=httpx.MockTransport(r2_handler)),
    )
    meta = MetaConfig(fb_page_id="12345", ig_user_id="67890", page_access_token="tok")
    http_client = httpx.Client(transport=httpx.MockTransport(meta_handler))

    # Run 1: schedules both FB items (1 reel + 1 carousel) and uploads 3 media files.
    q1 = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
    )
    schedule_social_items(
        q1, meta=meta, r2=r2, local_queue_path=local_q, http_client=http_client
    )
    assert fb_calls == 2
    assert media_puts == 3
    assert q1.items[0].fb_post_id == "fb_vid_1"
    assert q1.items[1].fb_post_id == "fb_car_2"

    # Run 2 (new start time): FB skipped (no dupes), IG rescheduled without re-upload.
    q2 = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 5, 0, tzinfo=timezone.utc),
    )
    schedule_social_items(
        q2, meta=meta, r2=r2, local_queue_path=local_q, http_client=http_client
    )
    assert fb_calls == 2
    assert media_puts == 3
    persisted = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert persisted.items[0].scheduled_at_utc == q2.items[0].scheduled_at_utc
    assert persisted.items[0].fb_post_id == "fb_vid_1"
    assert "[RESCHEDULED]" in capsys.readouterr().out

    # Run 3 (local queue wiped; legacy seq_num ID in R2, item 0 already published):
    # FB still skipped via R2 fb_post_id; published IG untouched, no media re-upload.
    local_q.unlink()
    persisted.items[0].item_id = "2026-12-23-01-reel-abc123"
    persisted.items[0].ig_status = "published"
    store[DEFAULT_QUEUE_KEY] = persisted.model_dump_json().encode("utf-8")
    q3 = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc),
    )
    schedule_social_items(
        q3, meta=meta, r2=r2, local_queue_path=local_q, http_client=http_client
    )
    assert fb_calls == 2
    assert media_puts == 3
    persisted_after = SocialQueue.model_validate(json.loads(store[DEFAULT_QUEUE_KEY]))
    assert persisted_after.items[0].ig_status == "published"
    assert persisted_after.items[0].scheduled_at_utc == q2.items[0].scheduled_at_utc
    assert persisted_after.items[1].scheduled_at_utc == q3.items[1].scheduled_at_utc


def test_publish_due_items_f2_retries_save_and_halts_on_persistent_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Retry post-publish save; persistent failure skips delete and halts batch."""
    export = _make_export(tmp_path)
    queue = build_social_queue(
        export,
        start_local=datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc),
        step_minutes=5,
    )
    for idx, item in enumerate(queue.items):
        item.ig_status = "queued"
        item.r2_keys = [f"social/item_{idx}.bin"]
        item.public_urls = [f"https://cdn.example.com/item_{idx}.bin"]
    stale_failed = queue.items[0].model_copy(
        update={
            "item_id": "stale-failed",
            "ig_status": "failed",
            "failed_at_utc": "2026-12-01T00:00:00+00:00",
            "r2_keys": ["social/stale.bin"],
            "public_urls": ["https://cdn.example.com/stale.bin"],
            "ig_error": "old error",
        }
    )
    queue.items.append(stale_failed)

    r2_cfg = R2Config(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        access_key_id="AK",
        secret_access_key="SK",
        bucket_name="my-bucket",
        public_base_url="https://cdn.example.com",
    )
    meta = MetaConfig(ig_user_id="67890", page_access_token="tok")
    now = datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)

    def meta_ok_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "ig_live"})
        return httpx.Response(200, json={"id": "ig_c"})

    # Case 1: persistent PUT failure retries 3x, skips deletes, halts before item 1.
    store: dict[str, bytes] = {
        DEFAULT_QUEUE_KEY: queue.model_dump_json().encode("utf-8"),
    }
    put_attempts = 0
    deleted: list[str] = []
    publish_calls = 0

    def r2_always_fail_put(request: httpx.Request) -> httpx.Response:
        nonlocal put_attempts
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            put_attempts += 1
            return httpx.Response(500, text="r2 outage")
        if request.method == "DELETE":
            deleted.append(key)
            return httpx.Response(204)
        return httpx.Response(405)

    def counting_meta_handler(request: httpx.Request) -> httpx.Response:
        nonlocal publish_calls
        if request.url.path.endswith("/media_publish"):
            publish_calls += 1
        return meta_ok_handler(request)

    r2_fail = R2Client(
        r2_cfg,
        client=httpx.Client(transport=httpx.MockTransport(r2_always_fail_put)),
    )
    updated, published, failed = publish_due_items(
        meta,
        r2_fail,
        now_utc=now,
        http_client=httpx.Client(transport=httpx.MockTransport(counting_meta_handler)),
        poll_interval_sec=0.0,
        save_retry_delay_sec=0.0,
    )
    assert (published, failed) == (1, 0)
    assert publish_calls == 1
    assert put_attempts == 3
    assert deleted == []
    assert updated.items[0].ig_status == "published"
    assert updated.items[1].ig_status == "queued"
    assert updated.items[2].r2_keys == ["social/stale.bin"]
    assert "skipping R2 delete and halting run" in capsys.readouterr().out

    # Case 2: transient PUT failure on attempt 1 recovers on retry 2 and continues.
    put_attempts = 0
    deleted.clear()

    def r2_transient_put(request: httpx.Request) -> httpx.Response:
        nonlocal put_attempts
        key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "GET":
            return httpx.Response(200, content=store[key])
        if request.method == "PUT":
            put_attempts += 1
            if put_attempts == 1:
                return httpx.Response(500, text="transient blip")
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            deleted.append(key)
            return httpx.Response(204)
        return httpx.Response(405)

    r2_flaky = R2Client(
        r2_cfg,
        client=httpx.Client(transport=httpx.MockTransport(r2_transient_put)),
    )
    updated, published, failed = publish_due_items(
        meta,
        r2_flaky,
        now_utc=now,
        http_client=httpx.Client(transport=httpx.MockTransport(meta_ok_handler)),
        poll_interval_sec=0.0,
        save_retry_delay_sec=0.0,
    )
    assert (published, failed) == (2, 0)
    assert put_attempts == 4  # 2 for item 0 + 1 for item 1 + 1 for stale cleanup
    assert updated.items[0].ig_status == "published"
    assert updated.items[1].ig_status == "published"
    assert "social/item_0.bin" in deleted
    assert "social/item_1.bin" in deleted
    assert "social/stale.bin" in deleted
