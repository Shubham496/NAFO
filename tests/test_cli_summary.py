"""Tests for compact [SUMMARY] stdout blocks across stage CLIs (Task 14.5)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.cli_summary import format_stage_summary
from src.gather import cli as gather_cli
from src.qa import cli as qa_cli


def test_format_stage_summary_has_compact_five_to_six_lines() -> None:
    text = format_stage_summary(
        "visuals",
        status="WARN",
        duration_sec=142.34,
        run_date="2027-01-01",
        counts={"assets": 74, "stock": 66, "cards": 8},
        warnings=2,
        artifact=Path("output/2027-01-01/visuals/visuals.json"),
        next_cmd="python -m src.pipeline render --date 2027-01-01",
    )
    lines = text.splitlines()
    assert 5 <= len(lines) <= 8
    assert lines[0] == "[SUMMARY] stage=visuals status=WARN duration=142.3s"
    assert "date: 2027-01-01" in text
    assert "assets=74 stock=66 cards=8" in text
    assert "warnings: 2" in text
    assert "next: python -m src.pipeline render --date 2027-01-01" in text


def test_gather_and_qa_cli_emit_summary_blocks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_cfg = SimpleNamespace(
        project_root=tmp_path,
        channel=SimpleNamespace(channel=SimpleNamespace(timezone="Asia/Kolkata")),
    )
    fake_bundle = SimpleNamespace(
        run_date=date(2027, 1, 1),
        cutoff_utc=datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
        stories=[SimpleNamespace(is_update=True), SimpleNamespace(is_update=False)],
    )
    monkeypatch.setattr(gather_cli, "load_config", lambda: fake_cfg)
    monkeypatch.setattr(
        gather_cli,
        "gather_news",
        lambda *_a, **_kw: (fake_bundle, tmp_path / "stories.json"),
    )
    rc = gather_cli.main(["--date", "2027-01-01"])
    assert rc == 0
    gather_out = capsys.readouterr().out
    assert "[SUMMARY] stage=gather status=OK" in gather_out
    assert "stories=2 updates=1" in gather_out

    fake_report = SimpleNamespace(
        passed=True,
        checks=[
            SimpleNamespace(passed=True, warnings=["minor note"]),
            SimpleNamespace(passed=True, warnings=[]),
        ],
    )
    monkeypatch.setattr(qa_cli, "load_config", lambda: fake_cfg)
    monkeypatch.setattr(
        qa_cli,
        "run_prepublish_qa",
        lambda *_a, **_kw: (fake_report, tmp_path / "qa_report.json"),
    )
    monkeypatch.setattr(qa_cli, "format_qa_report", lambda _r: "QA OK")
    rc_qa = qa_cli.main(["--date", "2027-01-01"])
    assert rc_qa == 0
    qa_out = capsys.readouterr().out
    assert "[SUMMARY] stage=qa status=WARN" in qa_out
    assert "checks=2 passed=2 failed=0" in qa_out
    assert "warnings: 1" in qa_out
