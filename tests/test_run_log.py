"""Unit tests for SQLite execution & activity log table (src/run_log.py)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from src.run_log import RunLogDB, main


def test_run_log_schema_tracking_and_summary(tmp_path: Path) -> None:
    db_path = tmp_path / "logs" / "run_logs.db"
    out_file = tmp_path / "final.mp4"
    out_file.write_bytes(b"0" * 128)

    with RunLogDB(db_path) as db:
        run_id = db.start_run(
            episode_date="2026-12-26",
            target="all",
            episode_dir=str(tmp_path),
            mode="production",
            preset="briefing_16x9",
            git_commit="511e6dd",
        )
        with db.track_action(
            category="pipeline_stage",
            action="gather",
            run_id=run_id,
            episode_date="2026-12-26",
            summary="Gather stories",
        ) as ctx:
            ctx["items_count"] = 106
            ctx["details"] = {"full_text": True}

        db.log_action(
            run_id=run_id,
            episode_date="2026-12-26",
            category="render",
            action="render",
            duration_sec=239.0,
            model_name="h264_amf",
            output_path=str(out_file),
            summary="Assembled final.mp4",
        )

        with pytest.raises(RuntimeError, match="boom"):
            with db.track_action(
                category="pipeline_stage",
                action="gather",
                run_id=run_id,
                episode_date="2026-12-26",
            ):
                raise RuntimeError("boom")

        db.finish_run(run_id, status="failed", error_message="boom")

        runs = db.recent_runs()
        assert len(runs) == 1
        assert runs[0]["status"] == "failed"
        assert runs[0]["duration_sec"] is not None

        logs = db.recent_logs(episode_date="2026-12-26")
        assert len(logs) == 3
        render_row = next(r for r in logs if r["action"] == "render")
        assert render_row["output_bytes"] == 128
        failed_row = next(r for r in logs if r["status"] == "failed")
        assert failed_row["error_type"] == "RuntimeError"
        assert failed_row["error_message"] == "boom"

        summary = {r["action"]: r for r in db.stage_summary()}
        assert summary["gather"]["total_runs"] == 2
        assert summary["gather"]["ok_runs"] == 1
        assert summary["gather"]["failed_runs"] == 1
        assert summary["render"]["avg_sec"] == 239.0


def test_run_log_status_check_constraint_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "run_logs.db"
    assert main(["--db", str(db_path), "init"]) == 0
    assert (
        main(
            [
                "--db",
                str(db_path),
                "log",
                "--category",
                "agent",
                "--action",
                "video_review",
                "--summary",
                "Reviewed 6 contact sheets",
                "--duration",
                "12.5",
                "--items",
                "6",
                "--tokens-in",
                "6720",
                "--date",
                "2026-12-26",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", str(db_path), "logs", "--action", "video_review"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["tokens_in"] == 6720
    assert rows[0]["items_count"] == 6

    conn = sqlite3.connect(str(db_path))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO activity_logs (category, action, status, started_at, "
            "created_at) VALUES ('agent', 'bad', 'invalid_status', 'now', 'now')"
        )
    conn.close()


def test_media_files_indexing_overview_and_credits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import wave

    ep = tmp_path / "output" / "2026-12-26"
    (ep / "visuals").mkdir(parents=True)
    (ep / "audio").mkdir(parents=True)
    (ep / "render").mkdir(parents=True)
    (ep / "final.mp4").write_bytes(b"mp4data" * 10)
    (ep / "thumbnail.png").write_bytes(b"png")
    (ep / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    (ep / "qa_report.json").write_text(
        json.dumps(
            {
                "strict_approved": False,
                "stream_info": {
                    "duration_sec": 509.97,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "h264",
                    "sample_rate": 44100,
                },
            }
        )
    )
    (ep / "script.json").write_text(
        json.dumps(
            {"approved": False, "beats": [{"beat_id": "beat_01", "story_id": "s1"}]}
        )
    )
    stock = tmp_path / "stock_img.jpg"
    stock.write_bytes(b"jpg")
    (ep / "visuals" / "visuals.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "beat_id": "beat_01",
                        "local_path": str(stock),
                        "provider": "wikimedia",
                        "license": "CC-BY-4.0",
                        "source_url": (
                            "https://commons.wikimedia.org/wiki/File:Example.jpg"
                        ),
                        "width": 1920,
                        "height": 1080,
                    }
                ]
            }
        )
    )
    wav_path = ep / "audio" / "beat_01.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(b"\x00\x00" * 24000)

    db_path = tmp_path / "logs" / "run_logs.db"
    with RunLogDB(db_path) as db:
        count = db.register_episode_media(ep, episode_date="2026-12-26")
        assert count >= 6
        overview = db.episode_media_overview()
        assert len(overview) == 1
        assert overview[0]["final_duration_sec"] == 509.97
        assert overview[0]["thumbnail_path"] == str((ep / "thumbnail.png").resolve())
        assert overview[0]["credit_required_count"] == 1
        wav_rows = db.list_media_files(episode_date="2026-12-26", role="beat_audio")
        assert wav_rows[0]["duration_sec"] == 1.0
        assert wav_rows[0]["sample_rate"] == 24000
        assert wav_rows[0]["story_id"] == "s1"

    assert main(["--db", str(db_path), "credits", "--date", "2026-12-26"]) == 0
    out = capsys.readouterr().out
    assert "wikimedia (CC-BY-4.0)" in out


def test_reconcile_stale_runs_and_social_indexing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ep = tmp_path / "output" / "2026-12-26"
    reel_dir = ep / "social" / "shorts" / "01_abc"
    car_dir = ep / "social" / "posts" / "01_abc"
    reel_dir.mkdir(parents=True)
    car_dir.mkdir(parents=True)
    (reel_dir / "final.mp4").write_bytes(b"mp4")
    (car_dir / "slide_01_cover.png").write_bytes(b"png")
    (ep / "social" / "social_queue.json").write_text("[]", encoding="utf-8")

    db_path = tmp_path / "logs" / "run_logs.db"
    with RunLogDB(db_path) as db:
        rid = db.start_run(
            episode_date="2026-12-26",
            target="social",
            episode_dir=str(ep),
            run_id="stale_run_1",
        )
        db._conn.execute(
            "UPDATE pipeline_runs SET started_at = ? WHERE run_id = ?",
            ("2020-01-01T00:00:00.000+00:00", rid),
        )
        db._conn.commit()
        count = db.register_episode_media(ep, episode_date="2026-12-26")
        assert count == 3
        assert db.list_media_files(episode_date="2026-12-26", role="social_reel")
        assert db.list_media_files(episode_date="2026-12-26", role="social_carousel")
        assert db.list_media_files(episode_date="2026-12-26", role="social_queue")
        assert db.reconcile_stale_runs(max_age_minutes=60) == 1
        assert db.recent_runs(1)[0]["status"] == "failed"

    assert main(["--db", str(db_path), "reconcile", "--max-age-min", "60"]) == 0
    assert "reconciled 0" in capsys.readouterr().out


def test_published_stories_recording_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ep = tmp_path / "output" / "2026-12-27"
    ep.mkdir(parents=True)
    url = "https://example.com/policy-update"
    (ep / "stories.json").write_text(
        json.dumps(
            {
                "stories": [
                    {
                        "id": "s1",
                        "url": url,
                        "title": "Sample Policy Update",
                        "source_name": "Example News",
                        "category": "india",
                        "published_at": "2026-12-27T08:00:00+00:00",
                        "summary_text": "Committee approved 42 items across 3 states.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (ep / "script.json").write_text(
        json.dumps(
            {
                "approved": True,
                "stories_used": [
                    {
                        "story_id": "s1",
                        "url": url,
                        "title": "Sample Policy Update",
                        "source_name": "Example News",
                    }
                ],
                "beats": [],
            }
        ),
        encoding="utf-8",
    )

    db_path = tmp_path / "logs" / "run_logs.db"
    with RunLogDB(db_path) as db:
        assert db.register_episode_stories(ep, episode_date="2026-12-27") == 1
        rows = db.list_published_stories(episode_date="2026-12-27")
        assert len(rows) == 1
        assert rows[0]["status"] == "approved"
        assert rows[0]["category"] == "india"
        assert rows[0]["summary_hash"] is not None
        assert "42" in json.loads(rows[0]["key_numbers_json"])

        # Re-registering as published updates status and youtube_video_id idempotently.
        db.register_episode_stories(
            ep, episode_date="2026-12-27", status="published", youtube_video_id="vid123"
        )
        rows2 = db.list_published_stories(episode_date="2026-12-27")
        assert len(rows2) == 1
        assert rows2[0]["status"] == "published"
        assert rows2[0]["youtube_video_id"] == "vid123"
        # Subsequent default re-registration must not downgrade published -> approved.
        db.register_episode_stories(ep, episode_date="2026-12-27")
        rows3 = db.list_published_stories(episode_date="2026-12-27")
        assert rows3[0]["status"] == "published"
        assert rows3[0]["youtube_video_id"] == "vid123"

    assert main(["--db", str(db_path), "stories", "--date", "2026-12-27"]) == 0
    cli_rows = json.loads(capsys.readouterr().out)
    assert len(cli_rows) == 1
    assert cli_rows[0]["url"] == url
