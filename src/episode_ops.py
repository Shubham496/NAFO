"""Compact episode digest, audio anomaly scan, and atomic visual-swap helpers.

Keeps daily production agents from reading massive raw JSON files (e.g. 408 KB
``stories.json`` or 83 KB ``script.json``) or hand-editing ``visuals.json``.
"""

from __future__ import annotations

import json
import os
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from src.assembler.captions import build_beat_slots, group_slots_into_chapters
from src.cards import render_beat_card
from src.config_loader import AppConfig
from src.qa import PrePublishQaReport, check_image_gaps
from src.run_state import load_run_state
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    VisualAsset,
    VisualsManifest,
)
from src.stock_catalog import StockCatalog
from src.tts import TtsTimingsReport

DigestStage = Literal["gather", "script", "visuals", "qa", "all"]


def _write_json_atomic(path: Path, payload: str) -> None:
    """Atomically write JSON via sibling temp file + ``os.replace``."""
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)


def _domain_of(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _parse_provider_key(provider_key: str) -> tuple[str, str]:
    cleaned = provider_key.strip()
    provider, sep, asset_id = cleaned.partition("_")
    if not sep or not provider or not asset_id:
        raise ValueError(
            f"Invalid provider key {provider_key!r}; expected '<provider>_<asset_id>'"
        )
    return provider, asset_id


def _load_durations(
    episode_dir: Path,
) -> tuple[dict[str, float], str, Optional[float]]:
    """Return ``(duration_by_beat, timing_source, total_sec)``."""
    timings_path = episode_dir / "audio" / "timings.json"
    if timings_path.is_file():
        report = TtsTimingsReport.model_validate_json(
            timings_path.read_text(encoding="utf-8")
        )
        return (
            {b.beat_id: b.duration_sec for b in report.beats},
            "timings.json",
            report.total_duration_sec,
        )
    manifest_path = episode_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = EpisodeManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
        return (
            {b.beat_id: b.duration_sec for b in manifest.beats},
            "manifest.json",
            manifest.total_duration_sec,
        )
    return {}, "none", None


def find_audio_anomalies(
    episode_dir: Path,
    *,
    low_ratio: float = 0.66,
    high_ratio: float = 1.65,
    min_chars: int = 25,
    long_hold_sec: float = 5.5,
) -> dict[str, Any]:
    """Flag CPS outliers (possible repeats/cuts) and long beat holds."""
    script_path = episode_dir / "script.json"
    if not script_path.is_file():
        raise FileNotFoundError(f"Missing script.json: {script_path}")
    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    durations, source, total_sec = _load_durations(episode_dir)
    if not durations:
        return {
            "timing_source": source,
            "total_duration_sec": None,
            "median_cps": None,
            "cps_outliers": [],
            "long_holds": [],
        }

    rows: list[dict[str, Any]] = []
    cps_samples: list[float] = []
    for beat in script.beats:
        dur = durations.get(beat.beat_id)
        if dur is None or dur <= 0.0:
            continue
        text = (beat.tts_text or beat.narration).strip()
        chars = len(text)
        cps = chars / dur
        if chars >= min_chars:
            cps_samples.append(cps)
        rows.append(
            {
                "beat_id": beat.beat_id,
                "story_id": beat.story_id,
                "duration_sec": round(dur, 2),
                "chars": chars,
                "cps": round(cps, 2),
                "audio_path": str(episode_dir / "audio" / f"{beat.beat_id}.wav"),
            }
        )

    median_cps = statistics.median(cps_samples) if cps_samples else 0.0
    cps_outliers: list[dict[str, Any]] = []
    long_holds: list[dict[str, Any]] = []
    for row in rows:
        if median_cps > 0.0 and row["chars"] >= min_chars:
            ratio = row["cps"] / median_cps
            if ratio < low_ratio or ratio > high_ratio:
                kind = "slow_or_repeat" if ratio < low_ratio else "fast_or_cut"
                cps_outliers.append({**row, "ratio": round(ratio, 2), "kind": kind})
        if row["duration_sec"] > long_hold_sec:
            long_holds.append(row)

    return {
        "timing_source": source,
        "total_duration_sec": round(total_sec, 2) if total_sec is not None else None,
        "median_cps": round(median_cps, 2) if median_cps > 0.0 else None,
        "cps_outliers": cps_outliers,
        "long_holds": long_holds,
    }


def _find_beat_chapter_id(
    episode_dir: Path,
    script: EpisodeScript,
    beat_id: str,
    cfg: AppConfig,
) -> Optional[str]:
    """Return ``ch_XX`` matching renderer chapter grouping when timings exist."""
    durations, _, total_sec = _load_durations(episode_dir)
    visuals_path = episode_dir / "visuals" / "visuals.json"
    if not durations or not visuals_path.is_file():
        return None
    vis = VisualsManifest.model_validate_json(visuals_path.read_text(encoding="utf-8"))
    asset_by_id = {a.beat_id: a for a in vis.assets}
    timings = [
        BeatTiming(
            beat_id=b.beat_id,
            audio_path=str(episode_dir / "audio" / f"{b.beat_id}.wav"),
            duration_sec=durations[b.beat_id],
            visual_asset=asset_by_id[b.beat_id],
        )
        for b in script.beats
        if b.beat_id in durations and b.beat_id in asset_by_id
    ]
    if not timings:
        return None
    manifest = EpisodeManifest(
        run_date=script.run_date,
        style_preset=script.style_preset,
        language_mode=script.language_mode,
        total_duration_sec=max(total_sec or 0.0, sum(t.duration_sec for t in timings)),
        beats=timings,
    )
    chapters = group_slots_into_chapters(build_beat_slots(script, manifest, cfg))
    for idx, ch_slots in enumerate(chapters):
        if any(s.beat.beat_id == beat_id for s in ch_slots):
            return f"ch_{idx:02d}"
    return None


def swap_beat_visual(
    episode_dir: Path,
    beat_id: str,
    cfg: AppConfig,
    *,
    replace_with: str,
    ban_current: bool = False,
    ban_reason: str = "",
    stock_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Atomically swap one beat's asset in ``visuals/visuals.json``."""
    script_path = episode_dir / "script.json"
    visuals_path = episode_dir / "visuals" / "visuals.json"
    if not script_path.is_file():
        raise FileNotFoundError(f"Missing script.json: {script_path}")
    if not visuals_path.is_file():
        raise FileNotFoundError(f"Missing visuals.json: {visuals_path}")

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    vis = VisualsManifest.model_validate_json(visuals_path.read_text(encoding="utf-8"))
    beat_by_id = {b.beat_id: b for b in script.beats}
    if beat_id not in beat_by_id:
        raise KeyError(f"Beat {beat_id!r} not found in script.json")
    beat = beat_by_id[beat_id]

    idx_by_id = {a.beat_id: i for i, a in enumerate(vis.assets)}
    if beat_id not in idx_by_id:
        raise KeyError(f"Beat {beat_id!r} not found in visuals/visuals.json")
    old_asset = vis.assets[idx_by_id[beat_id]]

    resolved_stock_root = stock_root or (cfg.project_root / "assets" / "stock")
    banned_key: Optional[str] = None
    if ban_current:
        clean_reason = ban_reason.strip()
        if not clean_reason:
            raise ValueError("--ban-current requires a non-empty --reason")
        if old_asset.catalog_asset_id is None:
            raise ValueError(
                f"Beat {beat_id!r} has no catalog_asset_id to ban "
                f"(provider={old_asset.provider})"
            )
        with StockCatalog(resolved_stock_root) as catalog:
            rec = catalog.get_by_id(old_asset.catalog_asset_id)
            if rec is None:
                raise LookupError(
                    f"Catalog asset id={old_asset.catalog_asset_id} not found"
                )
            catalog.mark_rejected(rec.id, clean_reason)
            banned_key = f"{rec.provider}_{rec.provider_asset_id}"

    target = replace_with.strip()
    if target == "card":
        card_path = episode_dir / "visuals" / f"{beat_id}.png"
        card_path.parent.mkdir(parents=True, exist_ok=True)
        width, height = render_beat_card(beat, vis.style_preset, card_path, cfg)
        new_asset = VisualAsset(
            beat_id=beat_id,
            local_path=str(card_path),
            provider="local_card",
            license="Original Branded Card",
            source_url="local",
            width=width,
            height=height,
            story_source_url=beat.source_url,
        )
    else:
        provider, pid = _parse_provider_key(target)
        with StockCatalog(resolved_stock_root) as catalog:
            rec = catalog.get_by_provider_asset(provider, pid)
        if rec is None:
            raise LookupError(f"Stock asset {target!r} not found in catalog.db")
        if not rec.visual_ok:
            raise ValueError(
                f"Stock asset {target!r} is banned "
                f"(reject_reason={rec.reject_reason!r})"
            )
        img_path = resolved_stock_root / rec.rel_path
        if not img_path.is_file():
            raise FileNotFoundError(f"Stock image file missing: {img_path}")
        new_asset = VisualAsset(
            beat_id=beat_id,
            local_path=str(img_path),
            provider=rec.provider,  # type: ignore[arg-type]
            license=rec.license,
            source_url=rec.source_url,
            width=rec.width,
            height=rec.height,
            catalog_asset_id=rec.id,
            story_source_url=beat.source_url,
        )

    updated_assets = list(vis.assets)
    updated_assets[idx_by_id[beat_id]] = new_asset
    updated_vis = vis.model_copy(update={"assets": updated_assets})
    _write_json_atomic(visuals_path, updated_vis.model_dump_json(indent=2))

    gap_res = check_image_gaps(episode_dir, cfg, assets=updated_assets)
    chapter_id = _find_beat_chapter_id(episode_dir, script, beat_id, cfg)
    return {
        "beat_id": beat_id,
        "chapter_id": chapter_id,
        "old_provider": old_asset.provider,
        "old_catalog_asset_id": old_asset.catalog_asset_id,
        "banned_key": banned_key,
        "new_provider": new_asset.provider,
        "new_local_path": new_asset.local_path,
        "image_gaps_passed": gap_res.passed,
        "image_gaps_errors": gap_res.errors,
        "image_gaps_warnings": gap_res.warnings[:5],
    }


def build_episode_digest(
    episode_dir: Path,
    *,
    stage: DigestStage = "all",
    max_stories: int = 15,
) -> str:
    """Render a compact Markdown episode digest without dumping raw JSON files."""
    lines: list[str] = [f"# Episode Digest — `{episode_dir.name}`"]
    rs = load_run_state(episode_dir)
    if rs is not None:
        statuses = ", ".join(f"{k}={v.status}" for k, v in rs.stages.items())
        lines.append(f"- **run.json**: {statuses}")

    if stage in {"gather", "all"}:
        stories_path = episode_dir / "stories.json"
        if stories_path.is_file():
            raw = json.loads(stories_path.read_text(encoding="utf-8"))
            stories = raw.get("stories", []) if isinstance(raw, dict) else []
            size_kb = stories_path.stat().st_size / 1024
            lines.append(
                f"\n## Gather (`stories.json`: {size_kb:.1f} KB, "
                f"{len(stories)} stories)"
            )
            for idx, item in enumerate(stories[:max_stories], start=1):
                title = str(item.get("title", "")).strip()[:85]
                src = str(
                    item.get("source_name") or _domain_of(str(item.get("url", "")))
                )
                upd = " [UPDATE]" if item.get("is_update") else ""
                lines.append(f"{idx}. **{title}** — {src}{upd}")

    if stage in {"script", "all"}:
        script_path = episode_dir / "script.json"
        if script_path.is_file():
            script = EpisodeScript.model_validate_json(
                script_path.read_text(encoding="utf-8")
            )
            beat_counts = Counter(b.story_id for b in script.beats if b.story_id)
            vtypes = Counter(b.visual_type for b in script.beats)
            lines.append(
                f"\n## Script (approved={script.approved}, "
                f"{len(script.stories_used)} stories, {len(script.beats)} beats)"
            )
            lines.append(
                "- **visual_types**: "
                + ", ".join(f"{k}={v}" for k, v in sorted(vtypes.items()))
            )
            for idx, ref in enumerate(script.stories_used, start=1):
                cnt = beat_counts.get(ref.story_id, 0)
                title = ref.title.strip()[:78]
                lines.append(
                    f"{idx}. `{ref.story_id}` ({cnt}b) **{title}** — {ref.source_name}"
                )

    if stage in {"visuals", "all"}:
        vis_path = episode_dir / "visuals" / "visuals.json"
        if vis_path.is_file():
            vis = VisualsManifest.model_validate_json(
                vis_path.read_text(encoding="utf-8")
            )
            providers = Counter(a.provider for a in vis.assets)
            lines.append(f"\n## Visuals ({len(vis.assets)} assets)")
            lines.append(
                "- **providers**: "
                + ", ".join(f"{k}={v}" for k, v in sorted(providers.items()))
            )
            if vis.vision_qa_checked is not None:
                lines.append(
                    f"- **vision_qa**: checked={vis.vision_qa_checked}, "
                    f"cache_hits={vis.vision_qa_cache_hits or 0}, "
                    f"unavailable={vis.vision_qa_unavailable_count or 0}"
                )

    if stage in {"qa", "all"}:
        script_path = episode_dir / "script.json"
        if script_path.is_file():
            anomalies = find_audio_anomalies(episode_dir)
            lines.append(
                f"\n## Audio ({anomalies['timing_source']}, "
                f"total={anomalies['total_duration_sec']}s, "
                f"median_cps={anomalies['median_cps']})"
            )
            lines.append(
                f"- **cps_outliers**: {len(anomalies['cps_outliers'])}, "
                f"**long_holds (>5.5s)**: {len(anomalies['long_holds'])}"
            )
            for item in anomalies["cps_outliers"][:8]:
                lines.append(
                    f"  - `{item['beat_id']}` {item['kind']} "
                    f"({item['duration_sec']}s, {item['ratio']}x CPS)"
                )

        qa_path = episode_dir / "qa_report.json"
        if qa_path.is_file():
            qa = PrePublishQaReport.model_validate_json(
                qa_path.read_text(encoding="utf-8")
            )
            lines.append(
                f"\n## QA (passed={qa.passed}, errors={len(qa.errors)}, "
                f"warnings={len(qa.warnings)})"
            )
            for err in qa.errors[:5]:
                lines.append(f"- **ERROR**: {err}")
            for warn in qa.warnings[:8]:
                lines.append(f"- warn: {warn}")

    return "\n".join(lines) + "\n"
