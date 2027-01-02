"""Unit tests for Task 4.2 (branded cards) and Task 4.3 (automated visual QA)."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image

from src.cards import render_beat_card
from src.config_loader import AppConfig, load_config
from src.schemas import EpisodeScript, ScriptBeat, StorySourceRef
from src.stock_catalog import StockCatalog
from src.visual_qa import (
    VisualQaVerdict,
    audit_stock_catalog,
    check_visual_with_gemini,
    inspect_image_heuristics,
)
from src.visuals import resolve_visuals_for_episode


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\nPIXABAY_API_KEY=pix-test\n",
        encoding="utf-8",
    )
    return load_config(env_file=env_file)


def _textured_photo_bytes(width: int = 1920, height: int = 1080) -> bytes:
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
    buf = io.BytesIO()
    small.resize((width, height), Image.Resampling.BILINEAR).save(buf, format="JPEG")
    return buf.getvalue()


def _greenscreen_mockup_bytes(width: int = 1920, height: int = 1080) -> bytes:
    img = Image.new("RGB", (width, height), (35, 35, 40))
    screen = Image.new("RGB", (width // 2, height // 2), (20, 235, 25))
    img.paste(screen, (width // 4, height // 4))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _flat_cartoon_bytes(width: int = 1920, height: int = 1080) -> bytes:
    img = Image.new("RGB", (width, height), (240, 245, 250))
    block = Image.new("RGB", (width // 2, height // 2), (220, 40, 40))
    img.paste(block, (width // 4, height // 4))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_render_beat_cards_16x9_and_9x16_all_variants(tmp_path: Path) -> None:
    """Task 4.2 renders chapter, headline, maroon stat, quote & timeline cards."""
    cfg = _isolated_cfg(tmp_path)
    beats = [
        ScriptBeat(
            beat_id="beat_00",
            section="intro",
            chapter_title="India-EU Trade Deal Signed",
            category="INDIA & BUSINESS",
            narration="नमस्कार।",
            on_screen_text="Historic Free Trade Pact",
            visual_type="chapter_card",
            visual_query="NAFO Daily Briefing",
            on_screen_source="NAFO - NewsAndFactsOnly",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="India-EU Trade Deal",
            category="BUSINESS",
            narration="नया समझौता लागू हुआ।",
            on_screen_text="Tariffs Cut Across Key Manufacturing Sectors",
            visual_type="headline_card",
            visual_query="trade agreement",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="India-EU Trade Deal",
            category="ECONOMY",
            narration="दो अरब लोग जुड़े।",
            on_screen_text="Combined Market Coverage",
            visual_type="stat_card",
            visual_query="economy",
            stat_value="2 Billion",
            stat_label="People Covered",
            stat_note="A quarter of global GDP",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s1",
            section="context",
            chapter_title="Rate Timeline",
            category="FINANCE",
            narration="दरों में बदलाव।",
            on_screen_text="Policy Shift",
            visual_type="stat_card",
            visual_query="timeline",
            stat_value="6.5% -> 6.25%",
            stat_note="2025 Hold 6.5% -> 2026 Cut 6.25%",
            on_screen_source="Source: RBI",
            source_url="https://example.com/1",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_04",
            story_id="s1",
            section="context",
            chapter_title="Official Quote",
            category="POLICY",
            narration="ऐतिहासिक कदम।",
            on_screen_text="A historic turning point in bilateral trade ties.",
            visual_type="quote_card",
            visual_query="quote",
            on_screen_source="Source: PIB",
            source_url="https://example.com/1",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_05",
            story_id="s1",
            section="context",
            chapter_title="3 Key Takeaways",
            category="SUMMARY",
            narration="तीन मुख्य बातें।",
            on_screen_text="What changes for you",
            visual_type="stat_card",
            visual_query="key points",
            stat_note=(
                "1. Lower import duties on electronics; "
                "2. Faster customs clearance for MSMEs; "
                "3. Phased rollout starts next quarter"
            ),
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="static",
        ),
    ]

    for preset, expected_size in (
        ("briefing_16x9", (1920, 1080)),
        ("mews_9x16", (1080, 1920)),
    ):
        for beat in beats:
            out = tmp_path / preset / f"{beat.beat_id}.png"
            w, h = render_beat_card(beat, preset, out, cfg)  # type: ignore[arg-type]
            assert (w, h) == expected_size
            assert out.is_file()
            with Image.open(out) as img:
                assert img.size == expected_size
    assert (cfg.project_root / "assets" / "brand" / "logo_badge.png").is_file()
    with Image.open(tmp_path / "briefing_16x9" / "beat_00.png") as intro_img:
        # Centered logo badge carries the Cobalt Blue badge background (#1A3FD4).
        center_band = intro_img.crop((500, 220, 1420, 440)).get_flattened_data()
        assert any(r < 50 and g < 90 and b > 180 for r, g, b in center_band)
        # Clean Deep Navy studio backdrop (#0C1747) in outer corner.
        corner_px = intro_img.getpixel((96, 96))
        assert corner_px[0] < 30 and corner_px[2] > 50
    with Image.open(tmp_path / "mews_9x16" / "beat_01.png") as hl_img:
        # IG-4: Deep Navy (#0C1747) headline fallback instead of loud bright blue.
        assert hl_img.getpixel((980, 300)) == (12, 23, 71)
        # High-contrast white source strip inside 440px safe zone (bottom y=1480).
        strip_px = hl_img.getpixel((980, 1455))
        assert strip_px == (255, 255, 255)
    with Image.open(tmp_path / "mews_9x16" / "beat_02.png") as stat_img:
        # Full-bleed Deep Navy (#0C1747) hero number card backdrop in margin.
        assert stat_img.getpixel((980, 300)) == (12, 23, 71)
        # White source strip anchored inside safe zone.
        assert stat_img.getpixel((980, 1455)) == (255, 255, 255)
    with Image.open(tmp_path / "mews_9x16" / "beat_05.png") as kp_img:
        # Full-bleed Cobalt Blue 3-key-points card with white source strip.
        assert kp_img.getpixel((980, 300)) == (26, 63, 212)
        assert kp_img.getpixel((980, 1455)) == (255, 255, 255)


def test_visual_qa_heuristics_and_gemini_vision_checks(tmp_path: Path) -> None:
    """Task 4.3 rejects green-screen mockups, cartoons, and vision mismatches."""
    good_path = tmp_path / "good_photo.jpg"
    good_path.write_bytes(_textured_photo_bytes(640, 360))
    assert inspect_image_heuristics(good_path).approved is True

    green_path = tmp_path / "greenscreen.jpg"
    green_path.write_bytes(_greenscreen_mockup_bytes(640, 360))
    green_res = inspect_image_heuristics(green_path)
    assert green_res.approved is False
    assert "green-screen" in green_res.reason

    flat_path = tmp_path / "cartoon.png"
    flat_path.write_bytes(_flat_cartoon_bytes(640, 360))
    flat_res = inspect_image_heuristics(flat_path)
    assert flat_res.approved is False
    assert flat_res.is_mockup_or_cartoon is True

    # Gemini Vision catches suspension bridge mismatch even on realistic pixels.
    cfg = _isolated_cfg(tmp_path)
    fake_payload = {
        "approved": False,
        "has_watermark": False,
        "is_mockup_or_cartoon": False,
        "matches_query": False,
        "reason": "Shows a suspension bridge instead of a concrete viaduct bridge",
    }

    class _FakeModels:
        def generate_content(self, **kwargs: object) -> object:
            return SimpleNamespace(text=json.dumps(fake_payload))

    verdict = check_visual_with_gemini(
        good_path,
        "concrete viaduct bridge",
        "New Concrete Viaduct Opens",
        cfg,
        client=SimpleNamespace(models=_FakeModels()),  # type: ignore[arg-type]
    )
    assert verdict.approved is False
    assert verdict.matches_query is False
    assert "suspension bridge" in verdict.reason


def test_visual_qa_rejects_bad_remote_in_catalog_and_picks_next(
    tmp_path: Path,
) -> None:
    """Resolver marks QA-failing downloads rejected in catalog.db & picks clean hit."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice="Puck",
        episode_title="QA Episode",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Tech Story",
                source_name="ET Tech",
                url="https://example.com/tech",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="नमस्कार।",
                on_screen_text="Daily Briefing",
                visual_type="chapter_card",
                visual_query="NAFO",
                on_screen_source="NAFO",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="Cloud Server Upgrade",
                category="TECH",
                narration="नया क्लाउड सर्वर।",
                on_screen_text="Cloud Data Center Upgrade",
                visual_type="stock_photo",
                visual_query="server rack data center",
                on_screen_source="Source: ET Tech",
                source_url="https://example.com/tech",
                motion="zoom_in",
            ),
        ],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    bad_img = _greenscreen_mockup_bytes(1920, 1080)
    good_img = _textured_photo_bytes(1920, 1080)

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "pixabay.com/api" in url:
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 901,
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                            "largeImageURL": "https://cdn.pixabay.com/bad_901.jpg",
                            "pageURL": "https://pixabay.com/photos/901/",
                            "tags": "server rack data center laptop",
                        },
                        {
                            "id": 902,
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                            "largeImageURL": "https://cdn.pixabay.com/good_902.jpg",
                            "pageURL": "https://pixabay.com/photos/902/",
                            "tags": "server rack data center hardware",
                        },
                    ]
                },
            )
        if "bad_901.jpg" in url:
            return httpx.Response(200, content=bad_img)
        if "good_902.jpg" in url:
            return httpx.Response(200, content=good_img)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))

    def _vision_ok(_path: Path, _q: str, _txt: str, _cfg: AppConfig) -> VisualQaVerdict:
        return VisualQaVerdict(approved=True, source="gemini_vision")

    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        vision_checker=_vision_ok,
    )

    # beat_00 card rendered as real PNG on disk; beat_01 skipped bad_901 -> good_902.
    assert Path(assets[0].local_path).is_file()
    assert assets[1].source_url == "https://pixabay.com/photos/902/"
    with StockCatalog(stock_root) as cat:
        assert cat.stats() == {"total": 2, "usable": 1, "rejected": 1}
        bad_rec = cat.get_by_provider_asset("pixabay", "901")
        assert bad_rec is not None and bad_rec.visual_ok is False
        assert "green-screen" in (bad_rec.reject_reason or "")

        # Standalone audit passes on the remaining usable asset.
        audit = audit_stock_catalog(stock_root, cfg, enable_vision=False)
        assert audit == {"checked": 1, "rejected": 0, "passed": 1, "unavailable": 0}

    from src.cards import format_stat_value_with_context

    assert (
        format_stat_value_with_context("17", "Years of selling from a metal suitcase")
        == "17 YEARS"
    )
    assert format_stat_value_with_context("23", "Age of the accused") == "AGE 23"
    assert format_stat_value_with_context("25% GDP", "Global share") == "25% GDP"
