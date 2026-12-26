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
