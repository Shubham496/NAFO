"""Batched 2x2 grid Vision QA helper for Stage 4 candidate filtering.

Reduces Gemini Vision API calls and 5s pacing delays by up to ~75% by packing
2-4 uncached, heuristic-passing stock candidates into one labeled 2x2 contact
grid with separate header strips so labels never cover corner watermarks.

Fail-closed invariants (matching ``src.visual_qa.VisionGate``):
- Missing, duplicate, or malformed slots return ``source="vision_unavailable"``.
- Unavailable verdicts are never cached in either tier and never ban assets.
- Single-item chunks delegate directly to ``VisionGate.__call__``.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, Sequence

import httpx
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field

from src.config_loader import AppConfig
from src.visual_qa import (
    VisionGate,
    VisualQaVerdict,
    _is_transient_gemini_error,
    _unavailable_verdict,
    _vision_model_chain,
    inspect_image_heuristics,
)

_LOGGER = logging.getLogger(__name__)

BATCH_SLOTS: tuple[Literal["TL", "TR", "BL", "BR"], ...] = ("TL", "TR", "BL", "BR")
MAX_BATCH_SIZE = 4
_HEADER_HEIGHT = 32
_TILE_WIDTH = 512
_TILE_HEIGHT = 512


@dataclass(frozen=True)
class BatchCandidate:
    """One candidate stock image to evaluate via batched Vision QA."""

    path: Path
    query: str
    on_screen_text: str = ""


class _GeminiBatchItem(BaseModel):
    """Per-slot structured QA verdict inside a 2x2 grid response."""

    slot: Literal["TL", "TR", "BL", "BR"] = Field(
        description="Exact tile label from the grid header strip."
    )
    approved: bool = Field(
        description="True only if real, clean, watermark-free photo matching query."
    )
    has_watermark: bool = Field(
        description="True if stock watermark, agency logo, or text overlay exists."
    )
    is_mockup_or_cartoon: bool = Field(
        description="True if green-screen mockup, vector, cartoon, or clip-art."
    )
    matches_query: bool = Field(
        description="True if photo genuinely matches its slot query/context."
    )
    image_description: str = Field(
        default="",
        description="Concise 1-sentence factual description of what the tile shows.",
    )
    reason: str = Field(
        description="Concise explanation of approval or rejection reason."
    )


class _GeminiBatchQaResponse(BaseModel):
    """Structured output schema for batched 2x2 Vision QA."""

    results: list[_GeminiBatchItem] = Field(
        description="Exactly one verdict object for each requested non-empty slot."
    )


def build_vision_grid(
    paths: Sequence[Path],
    *,
    tile_width: int = _TILE_WIDTH,
    tile_height: int = _TILE_HEIGHT,
    header_height: int = _HEADER_HEIGHT,
) -> bytes:
    """Pack 1-4 images into a labeled 2x2 JPEG grid without covering corners."""
    if not paths or len(paths) > MAX_BATCH_SIZE:
        raise ValueError(f"Expected 1-{MAX_BATCH_SIZE} images, got {len(paths)}")

    canvas_w = tile_width * 2
    canvas_h = tile_height * 2
    canvas = Image.new("RGB", (canvas_w, canvas_h), (24, 24, 24))
    draw = ImageDraw.Draw(canvas)
    photo_h = max(64, tile_height - header_height - 4)
    photo_w = max(64, tile_width - 4)

    for idx, slot in enumerate(BATCH_SLOTS):
        col = idx % 2
        row = idx // 2
        x0 = col * tile_width
        y0 = row * tile_height

        # Header strip sits strictly above the image so corner logos stay visible.
        bar_color = (16, 40, 68) if idx < len(paths) else (36, 36, 36)
        draw.rectangle(
            [x0, y0, x0 + tile_width - 1, y0 + header_height - 1], fill=bar_color
        )
        label = slot if idx < len(paths) else f"{slot} (EMPTY)"
        draw.text((x0 + 12, y0 + 10), label, fill=(245, 247, 250))

        if idx >= len(paths):
            continue

        with Image.open(paths[idx]) as src_img:
            rgb = src_img.convert("RGB")
            fitted = ImageOps.contain(
                rgb, (photo_w, photo_h), Image.Resampling.BILINEAR
            )
            px = x0 + (tile_width - fitted.width) // 2
            py = y0 + header_height + (tile_height - header_height - fitted.height) // 2
            canvas.paste(fitted, (px, py))

    # Crisp divider cross between quadrants.
    draw.line([(tile_width, 0), (tile_width, canvas_h)], fill=(220, 220, 220), width=2)
    draw.line(
        [(0, tile_height), (canvas_w, tile_height)], fill=(220, 220, 220), width=2
    )

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def _item_to_verdict(item: _GeminiBatchItem) -> VisualQaVerdict:
    """Convert one parsed slot verdict to a fail-closed ``VisualQaVerdict``."""
    approved = (
        item.approved
        and not item.has_watermark
        and not item.is_mockup_or_cartoon
        and item.matches_query
    )
    return VisualQaVerdict(
        approved=approved,
        has_watermark=item.has_watermark,
        is_mockup_or_cartoon=item.is_mockup_or_cartoon,
        matches_query=item.matches_query,
        reason=item.reason.strip() or ("ok" if approved else "rejected by vision QA"),
        description=" ".join(item.image_description.split()).strip(),
        source="gemini_vision",
    )


def _build_batch_prompt(items: Sequence[BatchCandidate]) -> str:
    """Build strict per-slot instructions for the 2x2 contact grid."""
    slot_lines = []
    for slot, item in zip(BATCH_SLOTS, items):
        ctx = item.on_screen_text.strip() or "none"
        slot_lines.append(f"- {slot}: query={item.query!r}, headline_context={ctx!r}")
    requested = ", ".join(BATCH_SLOTS[: len(items)])
    return (
        "You are a strict broadcast news visual QA reviewer.\n"
        "The attached image is a 2x2 grid with header strips labeled TL, TR, BL, BR.\n"
        f"Evaluate ONLY these populated slots ({requested}) independently:\n"
        + "\n".join(slot_lines)
        + "\n\nIgnore any slot labeled EMPTY.\n"
        "For EACH populated slot, reject (approved=false) if ANY apply:\n"
        "1. Visible stock watermarks, agency stamps (Getty/Shutterstock/Alamy), "
        "or overlaid promo text.\n"
        "2. Green-screen device mockups, cartoons, vector clip-art, or fake UI.\n"
        "3. Off-topic or wrong structural subtype (e.g., suspension bridge when a "
        "concrete/viaduct/arch bridge was requested, or steam train for "
        "modern metro).\n"
        "4. Mismatched generic glass corporate skyscraper/office tower when the "
        "headline is about wildlife, forests, rural areas, courts, or street vendors.\n"
        "Return exactly one result per populated slot with its exact `slot` label, "
        "and a concise 1-sentence factual `image_description`."
    )


def check_visuals_batch_with_gemini(
    items: Sequence[BatchCandidate],
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    model: Optional[str] = None,
    timeout_sec: float = 45.0,
) -> list[VisualQaVerdict]:
    """Evaluate 1-4 candidates in one Gemini multimodal call (fail-closed/slot)."""
    if not items or len(items) > MAX_BATCH_SIZE:
        raise ValueError(f"Expected 1-{MAX_BATCH_SIZE} candidates, got {len(items)}")

    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        http_client = httpx.Client(timeout=timeout_sec)
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=max(1, int(timeout_sec * 1000)),
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_client=http_client,
            ),
        )

    grid_bytes = build_vision_grid([it.path for it in items])
    prompt = _build_batch_prompt(items)
    response = active_client.models.generate_content(
        model=model or cfg.channel.scripting.model,
        contents=[
            types.Part.from_bytes(data=grid_bytes, mime_type="image/jpeg"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=_GeminiBatchQaResponse,
        ),
    )
    raw = (getattr(response, "text", None) or "").strip()
    if not raw:
        raise ValueError("Gemini batch visual QA returned empty response")
    parsed = _GeminiBatchQaResponse.model_validate_json(raw)

    by_slot: dict[str, list[_GeminiBatchItem]] = {}
    for entry in parsed.results:
        by_slot.setdefault(entry.slot, []).append(entry)

    verdicts: list[VisualQaVerdict] = []
    for slot, item in zip(BATCH_SLOTS, items):
        matches = by_slot.get(slot, [])
        if len(matches) != 1:
            reason = (
                f"missing batch slot {slot}"
                if not matches
                else f"duplicate batch slot {slot}"
            )
            verdicts.append(_unavailable_verdict(item.path, reason))
            continue
        verdicts.append(_item_to_verdict(matches[0]))
    return verdicts


def _store_verdict_in_cache(
    cache: dict[str, dict[str, object]],
    intrinsic_key: str,
    topic_key: str,
    verdict: VisualQaVerdict,
) -> None:
    """Persist one verified non-unavailable verdict across both cache tiers."""
    if verdict.source == "vision_unavailable":
        return
    intrinsic_bad = verdict.has_watermark or verdict.is_mockup_or_cartoon
    cache[intrinsic_key] = {
        "has_watermark": verdict.has_watermark,
        "is_mockup_or_cartoon": verdict.is_mockup_or_cartoon,
        "description": verdict.description,
        "reason": verdict.reason if intrinsic_bad else "ok",
        "source": verdict.source,
    }
    cache[topic_key] = verdict.model_dump()


def evaluate_batch_with_gate(
    gate: VisionGate,
    items: Sequence[BatchCandidate],
    cfg: AppConfig,
    *,
    batch_size: int = MAX_BATCH_SIZE,
) -> list[VisualQaVerdict]:
    """Run heuristics, two-tier cache lookup, then batched 2x2 Gemini Vision QA."""
    if not items:
        return []
    max_chunk = max(1, min(MAX_BATCH_SIZE, batch_size))
    results: list[Optional[VisualQaVerdict]] = [None] * len(items)
    models = _vision_model_chain(cfg)
    if not models:
        for idx, item in enumerate(items):
            gate.unavailable_count += 1
            results[idx] = _unavailable_verdict(item.path, "no Gemini model configured")
        return [r for r in results if r is not None]

    cache = gate._ensure_cache(cfg)
    # Deduplicate identical (sha256, norm_query) pairs so no grid slot is wasted.
    pending_by_topic: dict[str, tuple[BatchCandidate, str, str, list[int]]] = {}

    for idx, item in enumerate(items):
        heuristic = inspect_image_heuristics(item.path)
        if not heuristic.approved:
            results[idx] = heuristic
            continue
        intrinsic_key, topic_key = gate._make_cache_keys(
            models[0], item.path, item.query
        )
        cached = gate._lookup_cached(cache, intrinsic_key, topic_key)
        if cached is not None:
            gate.cache_hits += 1
            results[idx] = cached
            continue
        if topic_key in pending_by_topic:
            pending_by_topic[topic_key][3].append(idx)
        else:
            pending_by_topic[topic_key] = (item, intrinsic_key, topic_key, [idx])

    unique_pending = list(pending_by_topic.values())
    for start in range(0, len(unique_pending), max_chunk):
        chunk = unique_pending[start : start + max_chunk]
        if len(chunk) == 1:
            item, _ikey, _tkey, indices = chunk[0]
            verdict = gate(item.path, item.query, item.on_screen_text, cfg)
            for idx in indices:
                results[idx] = verdict
            continue

        chunk_items = [entry[0] for entry in chunk]
        batch_verdicts: Optional[list[VisualQaVerdict]] = None
        error = "circuit breaker open"
        for m_idx, model_name in enumerate(models):
            now = gate._clock()
            if now < gate._open_until:
                break
            wait = gate._last_call + gate.min_interval_sec - now
            if wait > 0:
                gate._sleep(wait)
            gate._last_call = gate._clock()
            try:
                batch_verdicts = check_visuals_batch_with_gemini(
                    chunk_items,
                    cfg,
                    client=gate._client,
                    model=model_name,
                )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                gate._failures += 1
                if gate._failures >= gate.breaker_failures:
                    gate._open_until = gate._clock() + gate.breaker_cooldown_sec
                    break
                if m_idx + 1 < len(models) and _is_transient_gemini_error(exc):
                    continue
                break
            gate._failures = 0
            _LOGGER.info(
                "Gemini batch visual QA checked %d images (model=%s, approved=%d)",
                len(chunk_items),
                model_name,
                sum(1 for v in batch_verdicts if v.approved),
            )
            break

        if batch_verdicts is None:
            for item, _ikey, _tkey, indices in chunk:
                verdict = _unavailable_verdict(item.path, error)
                for idx in indices:
                    gate.unavailable_count += 1
                    results[idx] = verdict
            continue

        wrote_cache = False
        for (item, ikey, tkey, indices), verdict in zip(chunk, batch_verdicts):
            if verdict.source == "vision_unavailable":
                for idx in indices:
                    gate.unavailable_count += 1
                    results[idx] = verdict
                continue
            gate.checked += 1
            _store_verdict_in_cache(cache, ikey, tkey, verdict)
            wrote_cache = True
            for idx in indices:
                results[idx] = verdict
        if wrote_cache:
            gate._save_cache()

    return [r for r in results if r is not None]
