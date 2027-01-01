"""Reusable CLI and helper functions for episode patch/review workflows.

Provides typed wrappers around:
  1. ``assets/stock/catalog.db`` lookup and permanent rejection (``ban``), so
     operators never need ad-hoc SQLite queries or column-name guessing.
  2. ``audio/timings.json`` beat re-splitting using Pydantic ``SpeechWindow``,
     ``BeatAudioTiming``, and ``TtsTimingsReport`` models to prevent schema
     validation retries during manual audio patches.
"""

from __future__ import annotations

import argparse
import json
import os
from array import array
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from src.config_loader import AppConfig, load_config
from src.episode_ops import (
    build_episode_digest,
    find_audio_anomalies,
    swap_beat_visual,
)
from src.gather import resolve_timezone
from src.schemas import EpisodeScript
from src.script_check import check_script_package, format_script_check
from src.stock_catalog import StockCatalog, StockRecord
from src.tts import (
    BeatAudioTiming,
    SpeechWindow,
    TtsTimingsReport,
    concat_beat_wavs,
    detect_speech_windows,
    measure_wav_duration,
    read_wav_pcm,
    split_pcm_by_dp_silences,
    trim_pcm_silence,
    write_wav_pcm,
)
from src.tts.splitting import _slice_pcm_at_indices


def parse_provider_key(provider_key: str) -> tuple[str, str]:
    """Parse ``<provider>_<provider_asset_id>`` on the first underscore."""
    cleaned = provider_key.strip()
    provider, sep, asset_id = cleaned.partition("_")
    if not sep or not provider or not asset_id:
        raise ValueError(
            f"Invalid provider key {provider_key!r}; expected '<provider>_<asset_id>'"
        )
    return provider, asset_id


def lookup_stock(
    catalog: StockCatalog,
    *,
    asset_id: Optional[int] = None,
    provider_key: Optional[str] = None,
    query: Optional[str] = None,
    limit: int = 10,
) -> list[StockRecord]:
    """Look up stock records by integer ID, provider key, or FTS5 query."""
    if asset_id is not None:
        rec = catalog.get_by_id(asset_id)
        return [rec] if rec is not None else []
    if provider_key is not None:
        provider, pid = parse_provider_key(provider_key)
        rec = catalog.get_by_provider_asset(provider, pid)
        return [rec] if rec is not None else []
    if query is not None and query.strip():
        return catalog.search_local(
            query.strip(),
            aspect=None,
            min_width=0,
            min_height=0,
            limit=max(1, limit),
        )
    raise ValueError("Provide one of asset_id, provider_key, or query")


def ban_stock_asset(
    catalog: StockCatalog,
    *,
    reason: str,
    asset_id: Optional[int] = None,
    provider_key: Optional[str] = None,
) -> StockRecord:
    """Permanently mark a stock record ``visual_ok = 0`` with a reason."""
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValueError("Ban reason must be non-empty")
    if (asset_id is None) == (provider_key is None):
        raise ValueError("Provide exactly one of asset_id or provider_key")

    if asset_id is not None:
        record = catalog.get_by_id(asset_id)
        target_label = f"id={asset_id}"
    else:
        assert provider_key is not None
        provider, pid = parse_provider_key(provider_key)
        record = catalog.get_by_provider_asset(provider, pid)
        target_label = f"key={provider_key!r}"

    if record is None:
        raise LookupError(f"Stock asset not found for {target_label}")

    catalog.mark_rejected(record.id, clean_reason)
    updated = catalog.get_by_id(record.id)
    assert updated is not None
    return updated


def _parse_csv_arg(raw_values: list[str]) -> list[str]:
    """Parse repeatable or comma-separated CLI values preserving order."""
    items: list[str] = []
    for raw in raw_values:
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
    return items


def _write_json_atomic(path: Path, payload: str) -> None:
    """Atomically write JSON via sibling temporary file + ``os.replace``."""
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)


def resplit_beats(
    episode_dir: Path,
    beat_ids: list[str],
    cfg: AppConfig,
    *,
    source_wav: Optional[Path] = None,
    split_points_sec: Optional[list[float]] = None,
    min_segment_sec: float = 0.5,
    trim: bool = True,
    rebuild_full: bool = True,
) -> TtsTimingsReport:
    """Re-split contiguous beats, update WAVs, and rewrite ``audio/timings.json``.

    Validates all speech windows and timing rows with Pydantic models before
    atomically replacing ``audio/timings.json``.
    """
    if not beat_ids:
        raise ValueError("beat_ids must be non-empty")
    if len(set(beat_ids)) != len(beat_ids):
        raise ValueError(f"Duplicate beat IDs provided: {beat_ids}")

    script_path = episode_dir / "script.json"
    audio_dir = episode_dir / "audio"
    timings_path = audio_dir / "timings.json"
    if not script_path.is_file():
        raise FileNotFoundError(f"Missing script.json: {script_path}")
    if not timings_path.is_file():
        raise FileNotFoundError(f"Missing timings.json: {timings_path}")

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    report = TtsTimingsReport.model_validate_json(
        timings_path.read_text(encoding="utf-8")
    )

    script_idx = {b.beat_id: i for i, b in enumerate(script.beats)}
    timing_by_id = {b.beat_id: b for b in report.beats}
    for bid in beat_ids:
        if bid not in script_idx:
            raise KeyError(f"Beat {bid!r} not found in script.json")
        if bid not in timing_by_id:
            raise KeyError(f"Beat {bid!r} not found in audio/timings.json")

    indices = [script_idx[bid] for bid in beat_ids]
    expected_indices = list(range(indices[0], indices[0] + len(indices)))
    if indices != expected_indices:
        raise ValueError(
            f"beat_ids must be contiguous in script.json order; got {beat_ids}"
        )

    target_beats = [script.beats[i] for i in indices]
    texts = [(b.tts_text or b.narration).strip() for b in target_beats]

    if source_wav is not None:
        combined, sample_rate, _ = read_wav_pcm(source_wav)
    else:
        combined = array("h")
        sample_rate = 0
        for bid in beat_ids:
            wav_path = Path(timing_by_id[bid].audio_path)
            seg, rate, _ = read_wav_pcm(wav_path)
            if sample_rate == 0:
                sample_rate = rate
            elif rate != sample_rate:
                raise ValueError(
                    f"Sample rate mismatch in {wav_path.name}: {rate} != {sample_rate}"
                )
            combined.extend(seg)

    if len(target_beats) == 1:
        if split_points_sec:
            raise ValueError("split_points_sec requires at least 2 beats")
        segments = [combined]
    elif split_points_sec is not None:
        if len(split_points_sec) != len(target_beats) - 1:
            raise ValueError(
                f"Expected {len(target_beats) - 1} split points for "
                f"{len(target_beats)} beats, got {len(split_points_sec)}"
            )
        total_sec = len(combined) / float(sample_rate)
        prev_sec = 0.0
        sample_cuts: list[int] = []
        for pt in split_points_sec:
            if not (prev_sec < pt < total_sec):
                raise ValueError(
                    f"Split point {pt:.3f}s out of bounds "
                    f"({prev_sec:.3f}s < pt < {total_sec:.3f}s)"
                )
            sample_cuts.append(int(round(pt * sample_rate)))
            prev_sec = pt
        segments = _slice_pcm_at_indices(combined, sample_cuts)
    else:
        segments = split_pcm_by_dp_silences(
            combined,
            sample_rate,
            texts,
            min_segment_sec=min_segment_sec,
        )

    updated_by_id = dict(timing_by_id)
    for beat, seg_samples in zip(target_beats, segments):
        final_samples = (
            trim_pcm_silence(seg_samples, sample_rate) if trim else seg_samples
        )
        beat_wav = audio_dir / f"{beat.beat_id}.wav"
        write_wav_pcm(beat_wav, final_samples, sample_rate)
        duration_sec = measure_wav_duration(beat_wav)
        # Re-validate windows explicitly as Pydantic SpeechWindow instances.
        windows = [
            SpeechWindow.model_validate(w) for w in detect_speech_windows(beat_wav)
        ]
        prev_timing = timing_by_id[beat.beat_id]
        updated_by_id[beat.beat_id] = BeatAudioTiming(
            beat_id=beat.beat_id,
            story_id=beat.story_id,
            audio_path=str(beat_wav),
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            channels=1,
            tts_model=prev_timing.tts_model,
            speech_windows=windows,
        )

    ordered_timings = [updated_by_id[b.beat_id] for b in script.beats]
    full_audio_path = audio_dir / "narration_full.wav"
    if rebuild_full:
        beat_wav_pairs = [
            (b, Path(updated_by_id[b.beat_id].audio_path)) for b in script.beats
        ]
        total_duration_sec = concat_beat_wavs(
            beat_wav_pairs,
            full_audio_path,
            gap_between_beats_sec=cfg.channel.audio.gap_between_beats_sec,
            gap_between_stories_sec=cfg.channel.audio.gap_between_stories_sec,
        )
    else:
        total_duration_sec = report.total_duration_sec

    updated_report = TtsTimingsReport(
        schema_version=report.schema_version,
        run_date=report.run_date,
        voice_id=report.voice_id,
        voice_style_prompt=report.voice_style_prompt,
        language_mode=report.language_mode,
        tts_strategy=report.tts_strategy,
        total_duration_sec=total_duration_sec,
        full_audio_path=str(full_audio_path),
        beats=ordered_timings,
    )
    _write_json_atomic(timings_path, updated_report.model_dump_json(indent=2))
    return updated_report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="TubeProject patch/review helper (stock catalog & beat re-split)"
    )
    sub = parser.add_subparsers(dest="domain", required=True)

    stock_p = sub.add_parser("stock", help="Inspect or ban stock catalog rows")
    stock_sub = stock_p.add_subparsers(dest="action", required=True)

    lookup_p = stock_sub.add_parser("lookup", help="Look up stock assets")
    lookup_p.add_argument("--id", type=int, dest="asset_id", default=None)
    lookup_p.add_argument("--key", dest="provider_key", default=None)
    lookup_p.add_argument("--query", default=None)
    lookup_p.add_argument("--limit", type=int, default=10)
    lookup_p.add_argument("--stock-root", type=Path, default=None)

    ban_p = stock_sub.add_parser("ban", help="Ban a stock asset (visual_ok=0)")
    ban_p.add_argument("--id", type=int, dest="asset_id", default=None)
    ban_p.add_argument("--key", dest="provider_key", default=None)
    ban_p.add_argument("--reason", required=True)
    ban_p.add_argument("--stock-root", type=Path, default=None)

    audio_p = sub.add_parser("audio", help="Re-split beats & update timings.json")
    audio_sub = audio_p.add_subparsers(dest="action", required=True)

    resplit_p = audio_sub.add_parser("resplit", help="Re-split contiguous beats")
    resplit_p.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    resplit_p.add_argument(
        "--beats",
        action="append",
        required=True,
        help="Comma-separated or repeatable contiguous beat IDs",
    )
    resplit_p.add_argument("--source-wav", type=Path, default=None)
    resplit_p.add_argument(
        "--split-at",
        action="append",
        default=None,
        help="Optional explicit split time(s) in seconds (comma-separated/repeatable)",
    )
    resplit_p.add_argument("--min-segment-sec", type=float, default=0.5)
    resplit_p.add_argument("--no-trim", action="store_true")
    resplit_p.add_argument("--no-concat", action="store_true")

    anom_p = audio_sub.add_parser("anomalies", help="Flag CPS outliers and long holds")
    anom_p.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    anom_p.add_argument("--output-dir", default=None, help="Explicit episode dir")
    anom_p.add_argument("--long-hold-sec", type=float, default=5.5)

    ep_p = sub.add_parser("episode", help="Compact episode summary digest")
    ep_sub = ep_p.add_subparsers(dest="action", required=True)
    digest_p = ep_sub.add_parser("digest", help="Print compact Markdown episode digest")
    digest_p.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    digest_p.add_argument("--output-dir", default=None, help="Explicit episode dir")
    digest_p.add_argument(
        "--stage",
        choices=("gather", "script", "visuals", "qa", "all"),
        default="all",
    )

    vis_p = sub.add_parser("visual", help="Swap one beat asset atomically")
    vis_sub = vis_p.add_subparsers(dest="action", required=True)
    swap_p = vis_sub.add_parser("swap", help="Replace one beat visual in visuals.json")
    swap_p.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    swap_p.add_argument("--output-dir", default=None, help="Explicit episode dir")
    swap_p.add_argument("--beat", required=True, help="Target beat_id (e.g. beat_12)")
    swap_p.add_argument(
        "--replace-with",
        required=True,
        help="'card' or catalog provider key (e.g. unsplash_abc123)",
    )
    swap_p.add_argument("--ban-current", action="store_true")
    swap_p.add_argument("--reason", default="", help="Reason when --ban-current is set")
    swap_p.add_argument("--stock-root", type=Path, default=None)

    scr_p = sub.add_parser("script", help="Pre-Gate #1 script QA checks")
    scr_sub = scr_p.add_subparsers(dest="action", required=True)
    chk_p = scr_sub.add_parser(
        "check", help="Pair script claims with sources + Hinglish/hook checks"
    )
    chk_p.add_argument("--date", default=None, help="Episode date YYYY-MM-DD")
    chk_p.add_argument("--output-dir", default=None, help="Explicit episode dir")
    chk_p.add_argument("--max-hook-words", type=int, default=10)
    chk_p.add_argument("--json", action="store_true")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for ``python -m src.patch_helper``."""
    args = _build_parser().parse_args(argv)
    cfg = load_config()

    if args.domain == "stock":
        stock_root = args.stock_root or (cfg.project_root / "assets" / "stock")
        with StockCatalog(stock_root) as catalog:
            if args.action == "lookup":
                records = lookup_stock(
                    catalog,
                    asset_id=args.asset_id,
                    provider_key=args.provider_key,
                    query=args.query,
                    limit=args.limit,
                )
                print(
                    json.dumps(
                        [r.model_dump() for r in records],
                        indent=2,
                        ensure_ascii=False,
                    )
                )
                return 0 if records else 1

            record = ban_stock_asset(
                catalog,
                reason=args.reason,
                asset_id=args.asset_id,
                provider_key=args.provider_key,
            )
            print(json.dumps(record.model_dump(), indent=2, ensure_ascii=False))
            return 0

    tz = resolve_timezone(cfg.channel.channel.timezone)
    explicit_dir = getattr(args, "output_dir", None)
    if explicit_dir:
        episode_dir = Path(explicit_dir)
    else:
        run_date = (
            date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
        )
        episode_dir = cfg.project_root / "output" / run_date.isoformat()

    if args.domain == "episode":
        print(build_episode_digest(episode_dir, stage=args.stage))
        return 0
    if args.domain == "script":
        res = check_script_package(episode_dir, max_hook_words=args.max_hook_words)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(format_script_check(res))
        return 0 if res["passed"] else 1
    if args.domain == "visual":
        res = swap_beat_visual(
            episode_dir,
            args.beat,
            cfg,
            replace_with=args.replace_with,
            ban_current=args.ban_current,
            ban_reason=args.reason,
            stock_root=args.stock_root,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.domain == "audio" and args.action == "anomalies":
        res = find_audio_anomalies(episode_dir, long_hold_sec=args.long_hold_sec)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    beat_ids = _parse_csv_arg(args.beats)
    split_points: Optional[list[float]] = None
    if args.split_at:
        split_points = [float(x) for x in _parse_csv_arg(args.split_at)]

    report = resplit_beats(
        episode_dir,
        beat_ids,
        cfg,
        source_wav=args.source_wav,
        split_points_sec=split_points,
        min_segment_sec=args.min_segment_sec,
        trim=not args.no_trim,
        rebuild_full=not args.no_concat,
    )
    summary = {
        "beats_updated": [
            {
                "beat_id": b.beat_id,
                "duration_sec": b.duration_sec,
                "speech_windows": len(b.speech_windows),
            }
            for b in report.beats
            if b.beat_id in set(beat_ids)
        ],
        "total_duration_sec": report.total_duration_sec,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
