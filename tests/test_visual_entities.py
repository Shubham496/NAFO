"""Tests for approved Indian entity library and foreign-country guard (F44)."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from PIL import Image

from src.schemas import ScriptBeat
from src.stock_catalog import StockCatalog
from src.visual_qa import VisualQaVerdict
from src.visuals.entities import (
    EntityLibrary,
    has_foreign_country_marker,
    has_india_marker,
)
from src.visuals.providers import StockCandidate
from src.visuals.resolver import resolve_stock_image_for_beat

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_beat(
    beat_id: str = "beat_01",
    *,
    chapter_title: str = "",
    on_screen_text: str = "",
    stock_query: str = "",
    source_url: str = "https://example.com/story",
) -> ScriptBeat:
    return ScriptBeat(
        beat_id=beat_id,
        section="story",
        story_id="story_01",
        chapter_title=chapter_title,
        narration="Sample narration line for entity test.",
        on_screen_text=on_screen_text,
        visual_type="stock_photo",
        stock_query=stock_query,
        source_url=source_url,
        on_screen_source="Example News",
    )


def _save_test_image(path: Path, size: tuple[int, int] = (1280, 720)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=(30, 80, 140)).save(path, format="JPEG")
    return path


def _make_stub_cfg(project_root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        project_root=project_root,
        env=SimpleNamespace(get_secret=lambda _key: ""),
        channel=SimpleNamespace(
            visuals=SimpleNamespace(
                min_local_pool_size=1,
                low_priority_providers=(),
            )
        ),
    )


def _make_jpeg_bytes(size: tuple[int, int] = (1280, 720)) -> bytes:
    from io import BytesIO
    from PIL import ImageDraw

    img = Image.new("RGB", size, color=(40, 90, 150))
    draw = ImageDraw.Draw(img)
    for x in range(0, size[0], 40):
        draw.rectangle(
            [x, 0, x + 20, size[1]],
            fill=((x * 7) % 255, (x * 13) % 255, (x * 19) % 255),
        )
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_default_config_loads_all_nine_entities() -> None:
    lib = EntityLibrary.from_project(PROJECT_ROOT)
    ids = {e.id for e in lib.entities}
    expected = {
        "parliament",
        "rbi",
        "supreme_court",
        "rashtrapati_bhavan",
        "isro",
        "indian_railways",
        "indian_police",
        "sebi",
        "election_commission",
    }
    assert expected.issubset(ids)


def test_rbi_and_sansad_match_and_rotate(tmp_path: Path) -> None:
    rbi_dir = tmp_path / "assets" / "entities" / "rbi"
    parl_dir = tmp_path / "assets" / "entities" / "parliament"
    rbi_1 = _save_test_image(rbi_dir / "rbi_1.jpg")
    rbi_2 = _save_test_image(rbi_dir / "rbi_2.jpg")
    parl_1 = _save_test_image(parl_dir / "sansad_1.jpg")

    lib = EntityLibrary.load(
        PROJECT_ROOT / "config" / "visual_entities.yaml",
        project_root=tmp_path,
    )

    rbi_beat_1 = _make_beat(
        "b1", chapter_title="RBI keeps repo rate steady", stock_query="central bank"
    )
    rbi_beat_2 = _make_beat(
        "b2", on_screen_text="Reserve Bank monetary update", stock_query="banking"
    )
    sansad_beat = _make_beat(
        "b3", on_screen_text="Sansad mein budget pesh", stock_query="legislature"
    )

    match_1 = lib.match_beat(rbi_beat_1)
    match_2 = lib.match_beat(rbi_beat_2)
    match_sansad = lib.match_beat(sansad_beat)

    assert match_1 is not None and match_1.entity_id == "rbi"
    assert match_2 is not None and match_2.entity_id == "rbi"
    assert match_1.asset is not None and match_2.asset is not None
    assert {Path(match_1.asset.local_path), Path(match_2.asset.local_path)} == {
        rbi_1.resolve(),
        rbi_2.resolve(),
    }
    assert match_1.asset.local_path != match_2.asset.local_path

    assert match_sansad is not None and match_sansad.entity_id == "parliament"
    assert match_sansad.asset is not None
    assert Path(match_sansad.asset.local_path) == parl_1.resolve()


def test_foreign_stories_do_not_match_generic_aliases(tmp_path: Path) -> None:
    lib = EntityLibrary.load(
        PROJECT_ROOT / "config" / "visual_entities.yaml",
        project_root=tmp_path,
    )

    uk_parl = _make_beat(
        chapter_title="UK Parliament passes new AI bill",
        stock_query="parliament building",
    )
    london_police = _make_beat(
        on_screen_text="London police investigate protest",
        stock_query="police officers",
    )
    us_sc = _make_beat(
        chapter_title="US Supreme Court hears tariff case",
        stock_query="supreme court",
    )
    indian_parl_uk_deal = _make_beat(
        chapter_title="Indian Parliament debates UK trade deal",
        stock_query="parliament",
    )
    pronoun_us = _make_beat(
        on_screen_text="Parliament tells us about the new bill",
        stock_query="parliament",
    )

    assert lib.find_entity(uk_parl) is None
    assert lib.find_entity(london_police) is None
    assert lib.find_entity(us_sc) is None
    assert not has_foreign_country_marker("Parliament tells us about the new bill")
    assert lib.find_entity(indian_parl_uk_deal) is not None
    assert lib.find_entity(indian_parl_uk_deal).id == "parliament"
    assert lib.find_entity(pronoun_us) is not None
    assert lib.find_entity(pronoun_us).id == "parliament"


def test_empty_entity_folder_logs_warning_and_requires_india_marker(
    tmp_path: Path, caplog
) -> None:
    rbi_dir = tmp_path / "assets" / "entities" / "rbi"
    rbi_dir.mkdir(parents=True)

    lib = EntityLibrary.load(
        PROJECT_ROOT / "config" / "visual_entities.yaml",
        project_root=tmp_path,
    )
    beat = _make_beat(
        chapter_title="RBI Governor addresses press",
        stock_query="RBI Mumbai headquarters",
    )

    with caplog.at_level(logging.WARNING, logger="src.visuals.entities"):
        match = lib.match_beat(beat)

    assert match is not None
    assert match.entity_id == "rbi"
    assert match.asset is None
    assert match.requires_india_marker is True
    assert "rbi" in caplog.text.lower()
    assert not has_india_marker("Generic central bank building facade")
    assert has_india_marker("Reserve Bank of India headquarters Mumbai")


def test_resolver_skips_remote_and_vision_qa_for_approved_entity(
    tmp_path: Path,
) -> None:
    img_path = _save_test_image(
        tmp_path / "assets" / "entities" / "rbi" / "rbi_hq.jpg"
    )
    lib = EntityLibrary.load(
        PROJECT_ROOT / "config" / "visual_entities.yaml",
        project_root=tmp_path,
    )
    cfg = _make_stub_cfg(tmp_path)
    beat = _make_beat(
        "beat_rbi",
        chapter_title="RBI policy update",
        stock_query="Reserve Bank of India",
    )

    with (
        StockCatalog(tmp_path / "stock") as catalog,
        httpx.Client() as client,
        patch(
            "src.visuals.resolver.fetch_remote_candidates",
            side_effect=AssertionError("remote search must be skipped"),
        ),
        patch(
            "src.visuals.resolver.run_visual_qa",
            side_effect=AssertionError("Vision QA must be skipped"),
        ),
    ):
        asset = resolve_stock_image_for_beat(
            beat,
            catalog,
            cfg,  # type: ignore[arg-type]
            episode_visuals_dir=tmp_path / "visuals",
            aspect="16x9",
            min_width=1280,
            min_height=720,
            episode_used_ids=set(),
            http_client=client,
            enable_qa=True,
            enable_vision_qa=True,
            entity_library=lib,
        )

    assert Path(asset.local_path) == img_path.resolve()
    assert asset.provider == "public_domain"
    assert asset.beat_id == "beat_rbi"


def test_resolver_blocks_remote_without_india_marker_when_folder_empty(
    tmp_path: Path, caplog
) -> None:
    (tmp_path / "assets" / "entities" / "rbi").mkdir(parents=True)
    lib = EntityLibrary.load(
        PROJECT_ROOT / "config" / "visual_entities.yaml",
        project_root=tmp_path,
    )
    cfg = _make_stub_cfg(tmp_path)
    beat = _make_beat(
        "beat_rbi_empty",
        chapter_title="RBI policy update",
        stock_query="RBI headquarters",
    )

    foreign_cand = StockCandidate(
        provider="pexels",
        provider_asset_id="9001",
        image_url="https://example.com/generic.jpg",
        source_url="https://example.com/p/9001",
        license_name="Pexels License",
        width=1280,
        height=720,
        tags="central bank building headquarters",
        title="Central bank building",
        description="Generic central bank headquarters",
    )
    india_cand = StockCandidate(
        provider="pexels",
        provider_asset_id="9002",
        image_url="https://example.com/rbi.jpg",
        source_url="https://example.com/p/9002",
        license_name="Pexels License",
        width=1280,
        height=720,
        tags="rbi mumbai india headquarters building",
        title="RBI Headquarters Mumbai India",
        description="Reserve Bank of India headquarters in Mumbai",
    )
    jpeg_bytes = _make_jpeg_bytes()
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, content=jpeg_bytes)

    def _vision_ok(_path: Path, _query: str, _text: str, _cfg) -> VisualQaVerdict:
        return VisualQaVerdict(
            approved=True,
            reason="ok",
            source="gemini_vision",
        )

    def _fake_relevance(*_args, **kwargs):
        title = kwargs.get("title", "")
        is_foreign = "central bank" in title.lower()
        return SimpleNamespace(eligible=True, score=10.0 if is_foreign else 5.0)

    with (
        caplog.at_level(logging.WARNING, logger="src.visuals.entities"),
        StockCatalog(tmp_path / "stock") as catalog,
        httpx.Client(transport=httpx.MockTransport(_handler)) as client,
        patch(
            "src.visuals.resolver.fetch_remote_candidates",
            return_value=[foreign_cand, india_cand],
        ),
        patch(
            "src.visuals.resolver.evaluate_candidate_relevance",
            side_effect=_fake_relevance,
        ),
    ):
        asset = resolve_stock_image_for_beat(
            beat,
            catalog,
            cfg,  # type: ignore[arg-type]
            episode_visuals_dir=tmp_path / "visuals",
            aspect="16x9",
            min_width=1280,
            min_height=720,
            episode_used_ids=set(),
            http_client=client,
            enable_qa=True,
            enable_vision_qa=True,
            vision_checker=_vision_ok,
            entity_library=lib,
        )

    assert "rbi" in caplog.text.lower()
    assert "https://example.com/generic.jpg" not in requested_urls
    assert "https://example.com/rbi.jpg" in requested_urls
    assert asset.provider == "pexels"
    assert asset.source_url == "https://example.com/p/9002"
