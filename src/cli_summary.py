"""Compact 5-8 line ``[SUMMARY]`` stdout formatter shared by stage CLIs."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional, Union


def format_stage_summary(
    stage: str,
    *,
    status: str = "OK",
    duration_sec: float,
    run_date: Optional[str] = None,
    counts: Optional[Mapping[str, Union[int, float, str]]] = None,
    warnings: int = 0,
    artifact: Optional[Union[str, Path]] = None,
    next_cmd: Optional[str] = None,
) -> str:
    """Format a uniform 5-6 line ``[SUMMARY]`` block for agent-friendly stdout."""
    lines = [f"[SUMMARY] stage={stage} status={status} duration={duration_sec:.1f}s"]
    if run_date:
        lines.append(f"  date: {run_date}")
    if counts:
        pairs = " ".join(f"{key}={val}" for key, val in counts.items())
        lines.append(f"  counts: {pairs}")
    lines.append(f"  warnings: {warnings}")
    if artifact is not None:
        lines.append(f"  artifact: {artifact}")
    if next_cmd:
        lines.append(f"  next: {next_cmd}")
    return "\n".join(lines)


def print_stage_summary(
    stage: str,
    *,
    status: str = "OK",
    duration_sec: float,
    run_date: Optional[str] = None,
    counts: Optional[Mapping[str, Union[int, float, str]]] = None,
    warnings: int = 0,
    artifact: Optional[Union[str, Path]] = None,
    next_cmd: Optional[str] = None,
) -> None:
    """Print a uniform ``[SUMMARY]`` block to stdout."""
    print(
        format_stage_summary(
            stage,
            status=status,
            duration_sec=duration_sec,
            run_date=run_date,
            counts=counts,
            warnings=warnings,
            artifact=artifact,
            next_cmd=next_cmd,
        )
    )
