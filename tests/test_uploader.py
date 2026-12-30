"""Unit tests for Stage 6 Task 6.3 YouTube private & scheduled uploader."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from src.config_loader import AppConfig, load_config
from src.qa import PrePublishQaReport
from src.schemas import EpisodeScript, ScriptBeat, StorySourceRef
from src.scriptwriter import EpisodeMetadata
from src.uploader import (
    build_video_insert_body,
    resolve_publish_at,
    upload_episode_to_youtube,
)
from src.video_review import record_video_review


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    secrets = tmp_path / "client_secrets.json"
    secrets.write_text(
        json.dumps({"installed": {"client_id": "test-id"}}),
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n" f"YOUTUBE_CLIENT_SECRETS_PATH={secrets.name}\n",
        encoding="utf-8",
    )
    cfg = load_config(env_file=env_file)
    return cfg.model_copy(update={"project_root": tmp_path})


def _seed_ready_episode(ep_dir: Path, *, approved: bool = True) -> None:
    ep_dir.mkdir(parents=True, exist_ok=True)
    run_dt = date(2026, 12, 18)
    story_url = "https://example.com/story-1"
    script = EpisodeScript(
        run_date=run_dt,
        approved=approved,
        episode_title="India Tech Policy Update",
        stories_used=[
            StorySourceRef(
                story_id="st_1",
                title="Tech Policy Update",
                source_name="PIB",
                url=story_url,
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                story_id="st_1",
                section="story",
                chapter_title="Tech Policy Update",
                narration="सरकार ने नई नीति जारी की है।",
                on_screen_text="New Tech Policy Released",
                visual_type="stock_photo",
                visual_query="modern government office",
                on_screen_source="Source: PIB",
                source_url=story_url,
            )
        ],
    )
    meta = EpisodeMetadata(
        title="NAFO: India Tech Policy Update | Dec 18, 2026",
        description=f"Daily briefing.\n\nVerified Sources:\n- {story_url}",
        chapters=[{"time": "00:00:00", "title": "Tech Policy Update"}],
        tags=["NAFO", "India", "Tech"],
        hashtags=["#NAFO"],
        cta="Subscribe to NAFO.",
        language_mode="hi_audio_en_text",
        privacy_status="private",
    )
    (ep_dir / "script.json").write_text(
        script.model_dump_json(indent=2), encoding="utf-8"
    )
    (ep_dir / "metadata.json").write_text(
        meta.model_dump_json(indent=2), encoding="utf-8"
    )
    (ep_dir / "final.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    Image.new("RGB", (1280, 720), (15, 20, 30)).save(ep_dir / "thumbnail.png")


def _seed_video_review(ep_dir: Path, *, approve: bool = True) -> None:
    (ep_dir / "qa_report.json").write_text(
        PrePublishQaReport(
            run_date=date(2026, 12, 18), episode_dir=str(ep_dir), passed=True
        ).model_dump_json(),
        encoding="utf-8",
    )
    record_video_review(ep_dir, approve=approve, require_qa=True)


class _FakeInsertReq:
    def __init__(self, video_id: str) -> None:
        self._chunks = 0
        self._video_id = video_id

    def next_chunk(self):
        self._chunks += 1
        if self._chunks == 1:
            return SimpleNamespace(progress=lambda: 0.5), None
        return None, {"id": self._video_id}


class _FakeYoutubeService:
    def __init__(
        self,
        *,
        video_id: str = "yt_abc123",
        fail_thumbnail: bool = False,
    ) -> None:
        self.video_id = video_id
        self.fail_thumbnail = fail_thumbnail
        self.inserted_bodies: list[dict] = []
        self.thumbnail_calls: list[str] = []

    def videos(self):
        outer = self

        class _Videos:
            def insert(self, *, part, body, media_body):
                assert part == "snippet,status"
                assert media_body is not None
                outer.inserted_bodies.append(body)
                return _FakeInsertReq(outer.video_id)

        return _Videos()

    def thumbnails(self):
        outer = self

        class _Thumbs:
            def set(self, *, videoId, media_body):
                assert media_body is not None

                class _Exec:
                    def execute(self):
                        if outer.fail_thumbnail:
                            raise RuntimeError("Channel not verified")
                        outer.thumbnail_calls.append(videoId)
                        return {"items": [{"default": {}}]}

                return _Exec()

        return _Thumbs()


def test_resolve_publish_at_and_video_body_enforce_private_schedule(
    tmp_path: Path,
) -> None:
    """publishAt resolves to 19:00 IST and insert body always stays private."""
    cfg = _isolated_cfg(tmp_path)
    run_dt = date(2026, 12, 18)

    assert resolve_publish_at(run_dt, cfg, schedule=False) is None

    pub = resolve_publish_at(
        run_dt,
        cfg,
        schedule=True,
        now_provider=lambda tz: datetime(2026, 12, 18, 18, 45, tzinfo=tz),
    )
    assert pub == "2026-12-18T19:00:00+05:30"

    with pytest.raises(ValueError, match="already in the past"):
        resolve_publish_at(
            run_dt,
            cfg,
            schedule=True,
            now_provider=lambda tz: datetime(2026, 12, 18, 19, 5, tzinfo=tz),
        )

    with pytest.raises(ValueError, match="timezone offset"):
        resolve_publish_at(
            run_dt,
            cfg,
            schedule=True,
            publish_at_override="2026-12-18T19:00:00",
        )

    with pytest.raises(ValueError, match="already in the past"):
        resolve_publish_at(
            run_dt,
            cfg,
            schedule=True,
            publish_at_override="2020-01-01T10:00:00+00:00",
            now_provider=lambda tz: datetime(2026, 12, 18, 18, 45, tzinfo=tz),
        )

    with pytest.raises(ValueError, match="already in the past"):
        resolve_publish_at(
            run_dt,
            cfg,
            schedule=True,
            publish_at_override="2026-12-18T19:00:00+05:30",
            now_provider=lambda tz: datetime(2026, 12, 18, 19, 0, tzinfo=tz),
        )

    assert (
        resolve_publish_at(
            run_dt,
            cfg,
            schedule=True,
            publish_at_override="2026-12-18T20:00:00+05:30",
            now_provider=lambda tz: datetime(2026, 12, 18, 19, 0, tzinfo=tz),
        )
        == "2026-12-18T20:00:00+05:30"
    )

    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_ready_episode(ep_dir, approved=True)
    script = EpisodeScript.model_validate_json(
        (ep_dir / "script.json").read_text(encoding="utf-8")
    )
    meta = EpisodeMetadata.model_validate_json(
        (ep_dir / "metadata.json").read_text(encoding="utf-8")
    )
    body = build_video_insert_body(meta, script, publish_at=pub)
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["publishAt"] == "2026-12-18T19:00:00+05:30"
    assert body["snippet"]["defaultLanguage"] == "hi"
    assert body["snippet"]["categoryId"] == "25"


def test_upload_episode_enforces_gates_and_handles_resumable_upload(
    tmp_path: Path,
) -> None:
    """Uploader blocks unapproved/QA-failing runs and succeeds with mock API."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_ready_episode(ep_dir, approved=False)

    with pytest.raises(PermissionError, match="not approved"):
        upload_episode_to_youtube(ep_dir, cfg)

    _seed_ready_episode(ep_dir, approved=True)

    def _fail_qa(edir: Path, _cfg: AppConfig, **_kw):
        return (
            PrePublishQaReport(
                episode_dir=str(edir),
                passed=False,
                errors=["bad loudness"],
            ),
            edir / "qa_report.json",
        )

    with pytest.raises(RuntimeError, match="Pre-publish QA failed"):
        upload_episode_to_youtube(ep_dir, cfg, qa_runner=_fail_qa)

    def _pass_qa(edir: Path, _cfg: AppConfig, **_kw):
        return (
            PrePublishQaReport(episode_dir=str(edir), passed=True),
            edir / "qa_report.json",
        )

    # F9: passing QA alone still requires recorded human video-review sign-off.
    with pytest.raises(PermissionError, match="video-review sign-off"):
        upload_episode_to_youtube(ep_dir, cfg, qa_runner=_pass_qa)

    _seed_video_review(ep_dir)

    fake_svc = _FakeYoutubeService(video_id="vid_999", fail_thumbnail=True)
    res, receipt_path = upload_episode_to_youtube(
        ep_dir,
        cfg,
        schedule=True,
        qa_runner=_pass_qa,
        credentials_loader=lambda _s, _t: object(),
        service_builder=lambda _c: fake_svc,
        now_provider=lambda tz: datetime(2026, 12, 18, 18, 45, tzinfo=tz),
    )

    assert res.video_id == "vid_999"
    assert res.privacy_status == "private"
    assert res.publish_at == "2026-12-18T19:00:00+05:30"
    assert res.thumbnail_uploaded is False
    assert any("Thumbnail upload failed" in w for w in res.warnings)
    assert receipt_path.is_file()
    assert fake_svc.inserted_bodies[0]["status"]["privacyStatus"] == "private"
    from src.run_log import RunLogDB

    with RunLogDB(tmp_path / "logs" / "run_logs.db") as db:
        rows = db.list_published_stories(episode_date="2026-12-18")
        assert len(rows) == 1
        assert rows[0]["status"] == "published"
        assert rows[0]["youtube_video_id"] == "vid_999"


def test_upload_episode_dry_run_skips_oauth_and_api_calls(
    tmp_path: Path,
) -> None:
    """Dry-run validates gates and writes receipt without calling OAuth."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_ready_episode(ep_dir, approved=True)
    _seed_video_review(ep_dir)

    res, receipt_path = upload_episode_to_youtube(
        ep_dir,
        cfg,
        schedule=False,
        dry_run=True,
        qa_runner=lambda edir, _c, **_k: (
            PrePublishQaReport(episode_dir=str(edir), passed=True),
            edir / "qa_report.json",
        ),
        credentials_loader=lambda *_a: pytest.fail("OAuth should not run"),
        service_builder=lambda *_a: pytest.fail("API should not run"),
    )
    assert res.dry_run is True
    assert res.video_id == "DRY_RUN"
    assert res.privacy_status == "private"
    assert receipt_path == ep_dir / "upload_result.dry_run.json"
    assert receipt_path.is_file()
    assert not (ep_dir / "upload_result.json").exists()


def test_upload_episode_f12_and_f13_guard_existing_receipt(
    tmp_path: Path,
) -> None:
    """Block duplicate uploads unless force=True and protect real receipt on dry-run."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_ready_episode(ep_dir, approved=True)
    _seed_video_review(ep_dir)

    def _pass_qa(edir: Path, _c: AppConfig, **_k):
        return (
            PrePublishQaReport(episode_dir=str(edir), passed=True),
            edir / "qa_report.json",
        )

    real_receipt = ep_dir / "upload_result.json"
    real_payload = json.dumps(
        {
            "run_date": "2026-12-18",
            "video_id": "real_vid_1",
            "watch_url": "https://youtu.be/real_vid_1",
            "studio_url": "https://studio.youtube.com/video/real_vid_1/edit",
            "privacy_status": "private",
            "dry_run": False,
        },
        indent=2,
    )
    real_receipt.write_text(real_payload, encoding="utf-8")

    # F13: dry-run writes to upload_result.dry_run.json and leaves real receipt intact.
    dry_res, dry_path = upload_episode_to_youtube(
        ep_dir,
        cfg,
        dry_run=True,
        qa_runner=_pass_qa,
        credentials_loader=lambda *_a: pytest.fail("OAuth should not run"),
        service_builder=lambda *_a: pytest.fail("API should not run"),
    )
    assert dry_res.dry_run is True
    assert dry_path == ep_dir / "upload_result.dry_run.json"
    assert real_receipt.read_text(encoding="utf-8") == real_payload

    # F12: real upload aborts when upload_result.json holds a real video_id.
    with pytest.raises(FileExistsError, match="real_vid_1"):
        upload_episode_to_youtube(
            ep_dir,
            cfg,
            qa_runner=lambda *_a, **_k: pytest.fail("QA should not run"),
            credentials_loader=lambda *_a: pytest.fail("OAuth should not run"),
            service_builder=lambda *_a: pytest.fail("API should not run"),
        )

    # F12: force=True overrides the guard and records a warning.
    fake_svc = _FakeYoutubeService(video_id="real_vid_2")
    res_forced, out_path = upload_episode_to_youtube(
        ep_dir,
        cfg,
        force=True,
        qa_runner=_pass_qa,
        credentials_loader=lambda _s, _t: object(),
        service_builder=lambda _c: fake_svc,
    )
    assert res_forced.video_id == "real_vid_2"
    assert out_path == real_receipt
    assert any("real_vid_1" in w for w in res_forced.warnings)


def test_upload_episode_f12_allows_legacy_dry_run_receipt_and_blocks_corrupt(
    tmp_path: Path,
) -> None:
    """Legacy DRY_RUN receipt allows real upload; corrupt receipt fails closed."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_ready_episode(ep_dir, approved=True)
    _seed_video_review(ep_dir)

    receipt = ep_dir / "upload_result.json"
    receipt.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(RuntimeError, match="could not be parsed"):
        upload_episode_to_youtube(
            ep_dir,
            cfg,
            credentials_loader=lambda *_a: pytest.fail("OAuth should not run"),
        )

    receipt.write_text(
        json.dumps(
            {
                "run_date": "2026-12-18",
                "video_id": "DRY_RUN",
                "watch_url": "https://youtu.be/DRY_RUN",
                "studio_url": "https://studio.youtube.com/video/DRY_RUN/edit",
                "privacy_status": "private",
                "dry_run": True,
            }
        ),
        encoding="utf-8",
    )
    fake_svc = _FakeYoutubeService(video_id="real_vid_3")
    res, _ = upload_episode_to_youtube(
        ep_dir,
        cfg,
        qa_runner=lambda edir, _c, **_k: (
            PrePublishQaReport(episode_dir=str(edir), passed=True),
            edir / "qa_report.json",
        ),
        credentials_loader=lambda _s, _t: object(),
        service_builder=lambda _c: fake_svc,
    )
    assert res.video_id == "real_vid_3"
