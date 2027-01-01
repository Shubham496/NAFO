"""Content-hashed chapter caching for incremental Stage 5 rendering."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from src.assembler.captions import BeatSlot
from src.config_loader import AppConfig
from src.schemas import EpisodeScript, VideoEncoder
from src.theme import ResolvedTheme

_LOGGER = logging.getLogger(__name__)
CHAPTER_HASHES_FILENAME = "chapter_hashes.json"
_CACHE_VERSION = 1


def parse_only_chapters(raw: Optional[str | Sequence[str]]) -> Optional[set[str]]:
    """Parse ``--only-chapters`` CSV values like ``ch_00,ch_03`` or ``0,3``."""
    if raw is None:
        return None
    items = [raw] if isinstance(raw, str) else list(raw)
    result: set[str] = set()
    for item in items:
        for part in item.split(","):
            tok = part.strip().lower()
            if not tok:
                continue
            if tok.isdigit():
                result.add(f"ch_{int(tok):02d}")
            elif tok.startswith("ch_") and tok[3:].isdigit():
                result.add(f"ch_{int(tok[3:]):02d}")
            else:
                result.add(tok)
    return result or None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _model_json(obj: Any) -> Any:
    dump = getattr(obj, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    return obj


def compute_chapter_hash(
    chapter_slots: Sequence[BeatSlot],
    chapter_idx: int,
    *,
    script: EpisodeScript,
    cfg: AppConfig,
    theme: ResolvedTheme,
    template: dict[str, object],
    encoder: VideoEncoder,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for one rendered chapter."""
    vid_cfg = cfg.channel.video
    is_long = script.style_preset == "briefing_16x9"
    slots_payload: list[dict[str, Any]] = []
    for slot in chapter_slots:
        vis = slot.timing.visual_asset
        vis_path = Path(vis.local_path)
        asset_sha = _sha256_file(vis_path) if vis_path.is_file() else "missing"
        # Exclude audio/SRT-only text fields (pixels depend on english_text & duration).
        beat_data = slot.beat.model_dump(
            mode="json", exclude={"narration", "tts_text", "caption_text"}
        )
        slots_payload.append(
            {
                "beat": beat_data,
                "slot_duration_sec": round(slot.slot_duration_sec, 4),
                "provider": vis.provider,
                "asset_sha256": asset_sha,
            }
        )

    payload = {
        "cache_version": _CACHE_VERSION,
        "chapter_idx": chapter_idx,
        "style_preset": script.style_preset,
        "encoder": encoder,
        "video": {
            "width": vid_cfg.long_form_width if is_long else vid_cfg.width,
            "height": vid_cfg.long_form_height if is_long else vid_cfg.height,
            "fps": vid_cfg.fps,
            "visual_zone_height": vid_cfg.visual_zone_height,
            "ken_burns_zoom": vid_cfg.ken_burns_zoom,
        },
        "theme": {
            "name": getattr(theme, "name", ""),
            "preset": _model_json(getattr(theme, "preset", None)),
            "brand": _model_json(getattr(theme, "brand", None)),
            "fonts": _model_json(getattr(theme, "fonts", None)),
            "typography": _model_json(getattr(theme, "typography", None)),
        },
        "template": template,
        "slots": slots_payload,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def load_chapter_hashes(render_dir: Path) -> dict[str, dict[str, Any]]:
    """Load persisted chapter hash entries from ``render/chapter_hashes.json``."""
    manifest_path = render_dir / CHAPTER_HASHES_FILENAME
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("chapters"), dict):
            return dict(raw["chapters"])
    except (OSError, ValueError):
        pass
    return {}


def save_chapter_hashes(render_dir: Path, entries: dict[str, dict[str, Any]]) -> Path:
    """Atomically write ``render/chapter_hashes.json``."""
    render_dir.mkdir(parents=True, exist_ok=True)
    dest = render_dir / CHAPTER_HASHES_FILENAME
    payload = {"version": _CACHE_VERSION, "chapters": entries}
    fd, tmp_name = tempfile.mkstemp(
        prefix=".chapter_hashes_", suffix=".tmp", dir=str(render_dir)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
        os.replace(tmp_name, dest)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return dest


def render_chapters_with_cache(
    chapters: Sequence[list[BeatSlot]],
    *,
    render_dir: Path,
    script: EpisodeScript,
    cfg: AppConfig,
    theme: ResolvedTheme,
    template: dict[str, object],
    encoder: VideoEncoder,
    render_fn: Callable[..., Path],
    reuse_chapters: bool = False,
    only_chapters: Optional[set[str]] = None,
) -> tuple[list[Path], int, int]:
    """Render chapters using content-hash caching and optional selective rebuild.

    Returns ``(chapter_mp4s, reused_count, rendered_count)``.
    """
    existing = load_chapter_hashes(render_dir)
    updated: dict[str, dict[str, Any]] = {}
    chapter_mp4s: list[Path] = []
    reused = 0
    rendered = 0

    for idx, chap in enumerate(chapters):
        ch_id = f"ch_{idx:02d}"
        out_mp4 = render_dir / f"chapter_{idx:02d}.mp4"
        mp4_ready = out_mp4.is_file() and out_mp4.stat().st_size > 0
        chap_hash = compute_chapter_hash(
            chap,
            idx,
            script=script,
            cfg=cfg,
            theme=theme,
            template=template,
            encoder=encoder,
        )
        prev_entry = existing.get(ch_id) or {}
        prev_hash = prev_entry.get("hash")

        should_reuse = False
        if only_chapters is not None:
            if ch_id not in only_chapters:
                if mp4_ready:
                    should_reuse = True
                else:
                    _LOGGER.info(
                        "[render] %s missing on disk; rendering despite "
                        "--only-chapters",
                        ch_id,
                    )
        elif reuse_chapters and mp4_ready and prev_hash == chap_hash:
            should_reuse = True

        if should_reuse:
            reused += 1
            chapter_mp4s.append(out_mp4)
            # Preserve prior hash if --only-chapters kept an older untouched segment.
            kept_hash = (
                prev_hash if (only_chapters is not None and prev_hash) else chap_hash
            )
            updated[ch_id] = {
                "hash": kept_hash,
                "mp4": out_mp4.name,
                "file_size": out_mp4.stat().st_size,
                "beat_ids": [s.beat.beat_id for s in chap],
            }
            continue

        rendered_path = render_fn(
            chap,
            idx,
            render_dir=render_dir,
            script=script,
            cfg=cfg,
            theme=theme,
            template=template,
            encoder=encoder,
        )
        rendered += 1
        chapter_mp4s.append(rendered_path)
        size = rendered_path.stat().st_size if rendered_path.is_file() else 0
        updated[ch_id] = {
            "hash": chap_hash,
            "mp4": rendered_path.name,
            "file_size": size,
            "beat_ids": [s.beat.beat_id for s in chap],
        }

    save_chapter_hashes(render_dir, updated)
    return chapter_mp4s, reused, rendered
