"""Stage 4 (Task 4.3): Automated visual QA filter for stock photography.

Detects green-screen chroma mockups, flat vector/cartoon graphics, blank
placeholders, watermarks, and off-topic or structurally mismatched stock
photos using deterministic Pillow pixel heuristics plus optional
``gemini-3.5-flash-lite`` multimodal verification, marking rejected assets in
``assets/stock/catalog.db``.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import math
import os
import tempfile
import time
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

# Free-tier Gemini RPM is shared with scripting; pace Vision QA <= 12 RPM.
_VISION_MIN_INTERVAL_SEC = 5.0
_BREAKER_FAILURES = 3
_BREAKER_COOLDOWN_SEC = 30.0
_MAX_VISION_MODELS = 3


class VisualQaVerdict(BaseModel):
    """Structured QA decision for a candidate stock photograph."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    has_watermark: bool = False
    is_mockup_or_cartoon: bool = False
    matches_query: bool = True
    reason: str = "ok"
    description: str = ""
    source: Literal["heuristic", "gemini_vision", "vision_unavailable"] = "heuristic"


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
    model: Optional[str] = None,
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
        model=model or cfg.channel.scripting.model,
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


def _is_transient_gemini_error(exc: Exception) -> bool:
    """Identify transient 429/503/timeout API errors eligible for model fallback."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return True
    msg = f"{type(exc).__name__} {exc}".upper()
    return any(
        tok in msg
        for tok in (
            "429",
            "503",
            "UNAVAILABLE",
            "RESOURCE_EXHAUSTED",
            "HIGH DEMAND",
            "TIMEOUT",
            "TIMED OUT",
        )
    )


def _vision_model_chain(cfg: AppConfig) -> list[str]:
    """Return deduplicated primary + fallback Gemini models (capped at 3)."""
    primary = cfg.channel.scripting.model.strip()
    fallbacks = getattr(cfg.channel.scripting, "fallback_models", ()) or ()
    candidates = [primary, *(m.strip() for m in fallbacks)]
    return list(dict.fromkeys(m for m in candidates if m))[:_MAX_VISION_MODELS]


def _unavailable_verdict(image_path: Path, error: str) -> VisualQaVerdict:
    """Fail closed: unverified photos cannot ship, yet are never banned."""
    _LOGGER.warning("Gemini visual QA unavailable for %s: %s", image_path.name, error)
    return VisualQaVerdict(
        approved=False,
        reason=f"vision QA unavailable: {error}",
        source="vision_unavailable",
    )


class VisionGate:
    """Per-run Vision QA gate with pacing, circuit breaker, cache & counters."""

    def __init__(
        self,
        *,
        min_interval_sec: Optional[float] = None,
        breaker_failures: int = _BREAKER_FAILURES,
        breaker_cooldown_sec: float = _BREAKER_COOLDOWN_SEC,
        cache_path: Optional[Path] = None,
        client: Optional[genai.Client] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_sec = (
            _VISION_MIN_INTERVAL_SEC if min_interval_sec is None else min_interval_sec
        )
        self.breaker_failures = breaker_failures
        self.breaker_cooldown_sec = breaker_cooldown_sec
        self._explicit_cache_path = cache_path
        self._cache_path: Optional[Path] = None
        self._cache: Optional[dict[str, dict[str, object]]] = None
        self._client = client
        self._clock = clock
        self._sleep = sleep
        self._last_call = float("-inf")
        self._failures = 0
        self._open_until = float("-inf")
        self.checked = 0
        self.cache_hits = 0
        self.unavailable_count = 0

    def _ensure_cache(self, cfg: AppConfig) -> dict[str, dict[str, object]]:
        if self._cache is not None:
            return self._cache
        path = self._explicit_cache_path or (
            cfg.project_root / "logs" / "vision_qa_cache.json"
        )
        self._cache_path = path
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self._cache = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            self._cache = {}
        return self._cache

    def _save_cache(self) -> None:
        if self._cache is None or self._cache_path is None:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=".vision_qa_", suffix=".tmp", dir=str(self._cache_path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(self._cache, handle, ensure_ascii=False)
                os.replace(tmp_name, self._cache_path)
            except BaseException:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise
        except OSError as exc:
            _LOGGER.warning("Could not save vision QA cache: %s", exc)

    def _make_cache_keys(
        self, model: str, image_path: Path, query: str
    ) -> tuple[str, str]:
        """Return ``(intrinsic_key, topic_key)`` dropping ``on_screen_text``."""
        digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
        norm_query = " ".join(query.lower().split())
        return (
            f"intrinsic|{model}|{digest}",
            f"topic|{model}|{digest}|{norm_query}",
        )

    def _lookup_cached(
        self,
        cache: dict[str, dict[str, object]],
        intrinsic_key: str,
        topic_key: str,
    ) -> Optional[VisualQaVerdict]:
        """Check Tier 1 intrinsic defect cache, then Tier 2 topic verdict cache."""
        intrinsic_raw = cache.get(intrinsic_key)
        if isinstance(intrinsic_raw, dict):
            src = str(intrinsic_raw.get("source") or "gemini_vision")
            has_wm = bool(intrinsic_raw.get("has_watermark"))
            is_mock = bool(intrinsic_raw.get("is_mockup_or_cartoon"))
            if src != "vision_unavailable" and (has_wm or is_mock):
                return VisualQaVerdict(
                    approved=False,
                    has_watermark=has_wm,
                    is_mockup_or_cartoon=is_mock,
                    matches_query=False,
                    reason=str(intrinsic_raw.get("reason") or "intrinsic defect"),
                    description=str(intrinsic_raw.get("description") or ""),
                    source="gemini_vision" if src == "gemini_vision" else "heuristic",
                )

        topic_raw = cache.get(topic_key)
        if topic_raw is not None:
            try:
                verdict = VisualQaVerdict.model_validate(topic_raw)
                if verdict.source != "vision_unavailable":
                    return verdict
            except ValueError:
                pass
        return None

    def __call__(
        self, image_path: Path, query: str, on_screen_text: str, cfg: AppConfig
    ) -> VisualQaVerdict:
        models = _vision_model_chain(cfg)
        if not models:
            self.unavailable_count += 1
            return _unavailable_verdict(image_path, "no Gemini model configured")

        cache = self._ensure_cache(cfg)
        intrinsic_key, topic_key = self._make_cache_keys(models[0], image_path, query)
        # Check cache before circuit breaker so verified assets still hit on reruns.
        cached = self._lookup_cached(cache, intrinsic_key, topic_key)
        if cached is not None:
            self.cache_hits += 1
            return cached

        error = "circuit breaker open"
        for idx, model_name in enumerate(models):
            now = self._clock()
            if now < self._open_until:
                break
            wait = self._last_call + self.min_interval_sec - now
            if wait > 0:
                self._sleep(wait)
            self._last_call = self._clock()
            try:
                verdict = check_visual_with_gemini(
                    image_path,
                    query,
                    on_screen_text,
                    cfg,
                    client=self._client,
                    model=model_name,
                )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                self._failures += 1
                if self._failures >= self.breaker_failures:
                    self._open_until = self._clock() + self.breaker_cooldown_sec
                    break
                if idx + 1 < len(models) and _is_transient_gemini_error(exc):
                    continue
                break
            self._failures = 0
            self.checked += 1
            _LOGGER.info(
                "Gemini visual QA checked %s (model=%s, approved=%s)",
                image_path.name,
                model_name,
                verdict.approved,
            )
            # Fail closed: never persist unavailable verdicts in either cache tier.
            if verdict.source != "vision_unavailable":
                intrinsic_bad = verdict.has_watermark or verdict.is_mockup_or_cartoon
                cache[intrinsic_key] = {
                    "has_watermark": verdict.has_watermark,
                    "is_mockup_or_cartoon": verdict.is_mockup_or_cartoon,
                    "description": verdict.description,
                    "reason": verdict.reason if intrinsic_bad else "ok",
                    "source": verdict.source,
                }
                cache[topic_key] = verdict.model_dump()
                self._save_cache()
            return verdict

        self.unavailable_count += 1
        return _unavailable_verdict(image_path, error)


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
    """Run pixel heuristics followed by optional fail-closed Gemini Vision QA."""
    heuristic = inspect_image_heuristics(image_path)
    if not heuristic.approved:
        return heuristic

    if not enable_vision or cfg is None:
        return heuristic

    if vision_checker is not None:
        return vision_checker(image_path, query, on_screen_text, cfg)

    if client is None and not cfg.env.get_secret("GEMINI_API_KEY"):
        return heuristic

    models = _vision_model_chain(cfg)
    if not models:
        return _unavailable_verdict(image_path, "no Gemini model configured")

    error = "no Gemini model available"
    for idx, model_name in enumerate(models):
        try:
            verdict = check_visual_with_gemini(
                image_path,
                query,
                on_screen_text,
                cfg,
                client=client,
                model=model_name,
            )
            _LOGGER.info(
                "Gemini visual QA checked %s (model=%s, approved=%s)",
                image_path.name,
                model_name,
                verdict.approved,
            )
            return verdict
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            if idx + 1 < len(models) and _is_transient_gemini_error(exc):
                continue
            break
    return _unavailable_verdict(image_path, error)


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
    unavailable = 0
    active_checker = vision_checker
    if (
        active_checker is None
        and enable_vision
        and client is None
        and cfg.env.get_secret("GEMINI_API_KEY")
    ):
        active_checker = VisionGate()

    with StockCatalog(stock_root) as catalog:
        rows = catalog._conn.execute(
            "SELECT id, rel_path, tags, query_history FROM stock_assets "
            "WHERE visual_ok = 1"
        ).fetchall()
        for row in rows:
            asset_id = int(row["id"])
            img_path = catalog.stock_root / str(row["rel_path"])
            query = str(row["query_history"] or row["tags"] or "stock photo")
            verdict = run_visual_qa(
                img_path,
                query=query,
                cfg=cfg,
                enable_vision=enable_vision,
                client=client,
                vision_checker=active_checker,
            )
            if verdict.source == "vision_unavailable":
                unavailable += 1
                continue
            checked += 1
            if not verdict.approved:
                catalog.mark_rejected(asset_id, verdict.reason)
                rejected += 1
            elif verdict.description:
                catalog.update_description(asset_id, verdict.description)
    return {
        "checked": checked,
        "rejected": rejected,
        "passed": checked - rejected,
        "unavailable": unavailable,
    }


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
        f"passed={summary['passed']}, rejected={summary['rejected']}, "
        f"unavailable={summary['unavailable']}"
    )


if __name__ == "__main__":
    main()
