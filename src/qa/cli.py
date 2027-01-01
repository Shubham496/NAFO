"""Pre-publish QA report runner, formatter, and CLI entrypoint."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.qa.content import check_duration_sanity, check_source_citations
from src.qa.image_gaps import check_image_gaps
from src.qa.media import check_loudness_range, check_stream_integrity
from src.qa.models import LoudnessFn, PrePublishQaReport, StreamProbeFn
from src.schemas import StylePreset


def run_prepublish_qa(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    allow_unapproved: bool = False,
    allow_english: bool = False,
    verify_decode: bool = True,
    preset_override: Optional[StylePreset] = None,
    write_report: bool = True,
    stream_probe_fn: Optional[StreamProbeFn] = None,
    loudness_fn: Optional[LoudnessFn] = None,
) -> tuple[PrePublishQaReport, Path]:
    """Run all automated pre-publish QA checks and save ``qa_report.json``."""
    stream_res, stream_info = check_stream_integrity(
        episode_dir,
        cfg,
        preset_override=preset_override,
        verify_decode=verify_decode,
        stream_probe_fn=stream_probe_fn,
    )
    loudness_res, loudness = check_loudness_range(
        episode_dir / "final.mp4",
        cfg,
        loudness_fn=loudness_fn,
    )
    duration_res = check_duration_sanity(
        episode_dir,
        cfg,
        stream_info=stream_info,
        allow_english=allow_english,
    )
    citation_res = check_source_citations(
        episode_dir,
        allow_unapproved=allow_unapproved,
        max_stories=cfg.channel.channel.stories_per_episode,
    )
    gap_res = check_image_gaps(episode_dir, cfg)

    checks = [stream_res, loudness_res, duration_res, citation_res, gap_res]
    all_errors = [err for chk in checks for err in chk.errors]
    all_warnings = [warn for chk in checks for warn in chk.warnings]

    parsed_date: Optional[date] = None
    try:
        parsed_date = date.fromisoformat(episode_dir.name)
    except ValueError:
        # Handle nested preset directories such as output/YYYY-MM-DD/instagram/.
        if episode_dir.parent.name not in {"", "output"}:
            try:
                parsed_date = date.fromisoformat(episode_dir.parent.name)
            except ValueError:
                parsed_date = None

    report = PrePublishQaReport(
        run_date=parsed_date,
        episode_dir=str(episode_dir),
        passed=all(chk.passed for chk in checks),
        strict_approved=not allow_unapproved,
        checks=checks,
        errors=all_errors,
        warnings=all_warnings,
        stream_info=stream_info,
        loudness=loudness,
    )

    report_path = episode_dir / "qa_report.json"
    if write_report:
        episode_dir.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report, report_path


def format_qa_report(report: PrePublishQaReport) -> str:
    """Format a human-readable summary of pre-publish QA results."""
    status = "PASS" if report.passed else "FAIL"
    lines = [f"=== PRE-PUBLISH QA ({status}): {report.episode_dir} ==="]
    for chk in report.checks:
        tag = "PASS" if chk.passed else "FAIL"
        lines.append(f"  [{tag}] {chk.name}")
        for err in chk.errors:
            lines.append(f"    ERROR: {err}")
        for warn in chk.warnings:
            lines.append(f"    WARN : {warn}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for ``python -m src.qa``."""
    parser = argparse.ArgumentParser(
        description="Stage 6 (Task 6.2): Automated pre-publish QA checker"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional explicit episode directory",
    )
    parser.add_argument(
        "--preset",
        choices=("briefing_16x9", "mews_9x16"),
        default=None,
        help="Optional video preset override",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Downgrade approved=False from error to warning (dev testing only)",
    )
    parser.add_argument(
        "--allow-english",
        action="store_true",
        help="Allow non-Hindi audio when owner explicitly overrode it",
    )
    parser.add_argument(
        "--skip-decode",
        action="store_true",
        help="Skip full MP4 packet decode pass for faster checks",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for standalone pre-publish QA verification."""
    args = build_arg_parser().parse_args(argv)
    cfg = load_config()
    if args.date:
        run_dt = date.fromisoformat(args.date)
    else:
        run_dt = datetime.now(resolve_timezone(cfg.channel.channel.timezone)).date()
    episode_dir = (
        Path(args.output_dir)
        if args.output_dir
        else cfg.project_root / "output" / run_dt.isoformat()
    )
    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    report, report_path = run_prepublish_qa(
        episode_dir,
        cfg,
        allow_unapproved=args.allow_unapproved,
        allow_english=args.allow_english,
        verify_decode=not args.skip_decode,
        preset_override=args.preset,  # type: ignore[arg-type]
    )
    elapsed = time.monotonic() - t0
    print(format_qa_report(report))
    print(f"[qa] report -> {report_path}")
    iso = run_dt.isoformat()
    warn_count = sum(len(c.warnings) for c in report.checks)
    fail_count = sum(1 for c in report.checks if not c.passed)
    print_stage_summary(
        "qa",
        status="FAIL" if not report.passed else ("WARN" if warn_count else "OK"),
        duration_sec=elapsed,
        run_date=iso,
        counts={
            "checks": len(report.checks),
            "passed": len(report.checks) - fail_count,
            "failed": fail_count,
        },
        warnings=warn_count,
        artifact=report_path,
        next_cmd=(
            f"python -m src.review_pack --date {iso}"
            if report.passed
            else f"python -m src.patch_helper episode digest --date {iso} --stage qa"
        ),
    )
    return 0 if report.passed else 1
