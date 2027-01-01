"""Tests for batched 2x2 grid Vision QA (Task 14.3)."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from src import visual_qa, visual_qa_batch
from src.config_loader import AppConfig
from src.schemas import ScriptBeat
from src.stock_catalog import StockCatalog
from src.visual_qa_batch import (
    BatchCandidate,
    build_vision_grid,
    evaluate_batch_with_gate,
)
from src.visuals.resolver import resolve_stock_image_for_beat


def _make_photo(path: Path, seed: int, width: int = 1920, height: int = 1080) -> Path:
    small = Image.new("RGB", (64, 64))
    px = [
        (
            max(0, min(255, 40 + ((x * 2 + seed * 17) % 160))),
            max(0, min(255, 60 + ((y * 3 + seed * 29) % 150))),
            max(0, min(255, 80 + (((x + y) * 2 + seed * 43) % 140))),
        )
        for y in range(64)
        for x in range(64)
    ]
    small.putdata(px)
    small.resize((width, height), Image.Resampling.BILINEAR).save(
        path, format="JPEG", quality=90
    )
    return path


def _fake_cfg(tmp_path: Path, *, fallback_models: tuple[str, ...] = ()) -> AppConfig:
    return SimpleNamespace(  # type: ignore[return-value]
        project_root=tmp_path,
        env=SimpleNamespace(get_secret=lambda _k: "test-key"),
        channel=SimpleNamespace(
            scripting=SimpleNamespace(
                model="m1", fallback_models=list(fallback_models)
            ),
            visuals=SimpleNamespace(min_local_pool_size=1),
        ),
    )


def test_build_vision_grid_dimensions_and_bounds(tmp_path: Path) -> None:
    imgs = [_make_photo(tmp_path / f"p{i}.jpg", i, 320, 180) for i in range(1, 5)]
    grid_bytes = build_vision_grid(imgs[:3])
    with Image.open(io.BytesIO(grid_bytes)) as grid:
        assert grid.size == (1024, 1024)
        assert grid.format == "JPEG"
    with pytest.raises(ValueError):
        build_vision_grid([])
    with pytest.raises(ValueError):
        build_vision_grid([*imgs, imgs[0]])


def test_four_candidates_one_batch_call_populates_two_tier_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _fake_cfg(tmp_path)
    imgs = [_make_photo(tmp_path / f"c{i}.jpg", i, 256, 256) for i in range(1, 5)]
    items = [
        BatchCandidate(path=p, query="indian court", on_screen_text=f"Headline {i}")
        for i, p in enumerate(imgs)
    ]
    batch_calls: list[int] = []

    def _fake_batch(
        chunk: list[BatchCandidate], _cfg: AppConfig, **_kwargs: object
    ) -> list[visual_qa.VisualQaVerdict]:
        batch_calls.append(len(chunk))
        return [
            visual_qa.VisualQaVerdict(
                approved=(idx == 2),
                has_watermark=(idx == 1),
                matches_query=(idx != 0),
                reason="ok" if idx == 2 else f"reject_{idx}",
                description=f"desc_{idx}",
                source="gemini_vision",
            )
            for idx in range(len(chunk))
        ]

    monkeypatch.setattr(visual_qa_batch, "check_visuals_batch_with_gemini", _fake_batch)
    gate1 = visual_qa.VisionGate(min_interval_sec=0.0)
    verdicts = evaluate_batch_with_gate(gate1, items, cfg)
    assert batch_calls == [4]
    assert [v.approved for v in verdicts] == [False, False, True, False]
    assert gate1.checked == 4
    assert gate1.unavailable_count == 0

    cache_file = tmp_path / "logs" / "vision_qa_cache.json"
    raw = json.loads(cache_file.read_text(encoding="utf-8"))
    # 4 images -> 4 intrinsic + 4 topic entries.
    assert len(raw) == 8

    # Fresh gate hits cache for all 4 even with different headlines.
    gate2 = visual_qa.VisionGate(min_interval_sec=0.0)
    items2 = [
        BatchCandidate(path=p, query="  INDIAN court ", on_screen_text="New Headline")
        for p in imgs
    ]
    verdicts2 = evaluate_batch_with_gate(gate2, items2, cfg)
    assert len(batch_calls) == 1
    assert gate2.cache_hits == 4
    assert [v.approved for v in verdicts2] == [False, False, True, False]


def test_missing_and_duplicate_slots_fail_closed_only_for_bad_slots(
    tmp_path: Path,
) -> None:
    cfg = _fake_cfg(tmp_path)
    imgs = [_make_photo(tmp_path / f"s{i}.jpg", i, 256, 256) for i in range(1, 4)]
    items = [BatchCandidate(path=p, query="metro train") for p in imgs]

    # Slot TR duplicated, slot BL omitted; TL is valid and must succeed.
    payload = {
        "results": [
            {
                "slot": "TL",
                "approved": True,
                "has_watermark": False,
                "is_mockup_or_cartoon": False,
                "matches_query": True,
                "image_description": "Clean metro train",
                "reason": "ok",
            },
            {
                "slot": "TR",
                "approved": True,
                "has_watermark": False,
                "is_mockup_or_cartoon": False,
                "matches_query": True,
                "image_description": "Dup 1",
                "reason": "ok",
            },
            {
                "slot": "TR",
                "approved": False,
                "has_watermark": False,
                "is_mockup_or_cartoon": False,
                "matches_query": False,
                "image_description": "Dup 2",
                "reason": "bad",
            },
        ]
    }
    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **_kw: SimpleNamespace(text=json.dumps(payload))
        )
    )
    gate = visual_qa.VisionGate(
        min_interval_sec=0.0,
        client=fake_client,  # type: ignore[arg-type]
    )
    verdicts = evaluate_batch_with_gate(gate, items, cfg)
    assert verdicts[0].approved is True
    assert verdicts[0].source == "gemini_vision"
    assert verdicts[1].approved is False
    assert verdicts[1].source == "vision_unavailable"
    assert "duplicate" in verdicts[1].reason.lower()
    assert verdicts[2].approved is False
    assert verdicts[2].source == "vision_unavailable"
    assert "missing" in verdicts[2].reason.lower()
    assert gate.checked == 1
    assert gate.unavailable_count == 2

    raw = json.loads((tmp_path / "logs" / "vision_qa_cache.json").read_text("utf-8"))
    # Only TL (intrinsic + topic) is persisted.
    assert len(raw) == 2


def test_outage_fails_closed_without_caching_and_watermark_short_circuits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _fake_cfg(tmp_path)
    imgs = [_make_photo(tmp_path / f"w{i}.jpg", i, 256, 256) for i in range(1, 4)]

    # Pre-seed image 0 with an intrinsic watermark defect.
    wm_gate = visual_qa.VisionGate(min_interval_sec=0.0)
    monkeypatch.setattr(
        visual_qa,
        "check_visual_with_gemini",
        lambda *_a, **_kw: visual_qa.VisualQaVerdict(
            approved=False,
            has_watermark=True,
            matches_query=True,
            reason="Getty logo",
            source="gemini_vision",
        ),
    )
    assert wm_gate(imgs[0], "court", "Story 1", cfg).has_watermark is True

    # Next batch has 1 cached watermark + 2 uncached; batch fails with 503.
    seen_batch_paths: list[str] = []

    def _boom(chunk: list[BatchCandidate], _cfg: AppConfig, **_kw: object):
        seen_batch_paths.extend(c.path.name for c in chunk)
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(visual_qa_batch, "check_visuals_batch_with_gemini", _boom)
    gate = visual_qa.VisionGate(min_interval_sec=0.0)
    items = [BatchCandidate(path=p, query="airport") for p in imgs]
    verdicts = evaluate_batch_with_gate(gate, items, cfg)
    assert seen_batch_paths == ["w2.jpg", "w3.jpg"]
    assert verdicts[0].has_watermark is True
    assert verdicts[0].source == "gemini_vision"
    assert verdicts[1].source == "vision_unavailable"
    assert verdicts[2].source == "vision_unavailable"
    assert gate.cache_hits == 1
    assert gate.unavailable_count == 2
    # Cache still contains only image 0 (2 keys).
    raw = json.loads((tmp_path / "logs" / "vision_qa_cache.json").read_text("utf-8"))
    assert len(raw) == 2


def test_single_uncached_item_delegates_to_single_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _fake_cfg(tmp_path)
    img = _make_photo(tmp_path / "solo.jpg", 9, 256, 256)
    single_calls = 0
    batch_calls = 0

    def _single(*_a: object, **_kw: object) -> visual_qa.VisualQaVerdict:
        nonlocal single_calls
        single_calls += 1
        return visual_qa.VisualQaVerdict(
            approved=True, description="Solo ok", source="gemini_vision"
        )

    def _batch(*_a: object, **_kw: object):
        nonlocal batch_calls
        batch_calls += 1
        raise AssertionError("Should not invoke batch API for 1 image")

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _single)
    monkeypatch.setattr(visual_qa_batch, "check_visuals_batch_with_gemini", _batch)
    gate = visual_qa.VisionGate(min_interval_sec=0.0)
    verdicts = evaluate_batch_with_gate(
        gate, [BatchCandidate(path=img, query="court")], cfg
    )
    assert verdicts[0].approved is True
    assert single_calls == 1
    assert batch_calls == 0


def test_resolver_uses_single_batch_call_for_four_local_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _fake_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    batch_sizes: list[int] = []

    with StockCatalog(stock_root) as cat:
        for i in range(1, 5):
            img_path = stock_root / "cyber_policy" / f"court_{i}.jpg"
            img_path.parent.mkdir(parents=True, exist_ok=True)
            _make_photo(img_path, i, 1920, 1080)
            cat.register_asset(
                provider="pixabay",
                provider_asset_id=f"p{i}",
                category="cyber_policy",
                rel_path=f"cyber_policy/court_{i}.jpg",
                width=1920,
                height=1080,
                tags="indian supreme court building architecture",
                description="indian supreme court building architecture",
                query="indian supreme court building",
                license_name="Pixabay License",
                source_url=f"https://pixabay.com/photos/p{i}/",
            )

        def _fake_batch(
            chunk: list[BatchCandidate], _cfg: AppConfig, **_kw: object
        ) -> list[visual_qa.VisualQaVerdict]:
            batch_sizes.append(len(chunk))
            return [
                visual_qa.VisualQaVerdict(
                    approved=(idx == 2),
                    matches_query=(idx == 2),
                    reason="ok" if idx == 2 else "off-topic",
                    description=f"checked_{idx}",
                    source="gemini_vision",
                )
                for idx in range(len(chunk))
            ]

        monkeypatch.setattr(
            visual_qa_batch, "check_visuals_batch_with_gemini", _fake_batch
        )
        gate = visual_qa.VisionGate(min_interval_sec=0.0)
        beat = ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Court Hearing",
            category="INDIA",
            narration="Supreme Court ne faisla sunaya.",
            on_screen_text="Supreme Court Update",
            visual_type="stock_photo",
            visual_query="indian supreme court building",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/court",
            motion="zoom_in",
        )
        http_client = httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(500))
        )
        asset = resolve_stock_image_for_beat(
            beat,
            cat,
            cfg,
            episode_visuals_dir=tmp_path / "output" / str(date(2027, 1, 1)) / "visuals",
            aspect="16x9",
            min_width=1080,
            min_height=720,
            episode_used_ids=set(),
            http_client=http_client,
            enable_qa=True,
            enable_vision_qa=True,
            vision_checker=gate,
        )
        assert asset.provider == "pixabay"
        assert asset.local_path.endswith("court_3.jpg")
        assert batch_sizes == [4]
        assert gate.checked == 4
        # Clean off-topic rejections are never permanently banned.
        assert cat.stats() == {"total": 4, "usable": 4, "rejected": 0}
