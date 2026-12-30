"""Unit tests for Human Gate #2 video-review sign-off (Task 11.7 / F9)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.qa import PrePublishQaReport
from src.video_review import (
    main as video_review_main,
    record_video_review,
    require_passing_qa_report,
    require_video_review_signoff,
)


def _write_qa(ep_dir: Path, *, passed: bool, errors: list[str] | None = None) -> Path:
    ep_dir.mkdir(parents=True, exist_ok=True)
    report = PrePublishQaReport(
        run_date=date(2026, 12, 30),
        episode_dir=str(ep_dir),
        passed=passed,
        errors=list(errors or []),
    )
    qa_path = ep_dir / "qa_report.json"
    qa_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return qa_path


def test_require_passing_qa_report_blocks_missing_invalid_and_failed(
    tmp_path: Path,
) -> None:
    """Missing, corrupt, or failed qa_report.json raises PermissionError."""
    ep_dir = tmp_path / "output" / "2026-12-30"
    ep_dir.mkdir(parents=True)

    with pytest.raises(PermissionError, match="Missing passing qa_report.json"):
        require_passing_qa_report(ep_dir)

    (ep_dir / "qa_report.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(PermissionError, match="Invalid qa_report.json"):
        require_passing_qa_report(ep_dir)

    _write_qa(ep_dir, passed=False, errors=["bad loudness"])
    with pytest.raises(PermissionError, match="bad loudness"):
        require_passing_qa_report(ep_dir)

    _write_qa(ep_dir, passed=True)
    assert require_passing_qa_report(ep_dir).passed is True


def test_record_and_require_video_review_binds_final_mp4_hash(tmp_path: Path) -> None:
    """Sign-off requires passing QA and invalidates if final.mp4 changes."""
    ep_dir = tmp_path / "output" / "2026-12-30"
    ep_dir.mkdir(parents=True)
    final_mp4 = ep_dir / "final.mp4"
    final_mp4.write_bytes(b"render-v1")

    with pytest.raises(PermissionError, match="Missing passing qa_report.json"):
        record_video_review(ep_dir, approve=True)

    _write_qa(ep_dir, passed=True)
    with pytest.raises(PermissionError, match="Missing human video-review sign-off"):
        require_video_review_signoff(ep_dir)

    signoff, out_path = record_video_review(
        ep_dir, approve=False, reviewer="qa", notes="Audio pop on beat 3"
    )
    assert out_path == ep_dir / "video_review.json"
    assert signoff.approved is False
    with pytest.raises(PermissionError, match="not approved"):
        require_video_review_signoff(ep_dir)

    record_video_review(ep_dir, approve=True, reviewer="owner")
    verified = require_video_review_signoff(ep_dir)
    assert verified.approved is True
    assert verified.qa_passed is True
    assert verified.final_mp4_sha256 is not None

    # Re-rendering final.mp4 must invalidate the previous sign-off.
    final_mp4.write_bytes(b"render-v2")
    with pytest.raises(PermissionError, match="final.mp4 changed"):
        require_video_review_signoff(ep_dir)


def test_video_review_cli_approve_and_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CLI records approval and verifies it cleanly."""
    ep_dir = tmp_path / "output" / "2026-12-30"
    _write_qa(ep_dir, passed=True)
    (ep_dir / "final.mp4").write_bytes(b"video-bytes")
    monkeypatch.setattr(
        "src.video_review.load_config",
        lambda: SimpleNamespace(
            project_root=tmp_path,
            channel=SimpleNamespace(channel=SimpleNamespace(timezone="Asia/Kolkata")),
        ),
    )
    assert (
        video_review_main(["--date", "2026-12-30", "--approve", "--reviewer", "owner"])
        == 0
    )
    assert video_review_main(["--date", "2026-12-30", "--check"]) == 0
