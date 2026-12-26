"""Stage 4 (Task 4.3): Automated visual QA filter for stock photography.

Detects green-screen chroma mockups, flat vector/cartoon graphics, blank
placeholders, watermarks, and off-topic or structurally mismatched stock
photos using deterministic Pillow pixel heuristics plus optional
``gemini-3.5-flash-lite`` multimodal verification, marking rejected assets in
``assets/stock/catalog.db``.
"""

from __future__ import annotations

import argparse
import io
import logging
import math
from pathlib import Path
from typing import Callable, Literal, Optional

import httpx
from google import genai
from google.genai import types
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, load_config
from src.stock_catalog import StockCatalog

_LOGGER = logging.getLogger(__name__)


class VisualQaVerdict(BaseModel):
    """Structured QA decision for a candidate stock photograph."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    has_watermark: bool = False
    is_mockup_or_cartoon: bool = False
    matches_query: bool = True
    reason: str = "ok"
    description: str = ""
    source: Literal["heuristic", "gemini_vision"] = "heuristic"


class _GeminiQaResponse(BaseModel):
    """Structured output schema requested from ``gemini-3.5-flash-lite``."""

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
        description="True if photo genuinely matches the requested subject/subtype."
    )
    image_description: str = Field(
        default="",
        description=(
            "Concise factual 1-sentence description explaining what the image "
            "contains (subjects, setting, objects, region style)."
        ),
    )
    reason: str = Field(
        description="Concise explanation of approval or rejection reason."
    )


VisionQaFn = Callable[[Path, str, str, AppConfig], VisualQaVerdict]


def inspect_image_heuristics(image_path: Path) -> VisualQaVerdict:
    """Run fast deterministic pixel heuristics for mockups, cartoons, and blanks."""
    if not image_path.is_file():
        return VisualQaVerdict(
            approved=False,
            reason=f"image file missing: {image_path.name}",
            source="heuristic",
        )

    try:
        with Image.open(image_path) as src:
            rgb = src.convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
            # Use get_flattened_data on newer Pillow to avoid getdata deprecation.
            get_pixels = getattr(rgb, "get_flattened_data", rgb.getdata)
            pixels = list(get_pixels())
    except (UnidentifiedImageError, OSError) as exc:
        return VisualQaVerdict(
            approved=False,
            reason=f"corrupt or unreadable image: {exc}",
            source="heuristic",
        )

    total = len(pixels)
    if total == 0:
        return VisualQaVerdict(
            approved=False, reason="empty image buffer", source="heuristic"
        )

    # 1. Chroma-key green-screen mockup check (saturated bright chroma green).
    chroma_green = sum(
        1
        for r, g, b in pixels
        if g > 165 and r < 100 and b < 100 and (g - r) > 60 and (g - b) > 60
    )
    if (chroma_green / total) >= 0.14:
        return VisualQaVerdict(
            approved=False,
            is_mockup_or_cartoon=True,
            reason="green-screen chroma mockup detected",
            source="heuristic",
        )

    # 2. Blank / monochrome placeholder check via RGB channel standard deviation.
    mean_r = sum(p[0] for p in pixels) / total
    mean_g = sum(p[1] for p in pixels) / total
    mean_b = sum(p[2] for p in pixels) / total
    var_r = sum((p[0] - mean_r) ** 2 for p in pixels) / total
    var_g = sum((p[1] - mean_g) ** 2 for p in pixels) / total
    var_b = sum((p[2] - mean_b) ** 2 for p in pixels) / total
    max_std = math.sqrt(max(var_r, var_g, var_b))
    if max_std < 8.0:
        return VisualQaVerdict(
            approved=False,
            is_mockup_or_cartoon=True,
            reason="blank or solid-color image detected",
            source="heuristic",
        )

    # 3. Flat vector / cartoon / clip-art check via quantized palette & flat runs.
    # Quantize 24-bit RGB into 12-bit buckets (4096 colors) to spot flat art.
    buckets = {(r >> 4, g >> 4, b >> 4) for r, g, b in pixels}
    flat_pairs = 0
    total_pairs = 0
    side = 128
    for y in range(side):
        row_off = y * side
        for x in range(side - 1):
            p1 = pixels[row_off + x]
            p2 = pixels[row_off + x + 1]
            total_pairs += 1
            if (
                abs(p1[0] - p2[0]) <= 2
                and abs(p1[1] - p2[1]) <= 2
                and abs(p1[2] - p2[2]) <= 2
            ):
                flat_pairs += 1
    flat_ratio = flat_pairs / max(1, total_pairs)

    if len(buckets) <= 18 or (len(buckets) < 45 and flat_ratio > 0.88):
        return VisualQaVerdict(
            approved=False,
            is_mockup_or_cartoon=True,
            reason="flat vector/cartoon or clip-art graphic detected",
            source="heuristic",
        )

    return VisualQaVerdict(approved=True, reason="ok", source="heuristic")


def check_visual_with_gemini(
    image_path: Path,
    query: str,
    on_screen_text: str,
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    timeout_sec: float = 30.0,
) -> VisualQaVerdict:
    """Verify image quality & topic/subtype match via configured Gemini model."""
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

    with Image.open(image_path) as src_img:
        # Downscale to 512px JPEG to minimize Gemini Vision token and upload cost.
        rgb_img = src_img.convert("RGB")
        rgb_img.thumbnail((512, 512), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        rgb_img.save(buf, format="JPEG", quality=80)
        img_bytes = buf.getvalue()
    mime = "image/jpeg"
    prompt = (
        "You are a strict broadcast news visual QA reviewer.\n"
        f"Requested visual query: {query!r}\n"
        f"Story headline context: {on_screen_text!r}\n\n"
        "Inspect the attached image and reject (approved=false) if ANY apply:\n"
        "1. Visible stock watermarks, agency stamps (Getty/Shutterstock/Alamy), "
        "or overlaid promo text.\n"
        "2. Green-screen device mockups, cartoons, vector clip-art, or fake UI.\n"
        "3. Off-topic or wrong structural subtype (for example, a suspension "
        "bridge when a concrete/viaduct/arch bridge was requested, or a steam "
        "train for a modern metro).\n"
        "4. Mismatched generic glass corporate skyscraper or modern glass "
        "office tower when the story headline is about wildlife, forests, "
        "rural areas, courts, or street vendors.\n"
        "Also write a concise 1-sentence factual `image_description` explaining "
        "what the photo actually contains. Otherwise set approved=true."
    )

    response = active_client.models.generate_content(
        model=cfg.channel.scripting.model,
        contents=[
            types.Part.from_bytes(data=img_bytes, mime_type=mime),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=_GeminiQaResponse,
        ),
    )
    raw = (getattr(response, "text", None) or "").strip()
    if not raw:
        raise ValueError("Gemini visual QA returned empty response")
    parsed = _GeminiQaResponse.model_validate_json(raw)
    # Fail closed if any individual Vision QA defect flag is raised.
    approved = (
        parsed.approved
        and not parsed.has_watermark
        and not parsed.is_mockup_or_cartoon
        and parsed.matches_query
    )
    return VisualQaVerdict(
        approved=approved,
        has_watermark=parsed.has_watermark,
        is_mockup_or_cartoon=parsed.is_mockup_or_cartoon,
        matches_query=parsed.matches_query,
        reason=parsed.reason.strip() or ("ok" if approved else "rejected by vision QA"),
        description=" ".join(parsed.image_description.split()).strip(),
        source="gemini_vision",
    )


def run_visual_qa(
    image_path: Path,
    *,
    query: str,
    on_screen_text: str = "",
    cfg: Optional[AppConfig] = None,
    enable_vision: bool = True,
    client: Optional[genai.Client] = None,
    vision_checker: Optional[VisionQaFn] = None,
) -> VisualQaVerdict:
    """Run pixel heuristics followed by optional Gemini Vision verification."""
    heuristic = inspect_image_heuristics(image_path)
    if not heuristic.approved:
        return heuristic

    if not enable_vision or cfg is None:
        return heuristic

    if vision_checker is not None:
        return vision_checker(image_path, query, on_screen_text, cfg)

    if client is None and not cfg.env.get_secret("GEMINI_API_KEY"):
        return heuristic

    try:
        return check_visual_with_gemini(
            image_path, query, on_screen_text, cfg, client=client
        )
    except Exception as exc:
        # Fail open to passed pixel heuristics on transient API/429 outages.
        _LOGGER.warning(
            "Gemini visual QA failed for %s (%s: %s); falling back to heuristics",
            image_path.name,
            type(exc).__name__,
            exc,
        )
        return heuristic


def audit_stock_catalog(
    stock_root: Path,
    cfg: AppConfig,
    *,
    enable_vision: bool = False,
    client: Optional[genai.Client] = None,
    vision_checker: Optional[VisionQaFn] = None,
) -> dict[str, int]:
    """Audit all usable records in ``catalog.db`` and mark failing assets rejected."""
    checked = 0
    rejected = 0
    with StockCatalog(stock_root) as catalog:
        rows = catalog._conn.execute(
            "SELECT id, rel_path, tags, query_history FROM stock_assets "
            "WHERE visual_ok = 1"
        ).fetchall()
        for row in rows:
            checked += 1
            asset_id = int(row["id"])
            img_path = catalog.stock_root / str(row["rel_path"])
            query = str(row["query_history"] or row["tags"] or "stock photo")
            verdict = run_visual_qa(
                img_path,
                query=query,
                cfg=cfg,
                enable_vision=enable_vision,
                client=client,
                vision_checker=vision_checker,
            )
            if not verdict.approved:
                catalog.mark_rejected(asset_id, verdict.reason)
                rejected += 1
            elif verdict.description:
                catalog.update_description(asset_id, verdict.description)
    return {"checked": checked, "rejected": rejected, "passed": checked - rejected}


def main() -> None:
    """CLI entrypoint for auditing ``assets/stock/catalog.db`` visual QA."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 4.3: Automated visual QA catalog audit"
    )
    parser.add_argument(
        "--vision",
        action="store_true",
        help="Also run gemini-3.5-flash-lite multimodal vision checks",
    )
    args = parser.parse_args()

    cfg = load_config()
    stock_root = cfg.project_root / "assets" / "stock"
    summary = audit_stock_catalog(stock_root, cfg, enable_vision=args.vision)
    print(
        f"Visual QA audit complete: checked={summary['checked']}, "
        f"passed={summary['passed']}, rejected={summary['rejected']}"
    )


if __name__ == "__main__":
    main()
