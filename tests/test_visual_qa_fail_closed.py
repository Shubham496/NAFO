"""Regression tests for Task 10.1: Vision QA fail-closed safety & VisionGate."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from src import visual_qa
from src.config_loader import AppConfig
from src.qa import check_source_citations
from src.schemas import EpisodeScript, ScriptBeat, StorySourceRef, VisualAsset
from src.stock_catalog import StockCatalog
from src.visuals.resolver import (
    _passes_visual_qa,
    resolve_stock_image_for_beat,
    resolve_visuals_for_episode,
)


def _make_textured_photo(path: Path, width: int = 1920, height: int = 1080) -> Path:
    small = Image.new("RGB", (64, 64))
    px = [
        (
            max(0, min(255, 50 + (x * 2) - (y % 5) * 6)),
            max(0, min(255, 70 + y + (x % 7) * 5)),
            max(0, min(255, 110 + ((x + y) // 2) + ((x * y) % 9) * 4)),
        )
        for y in range(64)
        for x in range(64)
    ]
    small.putdata(px)
    small.resize((width, height), Image.Resampling.BILINEAR).save(
        path, format="JPEG", quality=90
    )
    return path


def _fake_cfg(
    tmp_path: Path,
    *,
    model: str = "m1",
    fallback_models: tuple[str, ...] = ("m2", "m3", "m4"),
) -> AppConfig:
    return SimpleNamespace(  # type: ignore[return-value]
        project_root=tmp_path,
        env=SimpleNamespace(get_secret=lambda _k: "test-key"),
        channel=SimpleNamespace(
            scripting=SimpleNamespace(
                model=model, fallback_models=list(fallback_models)
            ),
            visuals=SimpleNamespace(min_local_pool_size=1),
        ),
    )


def _make_script(tmp_path: Path, run_date: date = date(2026, 12, 28)) -> Path:
    ep_dir = tmp_path / "output" / run_date.isoformat()
    ep_dir.mkdir(parents=True, exist_ok=True)
    script = EpisodeScript(
        run_date=run_date,
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice="Puck",
        episode_title="Vision QA Fail Closed",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Court Ruling",
                source_name="The Hindu",
                url="https://example.com/court",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="Court Hearing",
                category="INDIA",
                narration="Supreme Court ne bada faisla sunaya hai.",
                on_screen_text="Supreme Court Hearing Update",
                visual_type="stock_photo",
                visual_query="indian supreme court building",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/court",
                motion="zoom_in",
            ),
        ],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    return script_path


def _seed_catalog(
    stock_root: Path,
    *,
    count: int = 2,
    tags: str = "indian supreme court building architecture",
) -> StockCatalog:
    cat = StockCatalog(stock_root)
    for i in range(1, count + 1):
        img_path = stock_root / "cyber_policy" / f"court_{i}.jpg"
        img_path.parent.mkdir(parents=True, exist_ok=True)
        _make_textured_photo(img_path, 1920, 1080)
        cat.register_asset(
            provider="pixabay",
            provider_asset_id=f"c{i}",
            category="cyber_policy",
            rel_path=f"cyber_policy/court_{i}.jpg",
            width=1920,
            height=1080,
            tags=tags,
            description=tags,
            query="indian supreme court building",
            license_name="Pixabay License",
            source_url=f"https://pixabay.com/photos/c{i}/",
        )
    return cat


def test_503_falls_back_to_next_model_and_caps_at_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img = _make_textured_photo(tmp_path / "photo.jpg", 256, 256)
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=("m1", "m2", "m3", "m4"))
    assert visual_qa._vision_model_chain(cfg) == ["m1", "m2", "m3"]

    tried: list[str] = []

    def _flaky(*_args: object, model: str | None = None, **_kwargs: object):
        tried.append(model or "")
        if model == "m1":
            raise RuntimeError("503 UNAVAILABLE")
        return visual_qa.VisualQaVerdict(
            approved=True, description="Court building", source="gemini_vision"
        )

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _flaky)
    gate = visual_qa.VisionGate(min_interval_sec=0.0)
    verdict = gate(img, "indian court", "Supreme Court Verdict", cfg)
    assert verdict.approved is True
    assert verdict.source == "gemini_vision"
    assert tried == ["m1", "m2"]
    assert gate.checked == 1
    assert gate.unavailable_count == 0


def test_full_outage_fails_closed_and_trips_breaker_after_3_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img = _make_textured_photo(tmp_path / "photo.jpg", 256, 256)
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=("m2",))
    calls: list[str] = []
    now = [10.0]

    def _boom(*_args: object, model: str | None = None, **_kwargs: object):
        calls.append(model or "")
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _boom)
    gate = visual_qa.VisionGate(
        min_interval_sec=0.0,
        breaker_failures=3,
        breaker_cooldown_sec=30.0,
        clock=lambda: now[0],
        sleep=lambda _s: None,
    )
    verdicts = [gate(img, "indian court", "Headline", cfg) for _ in range(5)]
    assert all(not v.approved for v in verdicts)
    assert {v.source for v in verdicts} == {"vision_unavailable"}
    # Breaker opens on 3rd failed API call and skips remaining calls.
    assert len(calls) == 3
    assert gate.unavailable_count == 5
    assert gate.checked == 0


def test_two_tier_cache_ignores_headline_and_precedes_breaker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img = _make_textured_photo(tmp_path / "photo.jpg", 256, 256)
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=())
    calls: list[str] = []

    def _ok(*_args: object, model: str | None = None, **_kwargs: object):
        calls.append(model or "")
        return visual_qa.VisualQaVerdict(
            approved=True, description="Court photo", source="gemini_vision"
        )

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _ok)
    gate1 = visual_qa.VisionGate(min_interval_sec=0.0)
    assert gate1(img, "indian court", "Headline   One", cfg).approved is True
    assert gate1.checked == 1
    cache_file = tmp_path / "logs" / "vision_qa_cache.json"
    assert cache_file.is_file()
    raw_cache = json.loads(cache_file.read_text(encoding="utf-8"))
    assert len(raw_cache) == 2
    assert any(k.startswith("intrinsic|m1|") for k in raw_cache)
    assert any(k.startswith("topic|m1|") for k in raw_cache)

    # Same image + normalized query hits topic cache even with different headline.
    gate2 = visual_qa.VisionGate(min_interval_sec=0.0)
    gate2._open_until = float("inf")
    hit = gate2(img, "  INDIAN   court ", "Completely Different Headline", cfg)
    assert hit.approved is True
    assert gate2.cache_hits == 1
    assert len(calls) == 1

    # Different query misses topic cache and fails closed against the open breaker.
    miss = gate2(img, "mumbai skyline", "Completely Different Headline", cfg)
    assert miss.approved is False
    assert miss.source == "vision_unavailable"
    assert gate2.unavailable_count == 1
    assert len(calls) == 1
    # Unavailable verdicts must never be persisted to either tier.
    raw_after = json.loads(cache_file.read_text(encoding="utf-8"))
    assert len(raw_after) == 2


def test_intrinsic_defect_short_circuits_across_queries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img = _make_textured_photo(tmp_path / "watermarked.jpg", 256, 256)
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=())
    calls: list[str] = []

    def _wm(*_args: object, **_kwargs: object):
        calls.append("called")
        return visual_qa.VisualQaVerdict(
            approved=False,
            has_watermark=True,
            matches_query=True,
            reason="Getty watermark visible",
            description="Stock photo with watermark",
            source="gemini_vision",
        )

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _wm)
    gate1 = visual_qa.VisionGate(min_interval_sec=0.0)
    first = gate1(img, "indian court", "Story A", cfg)
    assert first.approved is False
    assert first.has_watermark is True
    assert len(calls) == 1

    # Different query on a brand-new gate hits intrinsic cache & rejects immediately.
    gate2 = visual_qa.VisionGate(min_interval_sec=0.0)
    second = gate2(img, "mumbai metro station", "Story B", cfg)
    assert second.approved is False
    assert second.has_watermark is True
    assert second.source == "gemini_vision"
    assert "watermark" in second.reason.lower()
    assert gate2.cache_hits == 1
    assert len(calls) == 1


def test_audit_and_resolver_never_ban_on_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(visual_qa, "_VISION_MIN_INTERVAL_SEC", 0.0)
    stock_root = tmp_path / "stock"
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=())
    with _seed_catalog(stock_root, count=2) as cat:
        rec = cat.get_by_provider_asset("pixabay", "c1")
        assert rec is not None
        img_path = stock_root / rec.rel_path

    def _down(*_args: object, **_kwargs: object):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _down)

    summary = visual_qa.audit_stock_catalog(stock_root, cfg, enable_vision=True)
    assert summary == {"checked": 0, "rejected": 0, "passed": 0, "unavailable": 2}
    with StockCatalog(stock_root) as cat:
        assert cat.stats() == {"total": 2, "usable": 2, "rejected": 0}

        used: set[int] = set()
        beat = SimpleNamespace(
            visual_query="indian supreme court building",
            chapter_title="Court",
            on_screen_text="Ruling",
        )
        res = _passes_visual_qa(
            img_path,
            beat,  # type: ignore[arg-type]
            cat,
            rec.id,
            cfg,
            used,
            enable_qa=True,
            enable_vision_qa=True,
            vision_checker=None,
        )
        assert res is None
        assert used == set()
        assert cat.stats() == {"total": 2, "usable": 2, "rejected": 0}


def test_resolver_one_check_per_beat_no_remote_fetch_and_qa_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(visual_qa, "_VISION_MIN_INTERVAL_SEC", 0.0)
    stock_root = tmp_path / "stock"
    cfg = _fake_cfg(tmp_path, model="m1", fallback_models=())
    with _seed_catalog(stock_root, count=2):
        pass

    script_path = _make_script(tmp_path)
    ep_dir = script_path.parent
    remote_calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        remote_calls.append(str(request.url))
        return httpx.Response(500)

    http_client = httpx.Client(transport=httpx.MockTransport(_handler))
    qa_calls: list[str] = []

    def _unavail(
        path: Path, _query: str, _text: str, _cfg: AppConfig
    ) -> visual_qa.VisualQaVerdict:
        qa_calls.append(path.name)
        return visual_qa.VisualQaVerdict(
            approved=False, reason="503", source="vision_unavailable"
        )

    with StockCatalog(stock_root) as cat:
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
        asset = resolve_stock_image_for_beat(
            script.beats[0],
            cat,
            cfg,
            episode_visuals_dir=ep_dir / "visuals",
            aspect="16x9",
            min_width=1080,
            min_height=720,
            episode_used_ids=set(),
            http_client=http_client,
            enable_qa=True,
            enable_vision_qa=True,
            vision_checker=_unavail,
        )
        assert asset.provider == "local_card"
        assert len(qa_calls) == 1
        assert remote_calls == []
        assert cat.stats() == {"total": 2, "usable": 2, "rejected": 0}

        # Verified same-story asset is safe to reuse during an outage.
        verified_photo = stock_root / "cyber_policy" / "court_1.jpg"
        reused = resolve_stock_image_for_beat(
            script.beats[0],
            cat,
            cfg,
            episode_visuals_dir=ep_dir / "visuals",
            aspect="16x9",
            min_width=1080,
            min_height=720,
            episode_used_ids=set(),
            http_client=http_client,
            enable_qa=True,
            enable_vision_qa=True,
            vision_checker=_unavail,
            same_story_assets=[
                VisualAsset(
                    beat_id="beat_00",
                    local_path=str(verified_photo),
                    provider="pixabay",
                    license="Pixabay License",
                    source_url="https://pixabay.com/photos/c1/",
                    width=1920,
                    height=1080,
                    story_source_url="https://example.com/court",
                )
            ],
        )
        assert reused.provider == "pixabay"
        assert reused.local_path == str(verified_photo)

    # Full episode resolve with real VisionGate writes counters surfaced in QA.
    def _down(*_args: object, **_kwargs: object):
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(visual_qa, "check_visual_with_gemini", _down)
    # Use a real config with patched theme for card rendering.
    from src.config_loader import load_config

    real_cfg = load_config()
    cfg_with_theme = real_cfg.model_copy(
        update={
            "project_root": tmp_path,
            "env": real_cfg.env.model_copy(update={"GEMINI_API_KEY": "test-key"}),
            "channel": real_cfg.channel.model_copy(
                update={
                    "scripting": real_cfg.channel.scripting.model_copy(
                        update={"model": "m1", "fallback_models": []}
                    )
                }
            ),
        }
    )
    _, visuals_manifest, visuals_path = resolve_visuals_for_episode(
        script_path,
        cfg_with_theme,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=http_client,
        enable_qa=True,
        enable_vision_qa=True,
    )
    assert visuals_path.is_file()
    assert visuals_manifest.vision_qa_checked == 0
    assert visuals_manifest.vision_qa_cache_hits == 0
    assert visuals_manifest.vision_qa_unavailable_count == 1
    assert visuals_manifest.assets[0].provider == "local_card"

    qa_res = check_source_citations(ep_dir)
    assert qa_res.details["vision_qa_checked"] == 0
    assert qa_res.details["vision_qa_cache_hits"] == 0
    assert qa_res.details["vision_qa_unavailable_count"] == 1
    assert any("Vision QA was unavailable" in w for w in qa_res.warnings)
