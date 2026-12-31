"""Human Gate #2 video-review sign-off schema, validator, and CLI helper.

Requires both a passing ``qa_report.json`` and an explicit human sign-off
persisted to ``output/YYYY-MM-DD/video_review.json`` before exporting final
social packages, uploading to YouTube, or scheduling Meta posts.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict

from src.config_loader import load_config
from src.gather import resolve_timezone
from src.qa import PrePublishQaReport

VIDEO_REVIEW_FILENAME = "video_review.json"
QA_REPORT_FILENAME = "qa_report.json"


class VideoReviewSignOff(BaseModel):
    """Human Gate #2 sign-off stored in ``output/YYYY-MM-DD/video_review.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: Optional[date] = None
    approved: bool = False
    reviewer: str = "owner"
    reviewed_at_utc: str
    qa_passed: bool = False
    final_mp4_sha256: Optional[str] = None
    notes: Optional[str] = None


def _infer_run_date(episode_dir: Path) -> Optional[date]:
    try:
        return date.fromisoformat(episode_dir.name)
    except ValueError:
        return None


def _date_arg_hint(episode_dir: Path) -> str:
    parsed = _infer_run_date(episode_dir)
    if parsed is not None:
        return f"--date {parsed.isoformat()}"
    return f"--output-dir {episode_dir}"


def compute_file_sha256(path: Path) -> str:
    """Compute hex SHA-256 of ``path`` using 1 MiB streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_passing_qa_report(episode_dir: Path) -> PrePublishQaReport:
    """Load ``qa_report.json`` and verify it exists, parses, and passed."""
    qa_path = episode_dir / QA_REPORT_FILENAME
    hint = _date_arg_hint(episode_dir)
    if not qa_path.is_file():
        raise PermissionError(
            f"Missing passing {QA_REPORT_FILENAME} at {qa_path}. "
            f"Run: python -m src.qa {hint}"
        )
    try:
        report = PrePublishQaReport.model_validate_json(
            qa_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        raise PermissionError(
            f"Invalid {QA_REPORT_FILENAME} at {qa_path}: {exc}. "
            f"Re-run: python -m src.qa {hint}"
        ) from exc
    if not report.passed:
        sample = "; ".join(report.errors[:3]) or "see qa_report.json"
        raise PermissionError(f"Pre-publish QA has not passed ({qa_path}): {sample}")
    return report


def require_video_review_signoff(
    episode_dir: Path,
    *,
    require_qa_report: bool = True,
) -> VideoReviewSignOff:
    """Enforce passing ``qa_report.json`` and approved ``video_review.json``."""
    if require_qa_report:
        require_passing_qa_report(episode_dir)

    review_path = episode_dir / VIDEO_REVIEW_FILENAME
    hint = _date_arg_hint(episode_dir)
    if not review_path.is_file():
        raise PermissionError(
            f"Missing human video-review sign-off at {review_path}. "
            f"Inspect final.mp4/contact sheets and record approval with: "
            f"python -m src.video_review {hint} --approve"
        )
    try:
        signoff = VideoReviewSignOff.model_validate_json(
            review_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        raise PermissionError(
            f"Invalid {VIDEO_REVIEW_FILENAME} at {review_path}: {exc}. "
            f"Re-record with: python -m src.video_review {hint} --approve"
        ) from exc
    if not signoff.approved:
        raise PermissionError(
            f"Video review sign-off at {review_path} is not approved "
            f"(approved=False). Re-approve with: "
            f"python -m src.video_review {hint} --approve"
        )
    final_mp4 = episode_dir / "final.mp4"
    if signoff.final_mp4_sha256 and final_mp4.is_file():
        current_sha = compute_file_sha256(final_mp4)
        if current_sha != signoff.final_mp4_sha256:
            raise PermissionError(
                f"final.mp4 changed after video review sign-off ({review_path}). "
                f"Re-review and re-approve with: "
                f"python -m src.video_review {hint} --approve"
            )
    return signoff


def record_video_review(
    episode_dir: Path,
    *,
    approve: bool = True,
    reviewer: str = "owner",
    notes: Optional[str] = None,
    require_qa: bool = True,
) -> tuple[VideoReviewSignOff, Path]:
    """Write ``video_review.json`` after optional passing-QA verification."""
    qa_passed = False
    if approve and require_qa:
        require_passing_qa_report(episode_dir)
        qa_passed = True
    else:
        qa_path = episode_dir / QA_REPORT_FILENAME
        if qa_path.is_file():
            try:
                qa_passed = PrePublishQaReport.model_validate_json(
                    qa_path.read_text(encoding="utf-8")
                ).passed
            except Exception:
                qa_passed = False

    final_mp4 = episode_dir / "final.mp4"
    mp4_sha = compute_file_sha256(final_mp4) if final_mp4.is_file() else None
    signoff = VideoReviewSignOff(
        run_date=_infer_run_date(episode_dir),
        approved=approve,
        reviewer=reviewer.strip() or "owner",
        reviewed_at_utc=datetime.now(timezone.utc).isoformat(),
        qa_passed=qa_passed,
        final_mp4_sha256=mp4_sha,
        notes=notes.strip() if notes and notes.strip() else None,
    )
    episode_dir.mkdir(parents=True, exist_ok=True)
    out_path = episode_dir / VIDEO_REVIEW_FILENAME
    out_path.write_text(signoff.model_dump_json(indent=2), encoding="utf-8")
    return signoff, out_path


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI parser for ``python -m src.video_review``."""
    parser = argparse.ArgumentParser(
        description="Record or verify Human Gate #2 video-review sign-off."
    )
    parser.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    parser.add_argument("--output-dir", default=None, help="Explicit episode dir")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approve", action="store_true", help="Approve video review")
    mode.add_argument("--reject", action="store_true", help="Reject video review")
    mode.add_argument("--check", action="store_true", help="Verify QA + sign-off")
    parser.add_argument("--reviewer", default="owner", help="Reviewer name/handle")
    parser.add_argument("--notes", default=None, help="Optional review notes")
    parser.add_argument(
        "--skip-qa-check",
        action="store_true",
        help="Skip qa_report.json check when recording sign-off (dev testing only)",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for recording or verifying video-review sign-off."""
    args = build_arg_parser().parse_args(argv)
    cfg = load_config()
    if args.output_dir:
        episode_dir = Path(args.output_dir)
    else:
        run_dt = (
            date.fromisoformat(args.date)
            if args.date
            else datetime.now(resolve_timezone(cfg.channel.channel.timezone)).date()
        )
        episode_dir = cfg.project_root / "output" / run_dt.isoformat()

    if args.check:
        signoff = require_video_review_signoff(episode_dir)
        print(
            f"[video-review] OK approved={signoff.approved} "
            f"reviewer={signoff.reviewer} at={signoff.reviewed_at_utc}"
        )
        return 0

    signoff, out_path = record_video_review(
        episode_dir,
        approve=bool(args.approve),
        reviewer=args.reviewer,
        notes=args.notes,
        require_qa=not args.skip_qa_check,
    )
    print(
        f"[video-review] saved approved={signoff.approved} "
        f"qa_passed={signoff.qa_passed} -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
