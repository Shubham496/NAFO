"""Unit tests for Task 14.3: ``python -m src.pipeline doctor``."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from src.config_loader import AppConfig, load_config
from src.doctor import format_doctor_report, run_doctor
from src.pipeline import main as pipeline_main
from src.run_log import DEFAULT_LOG_DB_REL, RunLogDB
from src.run_state import ensure_run_state, mark_stage_done, save_run_state


def _cfg(
    tmp_path: Path,
    *,
    env_text: str = (
        "GEMINI_API_KEY=gem-test-123\n"
        "UNSPLASH_ACCESS_KEY=uns-test-456\n"
        "PIXABAY_API_KEY=pix-test-789\n"
        "META_IG_USER_ID=17841400\n"
        "META_PAGE_ACCESS_TOKEN=super-secret-meta-token\n"
    ),
) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text(env_text, encoding="utf-8")
    return load_config(env_file=env_file).model_copy(update={"project_root": tmp_path})


def test_doctor_online_probes_and_secret_redaction(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)

    def _handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.unsplash.com":
            return httpx.Response(200, json={"results": []})
        if host == "pixabay.com":
            return httpx.Response(200, json={"hits": []})
        if host == "graph.facebook.com":
            return httpx.Response(
                400,
                text=(
                    '{"error":{"message":"Invalid token '
                    'super-secret-meta-token","code":190}}'
                ),
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        report = run_doctor(cfg, run_date=date(2027, 1, 1), http_client=client)

    assert report.ok is True
    by_name = {c.name: c for c in report.checks}
    assert by_name["probe:unsplash"].status == "ok"
    assert by_name["probe:pixabay"].status == "ok"
    assert by_name["probe:meta_ig"].status == "warn"
    assert "super-secret-meta-token" not in by_name["probe:meta_ig"].detail
    assert "***" in by_name["probe:meta_ig"].detail
    rendered = format_doctor_report(report)
    assert "gem-test-123" not in rendered
    assert "super-secret-meta-token" not in rendered


def test_doctor_detects_missing_gemini_stale_db_and_resume_state(
    tmp_path: Path,
) -> None:
    cfg = _cfg(tmp_path, env_text="PIXABAY_API_KEY=\n")
    db_path = tmp_path / DEFAULT_LOG_DB_REL
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()
    with RunLogDB(db_path) as run_log:
        run_log._conn.execute(
            """
            INSERT INTO pipeline_runs (
                run_id, episode_date, target, episode_dir, status, started_at
            ) VALUES (?, ?, ?, ?, 'running', ?)
            """,
            ("stale_1", "2027-01-01", "all", str(tmp_path), old_ts),
        )
        run_log._conn.commit()

    ep_dir = tmp_path / "output" / "2027-01-01"
    ep_dir.mkdir(parents=True, exist_ok=True)
    state = ensure_run_state(ep_dir, date(2027, 1, 1), cfg)
    mark_stage_done(
        state,
        "gather",
        started_at=old_ts,
        finished_at=old_ts,
        artifacts={"stories": str(ep_dir / "stories.json")},
        input_hashes={},
    )
    save_run_state(ep_dir, state)

    report = run_doctor(cfg, run_date=date(2027, 1, 1), offline=True)
    assert report.ok is False
    by_name = {c.name: c for c in report.checks}
    assert by_name["key:GEMINI_API_KEY"].status == "error"
    assert by_name["keys:stock_apis"].status == "warn"
    assert by_name["db:run_logs"].status == "warn"
    assert "1 stale" in by_name["db:run_logs"].detail
    assert "done=gather" in by_name["episode:state"].detail


def test_pipeline_cli_doctor_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _cfg(tmp_path)
    import src.pipeline as pipeline_pkg

    monkeypatch.setattr(pipeline_pkg, "load_config", lambda: cfg)
    rc = pipeline_main(["doctor", "--date", "2027-01-01", "--offline", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["offline"] is True
    assert payload["episode_date"] == "2027-01-01"
