"""Preflight health checker for ``python -m src.pipeline doctor``.

Inspects API keys (without printing secret values), optional live provider
reachability, Meta Graph API token quota, stale ``logs/run_logs.db`` running
rows, ``output/`` disk usage, and ``output/YYYY-MM-DD/run.json`` resume state.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig
from src.run_log.schema import DEFAULT_LOG_DB_REL
from src.run_state import RUN_STATE_FILENAME, load_run_state
from src.schemas import EpisodeScript

Status = Literal["ok", "warn", "error", "info"]
_STALE_RUN_MINUTES = 120
_DISK_WARN_MB = 2048.0


class DoctorCheck(BaseModel):
    """One named preflight health check result."""

    model_config = ConfigDict(extra="forbid")

    name: str
    status: Status
    detail: str
    hint: str = ""


class DoctorReport(BaseModel):
    """Aggregated preflight health report."""

    model_config = ConfigDict(extra="forbid")

    episode_date: str
    offline: bool = False
    checks: list[DoctorCheck] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(c.status == "error" for c in self.checks)

    @property
    def summary_counts(self) -> dict[str, int]:
        counts = {"ok": 0, "warn": 0, "error": 0, "info": 0}
        for check in self.checks:
            counts[check.status] += 1
        return counts


def _check_keys(cfg: AppConfig) -> list[DoctorCheck]:
    env = cfg.env
    checks: list[DoctorCheck] = []
    if env.get_secret("GEMINI_API_KEY"):
        checks.append(DoctorCheck(name="key:GEMINI_API_KEY", status="ok", detail="set"))
    else:
        checks.append(
            DoctorCheck(
                name="key:GEMINI_API_KEY",
                status="error",
                detail="missing or placeholder",
                hint="Set GEMINI_API_KEY in .env",
            )
        )

    has_unsplash = bool(env.get_secret("UNSPLASH_ACCESS_KEY"))
    has_pixabay = bool(env.get_secret("PIXABAY_API_KEY"))
    has_pexels = bool(env.get_secret("PEXELS_API_KEY"))
    has_openverse = bool(env.get_secret("OPENVERSE_API_TOKEN"))
    low_prio = set(getattr(cfg.channel.visuals, "low_priority_providers", ()) or ())

    stock_summary = (
        f"unsplash={'set' if has_unsplash else 'missing'}, "
        f"pixabay={'set' if has_pixabay else 'missing'}, "
        f"pexels={'set' if has_pexels else 'missing'}"
        f"{' (low_priority)' if 'pexels' in low_prio else ''}, "
        f"openverse={'set' if has_openverse else 'anon'}"
    )
    if has_unsplash or has_pixabay:
        checks.append(
            DoctorCheck(name="keys:stock_apis", status="ok", detail=stock_summary)
        )
    else:
        checks.append(
            DoctorCheck(
                name="keys:stock_apis",
                status="warn",
                detail=stock_summary,
                hint="Configure UNSPLASH_ACCESS_KEY or PIXABAY_API_KEY in .env",
            )
        )

    yt_path = getattr(env, "YOUTUBE_CLIENT_SECRETS_PATH", None)
    if yt_path:
        exists = Path(yt_path).is_file()
        checks.append(
            DoctorCheck(
                name="key:YOUTUBE_OAUTH",
                status="ok" if exists else "warn",
                detail=f"secrets_file={'found' if exists else 'missing'}",
                hint="" if exists else "Check YOUTUBE_CLIENT_SECRETS_PATH in .env",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="key:YOUTUBE_OAUTH",
                status="info",
                detail="not configured",
            )
        )

    has_meta = bool(
        env.get_secret("META_PAGE_ACCESS_TOKEN")
        and getattr(env, "META_IG_USER_ID", None)
    )
    checks.append(
        DoctorCheck(
            name="key:META_IG",
            status="ok" if has_meta else "info",
            detail="configured" if has_meta else "not configured",
        )
    )
    return checks


def _probe_url(
    client: httpx.Client,
    name: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, str]] = None,
    degraded_status: Status = "warn",
    hint: str = "",
) -> DoctorCheck:
    try:
        resp = client.get(url, headers=headers, params=params)
    except httpx.HTTPError as exc:
        return DoctorCheck(
            name=name,
            status=degraded_status,
            detail=f"unreachable ({type(exc).__name__})",
            hint=hint,
        )
    if 200 <= resp.status_code < 300:
        return DoctorCheck(name=name, status="ok", detail=f"HTTP {resp.status_code}")
    return DoctorCheck(
        name=name,
        status=degraded_status,
        detail=f"HTTP {resp.status_code}",
        hint=hint,
    )


def _check_providers(cfg: AppConfig, client: httpx.Client) -> list[DoctorCheck]:
    env = cfg.env
    checks: list[DoctorCheck] = []
    low_prio = set(getattr(cfg.channel.visuals, "low_priority_providers", ()) or ())

    unsplash_key = env.get_secret("UNSPLASH_ACCESS_KEY")
    if unsplash_key:
        checks.append(
            _probe_url(
                client,
                "probe:unsplash",
                "https://api.unsplash.com/search/photos",
                headers={"Authorization": f"Client-ID {unsplash_key}"},
                params={"query": "india", "per_page": "1"},
                degraded_status="warn",
                hint="Check UNSPLASH_ACCESS_KEY or rate limit",
            )
        )

    pixabay_key = env.get_secret("PIXABAY_API_KEY")
    if pixabay_key:
        checks.append(
            _probe_url(
                client,
                "probe:pixabay",
                "https://pixabay.com/api/",
                params={"key": pixabay_key, "q": "india", "per_page": "3"},
                degraded_status="warn",
                hint="Check PIXABAY_API_KEY or rate limit",
            )
        )

    pexels_key = env.get_secret("PEXELS_API_KEY")
    if pexels_key and "pexels" not in low_prio:
        checks.append(
            _probe_url(
                client,
                "probe:pexels",
                "https://api.pexels.com/v1/search",
                headers={"Authorization": pexels_key},
                params={"query": "india", "per_page": "1"},
                degraded_status="warn",
                hint="Regenerate PEXELS_API_KEY or add to low_priority_providers",
            )
        )

    meta_token = env.get_secret("META_PAGE_ACCESS_TOKEN")
    ig_user_id = getattr(env, "META_IG_USER_ID", None)
    if meta_token and ig_user_id:
        ver = getattr(env, "META_GRAPH_API_VERSION", "v22.0") or "v22.0"
        url = f"https://graph.facebook.com/{ver}/{ig_user_id}/content_publishing_limit"
        try:
            resp = client.get(
                url,
                params={"fields": "quota_usage,config", "access_token": meta_token},
            )
            if 200 <= resp.status_code < 300:
                body = resp.json()
                data = body.get("data") if isinstance(body, dict) else None
                item = data[0] if isinstance(data, list) and data else {}
                usage = item.get("quota_usage", "?")
                total = (item.get("config") or {}).get("quota_total", "?")
                checks.append(
                    DoctorCheck(
                        name="probe:meta_ig",
                        status="ok",
                        detail=f"HTTP 200 (quota {usage}/{total})",
                    )
                )
            else:
                snippet = (resp.text or "")[:180].replace(meta_token, "***")
                checks.append(
                    DoctorCheck(
                        name="probe:meta_ig",
                        status="warn",
                        detail=f"HTTP {resp.status_code}: {snippet}",
                        hint="Inspect Meta token or account status",
                    )
                )
        except (httpx.HTTPError, ValueError) as exc:
            checks.append(
                DoctorCheck(
                    name="probe:meta_ig",
                    status="warn",
                    detail=f"unreachable ({type(exc).__name__})",
                    hint="Check network or META_PAGE_ACCESS_TOKEN",
                )
            )
    return checks


def _check_run_logs(project_root: Path) -> DoctorCheck:
    db_path = project_root / DEFAULT_LOG_DB_REL
    if not db_path.is_file():
        return DoctorCheck(
            name="db:run_logs",
            status="info",
            detail="logs/run_logs.db not created yet",
        )
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT run_id, started_at FROM pipeline_runs "
                "WHERE status = 'running'"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return DoctorCheck(
            name="db:run_logs",
            status="warn",
            detail=f"could not inspect run_logs.db ({exc})",
        )

    now = datetime.now(timezone.utc)
    stale = 0
    for row in rows:
        try:
            started = datetime.fromisoformat(str(row["started_at"]))
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if (now - started).total_seconds() >= _STALE_RUN_MINUTES * 60:
                stale += 1
        except ValueError:
            stale += 1
    if stale:
        return DoctorCheck(
            name="db:run_logs",
            status="warn",
            detail=f"{stale} stale 'running' row(s) (total running={len(rows)})",
            hint="Run: python -m src.run_log reconcile",
        )
    if rows:
        return DoctorCheck(
            name="db:run_logs",
            status="info",
            detail=f"{len(rows)} active 'running' row(s), 0 stale",
        )
    return DoctorCheck(name="db:run_logs", status="ok", detail="0 stale running rows")


def _check_output_disk(project_root: Path) -> DoctorCheck:
    out_root = project_root / "output"
    if not out_root.is_dir():
        return DoctorCheck(name="disk:output", status="info", detail="output/ absent")
    dated_dirs = 0
    total_bytes = 0
    for child in out_root.iterdir():
        if child.is_dir() and len(child.name) == 10 and child.name[4] == "-":
            dated_dirs += 1
        if child.is_dir():
            for fp in child.rglob("*"):
                if fp.is_file():
                    try:
                        total_bytes += fp.stat().st_size
                    except OSError:
                        continue
    total_mb = total_bytes / (1024.0 * 1024.0)
    status: Status = "warn" if total_mb >= _DISK_WARN_MB else "ok"
    hint = (
        "Run: python -m src.pipeline cleanup --keep-days 14" if status == "warn" else ""
    )
    return DoctorCheck(
        name="disk:output",
        status=status,
        detail=f"{total_mb:.1f} MB across {dated_dirs} dated episode dir(s)",
        hint=hint,
    )


def _check_episode_state(project_root: Path, run_date: date) -> DoctorCheck:
    ep_dir = project_root / "output" / run_date.isoformat()
    if not ep_dir.is_dir():
        return DoctorCheck(
            name="episode:state",
            status="info",
            detail=f"no output dir for {run_date.isoformat()} yet",
        )
    parts: list[str] = []
    status: Status = "ok"
    run_json = ep_dir / RUN_STATE_FILENAME
    if run_json.is_file():
        try:
            state = load_run_state(ep_dir)
            if state is not None:
                done = [k for k, v in state.stages.items() if v.status == "done"]
                failed = [k for k, v in state.stages.items() if v.status == "failed"]
                parts.append(f"done={','.join(done) or '-'}")
                if failed:
                    status = "warn"
                    parts.append(f"failed={','.join(failed)}")
        except (OSError, ValueError) as exc:
            status = "warn"
            parts.append(f"run.json invalid ({exc})")
    else:
        parts.append("run.json=missing")

    script_path = ep_dir / "script.json"
    if script_path.is_file():
        try:
            script = EpisodeScript.model_validate_json(
                script_path.read_text(encoding="utf-8")
            )
            parts.append(f"script_approved={script.approved}")
        except (OSError, ValueError):
            status = "warn"
            parts.append("script.json invalid")

    hint = (
        f"Resume with: python -m src.pipeline all --resume-from auto "
        f"--date {run_date.isoformat()}"
        if status == "warn"
        else ""
    )
    return DoctorCheck(
        name="episode:state",
        status=status,
        detail=f"{run_date.isoformat()}: " + "; ".join(parts),
        hint=hint,
    )


def run_doctor(
    cfg: AppConfig,
    *,
    run_date: date,
    offline: bool = False,
    http_client: Optional[httpx.Client] = None,
    timeout_sec: float = 8.0,
) -> DoctorReport:
    """Execute preflight checks without mutating files or printing secrets."""
    checks = _check_keys(cfg)
    if not offline:
        if http_client is not None:
            checks.extend(_check_providers(cfg, http_client))
        else:
            with httpx.Client(timeout=timeout_sec) as client:
                checks.extend(_check_providers(cfg, client))
    checks.append(_check_run_logs(cfg.project_root))
    checks.append(_check_output_disk(cfg.project_root))
    checks.append(_check_episode_state(cfg.project_root, run_date))
    return DoctorReport(
        episode_date=run_date.isoformat(), offline=offline, checks=checks
    )


def format_doctor_report(report: DoctorReport) -> str:
    """Format a compact plain-text preflight summary."""
    counts = report.summary_counts
    mode_lbl = "offline" if report.offline else "online"
    lines = [
        f"[doctor] date={report.episode_date} mode={mode_lbl} "
        f"ok={counts['ok']} warn={counts['warn']} error={counts['error']}"
    ]
    for chk in report.checks:
        tag = chk.status.upper().ljust(5)
        line = f"  [{tag}] {chk.name}: {chk.detail}"
        if chk.hint:
            line += f" -> {chk.hint}"
        lines.append(line)
    return "\n".join(lines)


def doctor_report_json(report: DoctorReport) -> str:
    """Serialize ``DoctorReport`` as formatted JSON."""
    payload: dict[str, Any] = report.model_dump()
    payload["ok"] = report.ok
    payload["summary_counts"] = report.summary_counts
    return json.dumps(payload, indent=2, ensure_ascii=False)
