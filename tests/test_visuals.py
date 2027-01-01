"""Unit tests for Stage 4 Task 4.1 diversity & subtype-aware visuals resolver."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from PIL import Image

from src.config_loader import AppConfig, load_config
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
)
from src.stock_catalog import StockCatalog
from src.visuals import (
    evaluate_candidate_relevance,
    resolve_visuals_for_episode,
)


def _jpeg_bytes(
    width: int, height: int, color: tuple[int, int, int] = (40, 80, 120)
) -> bytes:
    """Create a textured photographic JPEG byte payload for QA-passing tests."""
    small = Image.new("RGB", (64, 64))
    px = []
    br, bg, bb = color
    for y in range(64):
        for x in range(64):
            r = max(0, min(255, br + (x * 2) - (y % 5) * 6))
            g = max(0, min(255, bg + y + (x % 7) * 5))
            b = max(0, min(255, bb + ((x + y) // 2) + ((x * y) % 9) * 4))
            px.append((r, g, b))
    small.putdata(px)
    img = small.resize((width, height), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n"
        "PIXABAY_API_KEY=pix-test-key\n"
        "UNSPLASH_ACCESS_KEY=uns-test-key\n",
        encoding="utf-8",
    )
    return load_config(env_file=env_file)


def _make_script(
    *,
    approved: bool = True,
    style_preset: str = "briefing_16x9",
    beats: list[ScriptBeat] | None = None,
) -> EpisodeScript:
    default_beats = beats or [
        ScriptBeat(
            beat_id="beat_00",
            section="intro",
            chapter_title="Intro",
            narration="नमस्कार आज की बड़ी खबरें।",
            on_screen_text="Daily Briefing",
            visual_type="chapter_card",
            visual_query="NAFO Daily Briefing",
            on_screen_source="NAFO",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Concrete Viaduct Bridge Opened",
            category="INFRA",
            narration="नया कंक्रीट पुल आज यातायात के लिए खोल दिया गया।",
            on_screen_text="New Concrete Viaduct Bridge Opens",
            visual_type="stock_photo",
            visual_query="concrete highway viaduct bridge",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/bridge",
            motion="zoom_in",
        ),
    ]
    return EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=approved,
        style_preset=style_preset,  # type: ignore[arg-type]
        language_mode="hi_audio_en_text",
        voice="Puck",
        episode_title="Infrastructure Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Concrete Viaduct Opens",
                source_name="The Hindu",
                url="https://example.com/bridge",
            )
        ],
        beats=default_beats,
    )


def test_subtype_relevance_rejects_suspension_for_concrete_and_mockups() -> None:
    """Concrete bridge queries must reject suspension bridges & mockups."""
    q = "concrete highway viaduct bridge"

    bad_suspension = evaluate_candidate_relevance(
        q, "golden gate suspension bridge sunset cables"
    )
    assert bad_suspension.eligible is False
    assert "subtype conflict" in bad_suspension.reason

    bad_mockup = evaluate_candidate_relevance(
        q, "concrete bridge green screen mockup vector"
    )
    assert bad_mockup.eligible is False
    assert "disallowed" in bad_mockup.reason

    generic_ok = evaluate_candidate_relevance(q, "highway bridge road infrastructure")
    concrete_ok = evaluate_candidate_relevance(
        q, "concrete viaduct highway bridge pillars"
    )
    assert generic_ok.eligible is True
    assert concrete_ok.eligible is True
    assert concrete_ok.score > generic_ok.score


def test_pool_diversity_fetches_fresh_when_local_pool_too_small(tmp_path: Path) -> None:
    """When < min_local_pool_size eligible local photos exist, fetch fresh stock."""
    cfg = _isolated_cfg(tmp_path)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={"min_local_pool_size": 3}
                    )
                }
            )
        }
    )
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    # Seed only 1 already-used concrete bridge photo (below min_local_pool_size=5).
    with StockCatalog(stock_root) as cat:
        p1 = cat.target_path("infra", "concrete bridge", 1920, 1080, "pixabay", "10")
        p1.write_bytes(_jpeg_bytes(1920, 1080))
        rec1 = cat.register_asset(
            provider="pixabay",
            provider_asset_id="10",
            category="infra",
            rel_path=p1.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="concrete highway bridge road",
            query="concrete highway viaduct bridge",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/10/",
        )
        cat.mark_used(rec1.id)

    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True).model_dump_json(indent=2), encoding="utf-8"
    )

    api_calls: list[str] = []
    fresh_img = _jpeg_bytes(1920, 1080, (20, 120, 60))

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        api_calls.append(url)
        if "pixabay.com/api" in url:
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 201,
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                            "largeImageURL": "https://cdn.pixabay.com/img_201.jpg",
                            "pageURL": "https://pixabay.com/photos/201/",
                            "tags": "suspension bridge golden gate cables",
                        },
                        {
                            "id": 202,
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                            "largeImageURL": "https://cdn.pixabay.com/img_202.jpg",
                            "pageURL": "https://pixabay.com/photos/202/",
                            "tags": "concrete viaduct highway bridge pillars",
                        },
                    ]
                },
            )
        if "img_202.jpg" in url:
            return httpx.Response(200, content=fresh_img)
        return httpx.Response(404, json={})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, visuals_manifest, visuals_path = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )

    assert any("pixabay.com/api" in u for u in api_calls)
    stock_asset = next(a for a in assets if a.beat_id == "beat_01")
    # Must pick the concrete viaduct (202), NOT suspension (201) and NOT rotate (10).
    assert stock_asset.source_url == "https://pixabay.com/photos/202/"
    assert Path(stock_asset.local_path).is_file()
    assert visuals_path == ep_dir / "visuals" / "visuals.json"
    assert not (ep_dir / "manifest.json").exists()
    with StockCatalog(stock_root) as cat:
        assert cat.stats()["usable"] == 2
        assert len(visuals_manifest.assets) == 2


def test_local_pool_used_without_api_when_diverse_and_preserves_audio(
    tmp_path: Path,
) -> None:
    """When >= 5 distinct local matches exist, reuse LRU locally and keep audio."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    with StockCatalog(stock_root) as cat:
        for idx in range(6):
            pid = str(500 + idx)
            p = cat.target_path("infra", "concrete bridge", 1920, 1080, "pixabay", pid)
            p.write_bytes(_jpeg_bytes(1920, 1080))
            rec = cat.register_asset(
                provider="pixabay",
                provider_asset_id=pid,
                category="infra",
                rel_path=p.relative_to(stock_root).as_posix(),
                width=1920,
                height=1080,
                tags="concrete viaduct highway bridge",
                query="concrete highway viaduct bridge",
                license_name="Pixabay Content License",
                source_url=f"https://pixabay.com/photos/{pid}/",
            )
            cat.mark_used(rec.id)
        # Wait: simulate cooldown passed for id=500 by setting old last_used_at
        cat._conn.execute(
            "UPDATE stock_assets SET last_used_at = '2026-12-01T00:00:00+00:00'"
        )
        cat._conn.commit()

    # Pre-seed Stage 3 audio/timings.json; Stage 4 must leave it untouched.
    audio_dir = ep_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    timings_path = audio_dir / "timings.json"
    pre_timings_raw = json.dumps({"schema_version": 2, "sentinel": "keep"}, indent=2)
    timings_path.write_text(pre_timings_raw, encoding="utf-8")

    # Create two beats requesting the same query; both must get distinct assets.
    beats = _make_script(approved=True).beats
    beats.append(
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="Concrete Viaduct Bridge Opened",
            category="INFRA",
            narration="इससे यात्रा का समय आधा हो जाएगा।",
            on_screen_text="Travel Time Cut in Half",
            visual_type="stock_photo",
            visual_query="concrete highway viaduct bridge",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/bridge",
            motion="pan_left",
        )
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True, beats=beats).model_dump_json(indent=2),
        encoding="utf-8",
    )

    remote_called = False

    def _fail_if_called(request: httpx.Request) -> httpx.Response:
        nonlocal remote_called
        remote_called = True
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(_fail_if_called))
    assets, visuals_manifest, visuals_path = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )

    assert remote_called is False
    b1 = next(a for a in assets if a.beat_id == "beat_01")
    b2 = next(a for a in assets if a.beat_id == "beat_02")
    assert b1.source_url != b2.source_url
    assert b1.catalog_asset_id is not None
    assert b2.catalog_asset_id is not None
    assert Path(b1.local_path).resolve().is_relative_to(stock_root.resolve())
    assert Path(b2.local_path).resolve().is_relative_to(stock_root.resolve())
    assert list((ep_dir / "visuals").glob("*.jpg")) == []
    assert visuals_path.is_file()
    assert len(visuals_manifest.assets) == 3
    assert timings_path.read_text(encoding="utf-8") == pre_timings_raw
    assert not (ep_dir / "manifest.json").exists()


def test_public_domain_commons_named_bridge_and_license_filter(
    tmp_path: Path,
) -> None:
    """Named bridge tries Wikimedia Commons, rejects NC/Fair Use, accepts CC-BY-SA."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Chenab Rail Bridge Arch Completed",
            category="INFRA",
            narration="चिनाब रेल ब्रिज का आर्च कार्य पूरा हो गया है।",
            on_screen_text="Chenab Rail Bridge Arch Completed",
            visual_type="stock_photo",
            visual_query="Chenab Rail Bridge steel arch",
            on_screen_source="Source: PIB",
            source_url="https://example.com/chenab",
            motion="zoom_in",
        )
    ]
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True, beats=beats).model_dump_json(indent=2),
        encoding="utf-8",
    )

    valid_img = _jpeg_bytes(1920, 1080)

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "commons.wikimedia.org" in url:
            payload = {
                "query": {
                    "pages": {
                        "11": {
                            "title": "File:Chenab_NonCommercial.jpg",
                            "imageinfo": [
                                {
                                    "mime": "image/jpeg",
                                    "width": 1920,
                                    "height": 1080,
                                    "url": "https://upload.wikimedia.org/nc.jpg",
                                    "descriptionurl": (
                                        "https://commons.wikimedia.org/wiki/File:NC"
                                    ),
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY-NC 4.0"},
                                    },
                                }
                            ],
                        },
                        "12": {
                            "title": "File:Chenab_Rail_Bridge_Arch.jpg",
                            "imageinfo": [
                                {
                                    "mime": "image/jpeg",
                                    "width": 1920,
                                    "height": 1080,
                                    "thumburl": (
                                        "https://upload.wikimedia.org/chenab_arch.jpg"
                                    ),
                                    "descriptionurl": (
                                        "https://commons.wikimedia.org/wiki/"
                                        "File:Chenab_Arch"
                                    ),
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                        "ImageDescription": {
                                            "value": (
                                                "Chenab Rail Bridge steel arch "
                                                "in Jammu"
                                            )
                                        },
                                    },
                                }
                            ],
                        },
                    }
                }
            }
            return httpx.Response(200, content=json.dumps(payload).encode("utf-8"))
        if "chenab_arch.jpg" in url:
            return httpx.Response(200, content=valid_img)
        return httpx.Response(200, json={"hits": [], "results": []})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )

    assert len(assets) == 1
    assert assets[0].provider == "public_domain"
    assert "CC BY-SA 4.0" in assets[0].license
    assert assets[0].source_url == "https://commons.wikimedia.org/wiki/File:Chenab_Arch"
    assert assets[0].catalog_asset_id is not None
    assert Path(assets[0].local_path).is_file()
    assert Path(assets[0].local_path).resolve().is_relative_to(stock_root.resolve())
    assert list((ep_dir / "visuals").glob("*.jpg")) == []


def test_resolve_visuals_enforces_approval_gate(tmp_path: Path) -> None:
    """Stage 4 must refuse unapproved scripts unless allow_unapproved=True."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=False).model_dump_json(indent=2), encoding="utf-8"
    )

    with pytest.raises(PermissionError, match="not approved"):
        resolve_visuals_for_episode(
            script_path, cfg, output_dir=ep_dir, stock_root=tmp_path / "stock"
        )

    # Reject matrix/green code screens and allow OGL/GODL government licenses.
    from src.visuals import _is_safe_commons_license, should_try_public_domain

    bad_matrix = evaluate_candidate_relevance(
        "cyber security office", "glowing green matrix code binary"
    )
    assert bad_matrix.eligible is False
    assert _is_safe_commons_license("OGL 3.0") is True
    assert _is_safe_commons_license("GODL-India") is True
    named_beat = ScriptBeat(
        beat_id="beat_named",
        story_id="s1",
        section="story",
        chapter_title="Japan Defense Update",
        narration="जापान अपडेट।",
        on_screen_text="Japan Ministry Sets Defense Target",
        visual_type="stock_photo",
        visual_query="modern parliament building",
        on_screen_source="Source: The Hindu",
        source_url="https://example.com/jp",
    )
    pd_q = should_try_public_domain(named_beat)
    assert pd_q is not None and "japan" in pd_q.lower()

    bad_glass = evaluate_candidate_relevance(
        "office building",
        "clear glass building interior modern skyscraper",
        story_context="Tribal Youth Arrested for Wildlife Hunting in Jharkhand",
    )
    assert bad_glass.eligible is False


def test_longer_story_switches_images_while_allowing_cross_story_relevant_reuse(
    tmp_path: Path,
) -> None:
    """Longer stories never repeat inside one story; other stories may reuse."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)

    # Seed 2 relevant concrete bridge assets (both already used previously).
    with StockCatalog(stock_root) as cat:
        for pid in ("701", "702"):
            p = cat.target_path("infra", "concrete bridge", 1920, 1080, "pixabay", pid)
            p.write_bytes(_jpeg_bytes(1920, 1080))
            rec = cat.register_asset(
                provider="pixabay",
                provider_asset_id=pid,
                category="infra",
                rel_path=p.relative_to(stock_root).as_posix(),
                width=1920,
                height=1080,
                tags="concrete viaduct highway bridge pillars",
                query="concrete highway viaduct bridge",
                license_name="Pixabay Content License",
                source_url=f"https://pixabay.com/photos/{pid}/",
            )
            cat.mark_used(rec.id)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Concrete Viaduct Opens",
            category="INFRA",
            narration="कंक्रीट पुल खुला।",
            on_screen_text="Viaduct Opens",
            visual_type="stock_photo",
            visual_query="concrete highway viaduct bridge",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/bridge",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="Concrete Viaduct Opens",
            category="INFRA",
            narration="ट्रैफिक आधा होगा।",
            on_screen_text="Traffic Cut in Half",
            visual_type="stock_photo",
            visual_query="concrete highway viaduct bridge",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/bridge",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s2",
            section="story",
            chapter_title="Second Highway Viaduct",
            category="INFRA",
            narration="दूसरा हाइवे कॉरिडोर।",
            on_screen_text="Second Corridor Approved",
            visual_type="stock_photo",
            visual_query="concrete highway viaduct bridge",
            on_screen_source="Source: PIB",
            source_url="https://example.com/corridor",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=True,
        episode_title="Infra Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Bridge 1",
                source_name="The Hindu",
                url="https://example.com/bridge",
            ),
            StorySourceRef(
                story_id="s2",
                title="Bridge 2",
                source_name="PIB",
                url="https://example.com/corridor",
            ),
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    # Simulate remote API returning nothing so fallback must rely on local catalog.
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"hits": [], "results": []})
        )
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )

    by_id = {a.beat_id: a for a in assets}
    assert by_id["beat_01"].source_url != by_id["beat_02"].source_url
    assert by_id["beat_01"].provider == "pixabay"
    assert by_id["beat_02"].provider == "pixabay"
    # Story s2 can reuse a relevant local photo rather than falling back to local_card.
    assert by_id["beat_03"].provider == "pixabay"


def test_relevant_used_description_beats_unused_generic_asset(tmp_path: Path) -> None:
    """A well-matched used photo with a description beats a new generic photo."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-22"
    ep_dir.mkdir(parents=True)

    with StockCatalog(stock_root) as cat:
        p_used = cat.target_path(
            "cyber_policy", "parliament", 1920, 1080, "pixabay", "801"
        )
        p_used.write_bytes(_jpeg_bytes(1920, 1080))
        rec_used = cat.register_asset(
            provider="pixabay",
            provider_asset_id="801",
            category="cyber_policy",
            rel_path=p_used.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="architecture, building",
            description=(
                "Sandstone circular Indian Parliament House exterior in New Delhi "
                "with pillars and national flag."
            ),
            query="indian parliament building",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/801/",
        )
        for _ in range(4):
            cat.mark_used(rec_used.id)

        p_new = cat.target_path(
            "cyber_policy", "building", 1920, 1080, "unsplash", "802"
        )
        p_new.write_bytes(_jpeg_bytes(1920, 1080, (60, 60, 100)))
        cat.register_asset(
            provider="unsplash",
            provider_asset_id="802",
            category="cyber_policy",
            rel_path=p_new.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="building, exterior",
            description="Generic commercial office building exterior.",
            query="government building",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/802",
        )

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Parliament Winter Session",
            category="INDIA",
            narration="Parliament mein naya bill pass hua.",
            on_screen_text="Parliament Passes NCT 2026 Bill",
            visual_type="stock_photo",
            visual_query="indian parliament building exterior delhi",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/parliament",
        )
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 22),
        approved=True,
        episode_title="Parliament Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Parliament Passes Bill",
                source_name="The Hindu",
                url="https://example.com/parliament",
            )
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    client = httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(500))
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )
    assert len(assets) == 1
    assert assets[0].source_url == "https://pixabay.com/photos/801/"


def test_generic_single_token_overlap_fails_closed_to_local_card(
    tmp_path: Path,
) -> None:
    """Reject generic overlaps & mismatched local descriptions; fall back to card."""
    # Exact mismatches caught in 2026-12-26 video review.
    assert (
        evaluate_candidate_relevance(
            "indian president award ceremony",
            "indian bank accounts frozen currency notes",
            description="Reserve Bank of India banknote stack",
        ).eligible
        is False
    )
    assert (
        evaluate_candidate_relevance(
            "underwater drone technology",
            "parent child technology screen time digital",
            description="A small child holding a smartphone",
        ).eligible
        is False
    )
    assert (
        evaluate_candidate_relevance(
            "rooftop solar panels residential house",
            "large luxury farmhouse compound wall lakefront",
            description="Luxury house interior with bathtub",
        ).eligible
        is False
    )
    assert (
        evaluate_candidate_relevance(
            "indian election ballot box",
            "indian currency notes bundles stack",
        ).eligible
        is False
    )
    assert (
        evaluate_candidate_relevance(
            "remote mountain coal mine area",
            "people working in laboratory research",
        ).eligible
        is False
    )

    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-26"
    ep_dir.mkdir(parents=True)

    # Seed a cached photo with a non-empty description that overlaps superficially
    # but fails beat-level Vision QA; must NOT skip Vision QA and must emit card.
    with StockCatalog(stock_root) as cat:
        p = cat.target_path("tech_ai", "underwater drone", 1920, 1080, "pixabay", "901")
        p.write_bytes(_jpeg_bytes(1920, 1080))
        cat.register_asset(
            provider="pixabay",
            provider_asset_id="901",
            category="tech_ai",
            rel_path=p.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="underwater drone ocean navy",
            description="Vintage alarm clock resting on a wooden shelf.",
            query="underwater drone ocean",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/901/",
        )

    from src.visual_qa import VisualQaVerdict

    vision_calls = 0

    def _reject_mismatch(
        _path: Path, _query: str, _on_screen: str, _cfg: AppConfig
    ) -> VisualQaVerdict:
        nonlocal vision_calls
        vision_calls += 1
        return VisualQaVerdict(
            approved=False,
            matches_query=False,
            reason="photo shows alarm clock, not underwater drone",
            source="gemini_vision",
        )

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="DRDO Underwater Vehicle",
            category="INDIA",
            narration="DRDO naya underwater vehicle bana raha hai.",
            on_screen_text="DRDO Develops Underwater Vehicle",
            visual_type="stock_photo",
            visual_query="underwater drone ocean",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/drdo",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="DRDO Underwater Vehicle",
            category="INDIA",
            narration="Isme high endurance capability hogi.",
            on_screen_text="High Endurance Vehicle",
            visual_type="stat_card",
            visual_query="underwater drone ocean",
            stat_value="200 km",
            stat_label="Target Range",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/drdo",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 26),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="DRDO Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="DRDO AUV",
                source_name="The Hindu",
                url="https://example.com/drdo",
            )
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"hits": [], "results": []})
        )
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=True,
        vision_checker=_reject_mismatch,
    )
    by_id = {a.beat_id: a for a in assets}
    assert vision_calls >= 1
    assert by_id["beat_01"].provider == "local_card"
    assert Path(by_id["beat_01"].local_path).is_file()
    # stat_card must stay a clean card in briefing_16x9 instead of forcing a photo.
    assert by_id["beat_02"].provider == "local_card"
    assert Path(by_id["beat_02"].local_path).is_file()


def test_local_filename_cannot_spoof_relevance_when_tags_or_desc_exist(
    tmp_path: Path,
) -> None:
    """Mislabeled local filenames must not match queries when tags/desc disagree."""
    from src.visuals import _filter_local_records

    stock_root = tmp_path / "stock"
    for cat in ("infra", "cyber_policy"):
        (stock_root / cat).mkdir(parents=True)

    milford = stock_root / "infra" / "infra__indian-police-station__pixabay_100274.jpg"
    handcuffs = (
        stock_root
        / "cyber_policy"
        / "cyber_policy__police-custody-handcuffs__pixabay_2122376.jpg"
    )
    milford.write_bytes(b"img")
    handcuffs.write_bytes(b"img")

    catalog = StockCatalog(stock_root / "catalog.db")
    try:
        r1 = catalog.register_asset(
            provider="pixabay",
            provider_asset_id="100274",
            category="infra",
            rel_path="infra/infra__indian-police-station__pixabay_100274.jpg",
            width=1920,
            height=1080,
            tags="milford, massachusetts, police, building, flag, american-flag",
            query="indian flag on building",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/100274",
            description=(
                "Photo showing the Milford Police Headquarters in the United States."
            ),
        )
        r2 = catalog.register_asset(
            provider="pixabay",
            provider_asset_id="2122376",
            category="cyber_policy",
            rel_path=(
                "cyber_policy/"
                "cyber_policy__police-custody-handcuffs__pixabay_2122376.jpg"
            ),
            width=1920,
            height=1080,
            tags="handcuff, arrest, detention, police, security, investigation",
            query="cyber security analyst working",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/2122376",
            description="Person in police custody wearing handcuffs.",
        )
    finally:
        catalog.close()

    assert _filter_local_records([r1], "indian flag on building", stock_root) == []
    assert (
        _filter_local_records([r2], "cyber security analyst working", stock_root) == []
    )


def test_relevance_rejects_framing_words_and_missing_place_nouns() -> None:
    """Framing noise ('close up') and missing place nouns must not spoof matches."""
    duck = evaluate_candidate_relevance(
        "electronic voting machine close up",
        "mallard, duck, bird, animal, beak, bill, close up",
        description="A close-up photograph of a male mallard duck with a yellow bill.",
    )
    assert duck.eligible is False

    broom = evaluate_candidate_relevance(
        "indian city municipal building",
        "sweeper, broom, brush, bristle, cleaning, yellow, street, municipal",
        description=(
            "A close-up view of a yellow and black municipal street sweeper brush."
        ),
    )
    assert broom.eligible is False
    assert "structural building/place" in broom.reason

    real_hall = evaluate_candidate_relevance(
        "indian city municipal building",
        "municipal, city hall, architecture, building, facade",
        description="Exterior view of a municipal building facade.",
    )
    assert real_hall.eligible is True


def test_stock_search_and_download_run_concurrently_and_keep_sqlite_main_thread(
    tmp_path: Path,
) -> None:
    """Provider searches and downloads overlap while catalog stays main-thread."""
    import threading

    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n"
        "PIXABAY_API_KEY=pix-key\n"
        "UNSPLASH_ACCESS_KEY=uns-key\n"
        "PEXELS_API_KEY=pex-key\n",
        encoding="utf-8",
    )
    cfg = load_config(env_file=env_file)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={"enable_public_domain_search": False}
                    )
                }
            )
        }
    )
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-27"
    ep_dir.mkdir(parents=True)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Solar Power Plant Expansion",
            category="ENERGY",
            narration="Solar power plant ki capacity badhai ja rahi hai.",
            on_screen_text="Solar Power Plant Expansion",
            visual_type="stock_photo",
            visual_query="solar power plant panels",
            on_screen_source="Source: PIB",
            source_url="https://example.com/solar",
        )
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 27),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Solar Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Solar Plant",
                source_name="PIB",
                url="https://example.com/solar",
            )
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    search_barrier = threading.Barrier(3, timeout=3.0)
    download_barrier = threading.Barrier(2, timeout=3.0)
    img_bytes = _jpeg_bytes(1920, 1080, (240, 190, 40))

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "pixabay.com/api" in url:
            search_barrier.wait()
            return httpx.Response(429, json={"error": "rate limit"})
        if "api.unsplash.com/search/photos" in url:
            search_barrier.wait()
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u_solar",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"full": "https://cdn.example.com/u_solar.jpg"},
                            "links": {"html": "https://unsplash.com/photos/u_solar"},
                            "alt_description": "solar power plant panels array",
                        }
                    ]
                },
            )
        if "api.pexels.com/v1/search" in url:
            search_barrier.wait()
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 909,
                            "width": 1920,
                            "height": 1080,
                            "url": "https://pexels.com/photo/909",
                            "src": {"original": "https://cdn.example.com/p_solar.jpg"},
                            "alt": "solar power plant panels field",
                        }
                    ]
                },
            )
        if "u_solar.jpg" in url or "p_solar.jpg" in url:
            download_barrier.wait()
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
        max_workers=4,
    )

    assert len(assets) == 1
    # Priority order kept: Unsplash precedes Pexels even when Pixabay hits 429.
    assert assets[0].provider == "unsplash"
    assert assets[0].source_url == "https://unsplash.com/photos/u_solar"
    with StockCatalog(stock_root) as cat:
        assert cat.stats()["usable"] == 1


def test_prefers_same_story_verified_photo_over_text_cards_keeps_stat_and_outro(
    tmp_path: Path,
) -> None:
    """Task 8.4: non-stat story/context beats reuse verified story photo, not cards."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-27"
    ep_dir.mkdir(parents=True)

    with StockCatalog(stock_root) as cat:
        p1 = cat.target_path("infra", "metro viaduct", 1920, 1080, "pixabay", "951")
        p1.write_bytes(_jpeg_bytes(1920, 1080, (30, 90, 150)))
        rec1 = cat.register_asset(
            provider="pixabay",
            provider_asset_id="951",
            category="infra",
            rel_path=p1.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="metro rail viaduct concrete pillars bridge",
            description="Elevated concrete metro rail viaduct corridor.",
            query="metro rail viaduct concrete",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/951/",
        )
        cat.mark_used(rec1.id)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="City Metro Viaduct Trial Run",
            category="INFRA",
            narration="Metro viaduct ka trial run shuru hua.",
            on_screen_text="Metro Viaduct Trial Begins",
            visual_type="stock_photo",
            visual_query="metro rail viaduct concrete",
            on_screen_source="Source: PIB",
            source_url="https://example.com/metro",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="City Metro Viaduct Trial Run",
            category="INFRA",
            narration="Officials ne safety checks ki baat kahi.",
            on_screen_text="Safety Checks On Track",
            visual_type="quote_card",
            on_screen_source="Source: PIB",
            source_url="https://example.com/metro",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s1",
            section="context",
            chapter_title="City Metro Viaduct Trial Run",
            category="INFRA",
            narration="Agle mahine passenger service expected hai.",
            on_screen_text="Passenger Service Next Month",
            visual_type="headline_card",
            on_screen_source="Source: PIB",
            source_url="https://example.com/metro",
        ),
        ScriptBeat(
            beat_id="beat_04",
            story_id="s1",
            section="context",
            chapter_title="City Metro Viaduct Trial Run",
            category="INFRA",
            narration="Total corridor length 18 km hai.",
            on_screen_text="Corridor Length",
            visual_type="stat_card",
            stat_value="18 km",
            stat_label="Elevated Corridor",
            on_screen_source="Source: PIB",
            source_url="https://example.com/metro",
        ),
        ScriptBeat(
            beat_id="beat_05",
            story_id="s2",
            section="story",
            chapter_title="Deep Sea Observatory Probe",
            category="SCIENCE",
            narration="Nayi deep sea probe launch hui.",
            on_screen_text="Deep Sea Probe Launched",
            visual_type="stock_photo",
            visual_query="deep sea research submersible",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/sea",
        ),
        ScriptBeat(
            beat_id="beat_06",
            section="outro",
            chapter_title="Closing",
            narration="Kal milte hain.",
            on_screen_text="NAFO Daily Briefing",
            visual_type="chapter_card",
            on_screen_source="NAFO",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 27),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Metro Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Metro Trial",
                source_name="PIB",
                url="https://example.com/metro",
            ),
            StorySourceRef(
                story_id="s2",
                title="Deep Sea Probe",
                source_name="The Hindu",
                url="https://example.com/sea",
            ),
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"hits": [], "results": []})
        )
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )
    by_id = {a.beat_id: a for a in assets}
    assert by_id["beat_01"].provider == "pixabay"
    # Task 12.3: cap same-story reuse at MAX_SAME_STORY_ASSET_USES (2 total uses),
    # so beat_02 reuses s1's verified photo and beat_03 fails closed to local_card.
    assert by_id["beat_02"].provider == "pixabay"
    assert by_id["beat_02"].catalog_asset_id == by_id["beat_01"].catalog_asset_id
    assert by_id["beat_03"].provider == "local_card"
    # stat_card and outro stay full-screen branded cards.
    assert by_id["beat_04"].provider == "local_card"
    assert by_id["beat_06"].provider == "local_card"
    # Unrelated story s2 with no verified match still fails closed to local_card.
    assert by_id["beat_05"].provider == "local_card"


def test_cross_beat_remote_prefetch_is_concurrent_skips_local_hits_and_deterministic(
    tmp_path: Path,
) -> None:
    """Task 10.11: local-miss beats prefetch concurrently; results match sequential."""
    import threading

    cfg = _isolated_cfg(tmp_path)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={
                            "enable_public_domain_search": False,
                            "min_local_pool_size": 1,
                        }
                    )
                }
            )
        }
    )

    # Seed one local hit (beat_local) so we also verify it is NOT remotely fetched.
    def _seed(root: Path) -> None:
        with StockCatalog(root) as cat:
            p = cat.target_path("infra", "metro train", 1920, 1080, "pixabay", "700")
            p.write_bytes(_jpeg_bytes(1920, 1080, (25, 70, 120)))
            cat.register_asset(
                provider="pixabay",
                provider_asset_id="700",
                category="infra",
                rel_path=p.relative_to(root).as_posix(),
                width=1920,
                height=1080,
                tags="metro train station commuter rail",
                description="Modern metro train arriving at station.",
                query="metro train station",
                license_name="Pixabay Content License",
                source_url="https://pixabay.com/photos/700/",
            )

    beats = [
        ScriptBeat(
            beat_id="beat_local",
            story_id="s1",
            section="story",
            chapter_title="Metro Update",
            category="INFRA",
            narration="Metro service update.",
            on_screen_text="Metro Service Expanded",
            visual_type="stock_photo",
            visual_query="metro train station",
            on_screen_source="Source: PIB",
            source_url="https://example.com/s1",
        ),
        ScriptBeat(
            beat_id="beat_miss_a",
            story_id="s2",
            section="story",
            chapter_title="Solar Plant Update",
            category="ENERGY",
            narration="Solar plant update.",
            on_screen_text="Solar Plant Opens",
            visual_type="stock_photo",
            visual_query="solar panel farm desert",
            on_screen_source="Source: PIB",
            source_url="https://example.com/s2",
        ),
        ScriptBeat(
            beat_id="beat_miss_b",
            story_id="s3",
            section="story",
            chapter_title="Cargo Port Update",
            category="ECONOMY",
            narration="Cargo port update.",
            on_screen_text="Cargo Port Record",
            visual_type="stock_photo",
            visual_query="shipping container port crane",
            on_screen_source="Source: PIB",
            source_url="https://example.com/s3",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 28),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Prefetch Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Metro",
                source_name="PIB",
                url="https://example.com/s1",
            ),
            StorySourceRef(
                story_id="s2",
                title="Solar",
                source_name="PIB",
                url="https://example.com/s2",
            ),
            StorySourceRef(
                story_id="s3",
                title="Port",
                source_name="PIB",
                url="https://example.com/s3",
            ),
        ],
        beats=beats,
    )
    img_a = _jpeg_bytes(1920, 1080, (200, 150, 40))
    img_b = _jpeg_bytes(1920, 1080, (40, 120, 180))

    def _run_mode(name: str, workers: int, use_barrier: bool):
        ep_dir = tmp_path / name / "output"
        ep_dir.mkdir(parents=True)
        script_path = ep_dir / "script.json"
        script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        stock_root = tmp_path / name / "stock"
        _seed(stock_root)
        # Only parallel mode can pass a 2-thread barrier across beat_miss_a & b.
        barrier = threading.Barrier(2, timeout=5.0) if use_barrier else None
        local_remote_hits: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            q = request.url.params.get("query") or request.url.params.get("q") or ""
            if "metro" in q:
                local_remote_hits.append(url)
            if "api.unsplash.com/search/photos" in url:
                if "solar" in q:
                    if barrier is not None:
                        barrier.wait()
                    return httpx.Response(
                        200,
                        json={
                            "results": [
                                {
                                    "id": "u_solar_1",
                                    "width": 1920,
                                    "height": 1080,
                                    "urls": {"full": "https://cdn.example.com/a.jpg"},
                                    "links": {"html": "https://unsplash.com/p/a"},
                                    "alt_description": "solar panel farm desert",
                                }
                            ]
                        },
                    )
                if "container" in q:
                    if barrier is not None:
                        barrier.wait()
                    return httpx.Response(
                        200,
                        json={
                            "results": [
                                {
                                    "id": "u_port_1",
                                    "width": 1920,
                                    "height": 1080,
                                    "urls": {"full": "https://cdn.example.com/b.jpg"},
                                    "links": {"html": "https://unsplash.com/p/b"},
                                    "alt_description": "shipping container port crane",
                                }
                            ]
                        },
                    )
            if "pixabay.com/api" in url:
                return httpx.Response(200, json={"hits": []})
            if url.endswith("/a.jpg"):
                return httpx.Response(200, content=img_a)
            if url.endswith("/b.jpg"):
                return httpx.Response(200, content=img_b)
            return httpx.Response(404)

        client = httpx.Client(transport=httpx.MockTransport(_handler))
        assets, _, _ = resolve_visuals_for_episode(
            script_path,
            cfg,
            output_dir=ep_dir,
            stock_root=stock_root,
            http_client=client,
            enable_vision_qa=False,
            max_workers=workers,
        )
        assert local_remote_hits == []
        return [(a.beat_id, a.provider, str(a.source_url)) for a in assets]

    seq = _run_mode("seq", workers=1, use_barrier=False)
    par = _run_mode("par", workers=4, use_barrier=True)
    assert par == seq
    assert par == [
        ("beat_local", "pixabay", "https://pixabay.com/photos/700/"),
        ("beat_miss_a", "unsplash", "https://unsplash.com/p/a"),
        ("beat_miss_b", "unsplash", "https://unsplash.com/p/b"),
    ]


def test_wikimedia_download_sends_user_agent_and_falls_back_when_pd_fails(
    tmp_path: Path,
) -> None:
    """Wikimedia downloads send User-Agent and failed PD slots keep stock fallbacks."""
    from src.visuals.providers import WIKIMEDIA_USER_AGENT

    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "ep"
    ep_dir.mkdir(parents=True)
    stock_root = tmp_path / "stock"
    beat = ScriptBeat(
        beat_id="beat_pd",
        story_id="s_pd",
        section="story",
        chapter_title="Parliament Building Update",
        category="INDIA",
        narration="New Delhi mein parliament session shuru hua.",
        on_screen_text="Parliament Session Begins",
        visual_type="stock_photo",
        stock_query="parliament building india",
        on_screen_source="Source: The Hindu",
        source_url="https://example.com/parl",
        motion="zoom_in",
    )
    script = EpisodeScript(
        run_date=date(2026, 12, 31),
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        episode_title="Parliament Update",
        approved=True,
        stories_used=[
            StorySourceRef(
                story_id="s_pd",
                title="Parliament Building Update",
                source_name="The Hindu",
                url="https://example.com/parl",
            )
        ],
        beats=[beat],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    pd_ua_headers: list[str] = []
    fallback_bytes = _jpeg_bytes(1920, 1080)

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "commons.wikimedia.org/w/api.php" in url:
            pages = {}
            for i in range(6):
                pages[str(900 + i)] = {
                    "pageid": 900 + i,
                    "title": f"File:Parliament Building New Delhi {i}.jpg",
                    "imageinfo": [
                        {
                            "width": 1920,
                            "height": 1280,
                            "mime": "image/jpeg",
                            "url": f"https://upload.wikimedia.org/test_{i}.jpg",
                            "descriptionurl": (
                                f"https://commons.wikimedia.org/wiki/File:P{i}.jpg"
                            ),
                            "extmetadata": {
                                "LicenseShortName": {"value": "GODL-India"},
                                "ImageDescription": {
                                    "value": "Parliament Building in New Delhi"
                                },
                            },
                        }
                    ],
                }
            return httpx.Response(200, json={"query": {"pages": pages}})
        if "upload.wikimedia.org" in url:
            pd_ua_headers.append(request.headers.get("user-agent", ""))
            return httpx.Response(403, text="blocked")
        if "api.unsplash.com/search/photos" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u_parl_ok",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"full": "https://cdn.example.com/parl.jpg"},
                            "links": {"html": "https://unsplash.com/p/parl"},
                            "alt_description": "parliament building india",
                        }
                    ]
                },
            )
        if url.endswith("/parl.jpg"):
            return httpx.Response(200, content=fallback_bytes)
        if "pixabay.com/api" in url:
            return httpx.Response(200, json={"hits": []})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
        max_workers=1,
    )
    assert pd_ua_headers and all(ua == WIKIMEDIA_USER_AGENT for ua in pd_ua_headers)
    assert assets[0].provider == "unsplash"


def test_public_domain_guards_reject_wrong_official_museum_and_foreign_bank() -> None:
    """PD guards block wrong officials, museums, and foreign banks."""
    res_minister = evaluate_candidate_relevance(
        "minister speaking at press conference podium",
        "press conference minister new delhi",
        title=(
            "The Union Home Minister Shri Shivraj Patil speaking at a "
            "Press Conference in New Delhi, 2004.jpg"
        ),
        story_context="Ashwini Vaishnaw Presents New AI Platform",
        is_public_domain=True,
    )
    assert not res_minister.eligible
    assert "official/person mismatch" in res_minister.reason

    res_us_official = evaluate_candidate_relevance(
        "business people meeting office",
        "meeting office business",
        title=(
            "Small Business Administrator Isabel Guzman participates in a meeting "
            "at the White House.jpg"
        ),
        story_context="RBI Warns of Rising Bank Risks",
        is_public_domain=True,
    )
    assert not res_us_official.eligible

    res_foreign_bank = evaluate_candidate_relevance(
        "modern bank building exterior",
        "bank building exterior",
        title="WesBanco Bank Building, Main Street, Frankfort, KY.jpg",
        story_context="RBI Warns of Rising Bank Risks",
        is_public_domain=True,
    )
    assert not res_foreign_bank.eligible

    res_museum_vault = evaluate_candidate_relevance(
        "vault door inside bank",
        "bank vault door",
        title="Jendela Brankas Museum De Javasche Bank.jpg",
        story_context="RBI Bank Capital",
        is_public_domain=True,
    )
    assert not res_museum_vault.eligible
    assert "museum" in res_museum_vault.reason

    res_museum_govt = evaluate_candidate_relevance(
        "indian government building exterior facade",
        "facade government building",
        title="Facade - Government Museum - Mathura.JPG",
        story_context="Appeal for Immediate Government Intervention",
        is_public_domain=True,
    )
    assert not res_museum_govt.eligible
    assert "museum" in res_museum_govt.reason

    res_parliament = evaluate_candidate_relevance(
        "parliament building india new delhi",
        "parliament building new delhi india",
        title="Glimpse of the new Parliament Building, in New Delhi.jpg",
        story_context="PM Modi Asks Ministers To Explain Trade Deals",
        is_public_domain=True,
    )
    assert res_parliament.eligible


def test_pexels_401_fails_fast_warns_and_skips_for_rest_of_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Task 12.1: HTTP 401 from Pexels warns once and skips Pexels for the run."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n"
        "PIXABAY_API_KEY=pix-test-key\n"
        "UNSPLASH_ACCESS_KEY=uns-test-key\n"
        "PEXELS_API_KEY=bad-pexels-key\n",
        encoding="utf-8",
    )
    cfg = load_config(env_file=env_file)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Metro Rail Launch",
            category="INFRA",
            narration="Nayi metro line aaj shuru hui hai yatriyon ke liye.",
            on_screen_text="New Metro Line Opens",
            visual_type="stock_photo",
            visual_query="modern metro train station platform city",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/metro",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s2",
            section="story",
            chapter_title="Solar Grid Upgrade",
            category="ENERGY",
            narration="Solar grid ki capacity aaj aur badh gayi hai.",
            on_screen_text="Solar Grid Capacity Expands",
            visual_type="stock_photo",
            visual_query="solar panel farm power plant daylight",
            on_screen_source="Source: Livemint",
            source_url="https://example.com/solar",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 31),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Infra Update",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Metro Launch",
                source_name="The Hindu",
                url="https://example.com/metro",
            ),
            StorySourceRef(
                story_id="s2",
                title="Solar Grid",
                source_name="Livemint",
                url="https://example.com/solar",
            ),
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    pexels_calls = 0
    img_bytes = _jpeg_bytes(1920, 1080, (30, 110, 160))

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal pexels_calls
        url = str(request.url)
        if "api.pexels.com/v1/search" in url:
            pexels_calls += 1
            return httpx.Response(401, json={"error": "Unauthorized"})
        if "pixabay.com/api" in url:
            return httpx.Response(200, json={"hits": []})
        if "api.unsplash.com/search/photos" in url:
            if "metro" in url:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "u_metro_1",
                                "width": 1920,
                                "height": 1080,
                                "urls": {"full": "https://cdn.example.com/metro.jpg"},
                                "links": {"html": "https://unsplash.com/p/metro"},
                                "alt_description": (
                                    "modern metro train station platform"
                                ),
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u_solar_1",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"full": "https://cdn.example.com/solar.jpg"},
                            "links": {"html": "https://unsplash.com/p/solar"},
                            "alt_description": "solar panel farm power plant",
                        }
                    ]
                },
            )
        if url.endswith(("/metro.jpg", "/solar.jpg")):
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    with caplog.at_level("WARNING", logger="src.visuals.providers"):
        assets, _, _ = resolve_visuals_for_episode(
            script_path,
            cfg,
            output_dir=ep_dir,
            stock_root=stock_root,
            http_client=client,
            enable_vision_qa=False,
            max_workers=1,
        )

    assert pexels_calls == 1
    assert [a.provider for a in assets] == ["unsplash", "unsplash"]
    assert any("pexels" in r.message and "401" in r.message for r in caplog.records)


def test_pixabay_download_429_preserves_fallback_slots_and_retries_next_provider(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Task 12.1: Pixabay 429 download throttling never strands fallback providers."""
    cfg = _isolated_cfg(tmp_path)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={
                            "primary_provider": "pixabay",
                            "fallback_provider": "unsplash",
                        }
                    )
                }
            )
        }
    )
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)

    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Highway Expansion",
            category="INFRA",
            narration="Naya highway corridor aaj shuru hua hai.",
            on_screen_text="Highway Corridor Opens",
            visual_type="stock_photo",
            visual_query="highway road bridge traffic",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/hwy",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s2",
            section="story",
            chapter_title="Port Freight Surge",
            category="ECONOMY",
            narration="Port freight volume is mahine record par raha.",
            on_screen_text="Port Freight Hits Record",
            visual_type="stock_photo",
            visual_query="cargo port container ship cranes",
            on_screen_source="Source: Livemint",
            source_url="https://example.com/port",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 31),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Infra & Ports",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Highway Corridor",
                source_name="The Hindu",
                url="https://example.com/hwy",
            ),
            StorySourceRef(
                story_id="s2",
                title="Port Freight",
                source_name="Livemint",
                url="https://example.com/port",
            ),
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    pixabay_search_calls = 0
    img_bytes = _jpeg_bytes(1920, 1080, (40, 120, 80))

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal pixabay_search_calls
        url = str(request.url)
        if "pixabay.com/api" in url:
            pixabay_search_calls += 1
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 700 + i,
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                            "largeImageURL": f"https://cdn.pixabay.com/px_{i}.jpg",
                            "pageURL": f"https://pixabay.com/photos/{700 + i}/",
                            "tags": "highway road bridge traffic",
                        }
                        for i in range(4)
                    ]
                },
            )
        if "cdn.pixabay.com/px_" in url:
            return httpx.Response(429, text="Too Many Requests")
        if "api.unsplash.com/search/photos" in url:
            if "highway" in url:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "u_bad_404",
                                "width": 1920,
                                "height": 1080,
                                "urls": {"full": "https://cdn.example.com/hwy_404.jpg"},
                                "links": {"html": "https://unsplash.com/p/hwy_bad"},
                                "alt_description": "highway road bridge traffic",
                            },
                            {
                                "id": "u_good_hwy",
                                "width": 1920,
                                "height": 1080,
                                "urls": {"full": "https://cdn.example.com/hwy_ok.jpg"},
                                "links": {"html": "https://unsplash.com/p/hwy_ok"},
                                "alt_description": "highway road bridge",
                            },
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u_good_port",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"full": "https://cdn.example.com/port_ok.jpg"},
                            "links": {"html": "https://unsplash.com/p/port_ok"},
                            "alt_description": "cargo port container ship cranes",
                        }
                    ]
                },
            )
        if url.endswith("/hwy_404.jpg"):
            return httpx.Response(404)
        if url.endswith(("/hwy_ok.jpg", "/port_ok.jpg")):
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    with caplog.at_level("WARNING", logger="src.visuals.resolver"):
        assets, _, _ = resolve_visuals_for_episode(
            script_path,
            cfg,
            output_dir=ep_dir,
            stock_root=stock_root,
            http_client=client,
            enable_vision_qa=False,
            max_workers=1,
        )

    assert [a.provider for a in assets] == ["unsplash", "unsplash"]
    assert assets[0].source_url == "https://unsplash.com/p/hwy_ok"
    assert pixabay_search_calls == 1
    assert any("pixabay" in r.message and "429" in r.message for r in caplog.records)


def test_low_priority_provider_sampled_last_even_with_higher_score(
    tmp_path: Path,
) -> None:
    """Task 12.1: low_priority_providers (pexels) are ordered and sampled last."""
    from src.visuals.providers import _provider_order

    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n"
        "PIXABAY_API_KEY=pix-test-key\n"
        "UNSPLASH_ACCESS_KEY=uns-test-key\n"
        "PEXELS_API_KEY=pex-test-key\n",
        encoding="utf-8",
    )
    cfg = load_config(env_file=env_file)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={
                            "primary_provider": "pexels",
                            "fallback_provider": "unsplash",
                            "low_priority_providers": ["pexels"],
                        }
                    )
                }
            )
        }
    )
    assert _provider_order(cfg)[-1] == "pexels"

    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)
    beat = ScriptBeat(
        beat_id="beat_01",
        story_id="s1",
        section="story",
        chapter_title="Solar Grid",
        category="ENERGY",
        narration="Solar grid capacity is saal badh gayi hai.",
        visual_type="stock_photo",
        visual_query="solar power plant",
        on_screen_text="Solar capacity rises",
        on_screen_source="Source: Example News",
        source_url="https://example.com/s1",
    )
    script = EpisodeScript(
        run_date=date(2026, 12, 31),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Solar Grid",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Solar Grid",
                source_name="Example News",
                url="https://example.com/s1",
            )
        ],
        beats=[beat],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    img_bytes = _jpeg_bytes(1920, 1080, (40, 120, 80))

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "pixabay.com/api/" in url:
            return httpx.Response(200, json={"hits": []})
        if "api.unsplash.com/search/photos" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u_solar_ok",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"full": "https://cdn.example.com/u_ok.jpg"},
                            "links": {"html": "https://unsplash.com/p/u_ok"},
                            "alt_description": "solar power panels",
                        }
                    ]
                },
            )
        if "api.pexels.com/v1/search" in url:
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 77,
                            "width": 1920,
                            "height": 1080,
                            "src": {"large2x": "https://cdn.example.com/p_ok.jpg"},
                            "url": "https://pexels.com/photo/77",
                            "alt": "solar power plant panels array aerial grid",
                        }
                    ]
                },
            )
        if url.endswith(("/u_ok.jpg", "/p_ok.jpg")):
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
        max_workers=1,
    )
    assert [a.provider for a in assets] == ["unsplash"]
    assert assets[0].source_url == "https://unsplash.com/p/u_ok"


def test_task_12_3_pd_guards_white_house_rep_india_civic_and_scoping() -> None:
    """Task 12.3: enforce exact White House, Rep., India civic & landmark scoping."""
    from src.config_loader import load_config
    from src.visuals.relevance import should_try_public_domain

    # Task 12.2: repo config keeps Unsplash as primary_provider.
    repo_cfg = load_config()
    assert repo_cfg.channel.visuals.primary_provider == "unsplash"

    # (a) Exact "white house" phrase stops Longfellow House matching house+facade.
    res_longfellow = evaluate_candidate_relevance(
        "white house exterior facade",
        "house facade exterior",
        title="Longfellow House, Cambridge, MA, 1920.jpg",
        is_public_domain=True,
    )
    assert not res_longfellow.eligible
    assert "white house" in res_longfellow.reason

    res_white_house = evaluate_candidate_relevance(
        "white house exterior facade",
        "white house facade exterior washington",
        title="The White House south facade.jpg",
        is_public_domain=True,
    )
    assert res_white_house.eligible

    # (b) Rep. / Rep official names rejected when absent from beat context.
    for title in (
        "Rep. Hixson speaking at press conference.jpg",
        "Rep John Hixson addressing reporters.jpg",
    ):
        res_rep = evaluate_candidate_relevance(
            "press conference podium",
            "press conference podium",
            title=title,
            story_context="Finance Ministry Briefing on Tax Rules",
            is_public_domain=True,
        )
        assert not res_rep.eligible
        assert "official/person mismatch" in res_rep.reason

    # (c) Indian civic/parliament queries require India/Indian marker in PD hits.
    res_canberra = evaluate_candidate_relevance(
        "parliament building exterior",
        "parliament building exterior",
        title="Parliament House, Canberra, Australia.jpg",
        story_context="India Parliament Winter Session Begins",
        is_public_domain=True,
    )
    assert not res_canberra.eligible
    assert "civic/parliament mismatch" in res_canberra.reason

    res_new_delhi_parl = evaluate_candidate_relevance(
        "parliament building exterior",
        "parliament building exterior",
        title="Glimpse of the new Parliament Building, in New Delhi.jpg",
        story_context="India Parliament Winter Session Begins",
        is_public_domain=True,
    )
    assert res_new_delhi_parl.eligible

    # Landmark scoping: generic non-landmark headlines return None.
    generic_beat = ScriptBeat(
        beat_id="b_gen",
        story_id="s_gen",
        section="story",
        chapter_title="RBI Warns of Rising Bank Risks",
        category="ECONOMY",
        narration="RBI ne bank risks par warning di hai.",
        on_screen_text="Bank Risks Rise",
        visual_type="stock_photo",
        stock_query="modern bank building exterior",
        on_screen_source="Source: Mint",
        source_url="https://example.com/rbi",
    )
    assert should_try_public_domain(generic_beat) is None

    landmark_beat = generic_beat.model_copy(
        update={
            "chapter_title": "Supreme Court of India Hearing",
            "stock_query": "Supreme Court of India building",
        }
    )
    pd_query = should_try_public_domain(landmark_beat)
    assert pd_query is not None and "court" in pd_query.lower()


def test_task_12_3_step_3_5_reuse_alternates_and_caps_at_two(tmp_path: Path) -> None:
    """Task 12.3: Step 3.5 alternates verified assets and caps each at 2 uses."""
    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)

    with StockCatalog(stock_root) as cat:
        p1 = cat.target_path("infra", "metro viaduct", 1920, 1080, "unsplash", "u1")
        p1.write_bytes(_jpeg_bytes(1920, 1080, (30, 90, 150)))
        cat.register_asset(
            provider="unsplash",
            provider_asset_id="u1",
            category="infra",
            rel_path=p1.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="metro rail viaduct concrete",
            description="Elevated concrete metro rail viaduct.",
            query="metro rail viaduct concrete",
            license_name="Unsplash License",
            source_url="https://unsplash.com/u1",
        )
        p2 = cat.target_path("infra", "delhi metro train", 1920, 1080, "unsplash", "u2")
        p2.write_bytes(_jpeg_bytes(1920, 1080, (50, 120, 80)))
        cat.register_asset(
            provider="unsplash",
            provider_asset_id="u2",
            category="infra",
            rel_path=p2.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="delhi metro train station",
            description="Indian metro train at station platform.",
            query="delhi metro train station",
            license_name="Unsplash License",
            source_url="https://unsplash.com/u2",
        )

    beats = [
        ScriptBeat(
            beat_id="b1",
            story_id="s1",
            section="story",
            chapter_title="Metro Expansion",
            category="INFRA",
            narration="Metro viaduct ban gaya hai.",
            on_screen_text="Metro Viaduct Ready",
            visual_type="stock_photo",
            visual_query="metro rail viaduct concrete",
            on_screen_source="Source: PIB",
            source_url="https://example.com/m",
        ),
        ScriptBeat(
            beat_id="b2",
            story_id="s1",
            section="context",
            chapter_title="Metro Expansion",
            category="INFRA",
            narration="Delhi metro train station par khadi hai.",
            on_screen_text="Metro Station Trials",
            visual_type="stock_photo",
            visual_query="delhi metro train station",
            on_screen_source="Source: PIB",
            source_url="https://example.com/m",
        ),
        *[
            ScriptBeat(
                beat_id=f"b{i}",
                story_id="s1",
                section="context",
                chapter_title="Metro Expansion",
                category="INFRA",
                narration=f"Safety check {i} chal raha hai.",
                on_screen_text=f"Safety Update {i}",
                visual_type="headline_card",
                on_screen_source="Source: PIB",
                source_url="https://example.com/m",
            )
            for i in (3, 4, 5)
        ],
    ]
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True, beats=beats).model_dump_json(indent=2),
        encoding="utf-8",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"hits": [], "results": []})
        )
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
    )
    by_id = {a.beat_id: a for a in assets}
    assert by_id["b1"].catalog_asset_id != by_id["b2"].catalog_asset_id
    # b3 alternates back to b1 (not b2), b4 uses b2, b5 hits cap -> local_card.
    assert by_id["b3"].catalog_asset_id == by_id["b1"].catalog_asset_id
    assert by_id["b4"].catalog_asset_id == by_id["b2"].catalog_asset_id
    assert by_id["b5"].provider == "local_card"


def test_openverse_flickr_cc_filters_preserves_attribution_and_uses_token(
    tmp_path: Path,
) -> None:
    """Task 12.4: Openverse restricts Flickr CC, sends Bearer token & stores meta."""
    from src.config_loader import EnvSettings
    from src.visual_qa import VisualQaVerdict

    cfg = _isolated_cfg(tmp_path)
    env_file = tmp_path / "openverse.env"
    env_file.write_text("OPENVERSE_API_TOKEN=ov-test-token\n", encoding="utf-8")
    cfg = cfg.model_copy(
        update={
            "env": EnvSettings(_env_file=env_file),
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={
                            "enable_public_domain_search": False,
                            "enable_openverse_search": True,
                        }
                    )
                }
            ),
        }
    )
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)
    beats = [
        ScriptBeat(
            beat_id="b1",
            story_id="s1",
            section="story",
            chapter_title="Delhi Metro Line Update",
            category="INFRA",
            narration="Delhi metro mein naya station shuru hua.",
            on_screen_text="Delhi Metro Station Opens",
            visual_type="stock_photo",
            visual_query="delhi metro station platform",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/metro",
        )
    ]
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True, beats=beats).model_dump_json(indent=2),
        encoding="utf-8",
    )

    seen_params: list[dict[str, str]] = []
    seen_auth: list[str] = []
    img_bytes = _jpeg_bytes(1920, 1080, (25, 80, 140))

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org/v1/images/" in url:
            seen_params.append(dict(request.url.params))
            seen_auth.append(request.headers.get("authorization", ""))
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov_nc",
                            "title": "Delhi Metro Station NC",
                            "source": "flickr",
                            "license": "by-nc",
                            "license_version": "2.0",
                            "width": 1920,
                            "height": 1080,
                            "url": "https://live.staticflickr.com/nc.jpg",
                            "foreign_landing_url": "https://flickr.com/photos/nc",
                            "creator": "BlockedNC",
                        },
                        {
                            "id": "ov_wiki",
                            "title": "Delhi Metro Station Wiki",
                            "source": "wikimedia",
                            "license": "by-sa",
                            "license_version": "4.0",
                            "width": 1920,
                            "height": 1080,
                            "url": "https://upload.wikimedia.org/ov_w.jpg",
                            "foreign_landing_url": "https://commons.wikimedia.org/ov",
                            "creator": "WrongSource",
                        },
                        {
                            "id": "ov_ok",
                            "title": "Central Secretariat Delhi Metro station platform",
                            "source": "flickr",
                            "license": "by-sa",
                            "license_version": "2.0",
                            "width": 1920,
                            "height": 1080,
                            "url": "https://live.staticflickr.com/ok.jpg",
                            "foreign_landing_url": (
                                "https://www.flickr.com/photos/arun/12345"
                            ),
                            "creator": "Arun",
                            "tags": [{"name": "delhi"}, {"name": "metro"}],
                            "attribution": "Photo by Arun CC BY-SA 2.0",
                        },
                    ]
                },
            )
        if url.endswith("/ok.jpg"):
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(200, json={"hits": [], "results": []})

    def _approve_vision(*_args: object, **_kwargs: object) -> VisualQaVerdict:
        return VisualQaVerdict(
            approved=True,
            source="gemini_vision",
            description="Delhi Metro station platform.",
            reason="matches",
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    assets, _, visuals_path = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=True,
        vision_checker=_approve_vision,
        max_workers=1,
    )
    assert seen_params
    assert seen_params[0]["source"] == "flickr"
    assert seen_params[0]["license_type"] == "commercial"
    assert seen_params[0]["license"] == "cc0,by,by-sa"
    assert seen_params[0]["aspect_ratio"] == "wide"
    assert seen_auth[0] == "Bearer ov-test-token"

    assert len(assets) == 1
    assert assets[0].provider == "openverse"
    assert assets[0].license == "Openverse Flickr (CC BY-SA 2.0) — by Arun"
    assert assets[0].source_url == "https://www.flickr.com/photos/arun/12345"
    manifest_data = json.loads(visuals_path.read_text(encoding="utf-8"))
    assert manifest_data["assets"][0]["license"] == assets[0].license
    assert manifest_data["assets"][0]["source_url"] == assets[0].source_url
    with StockCatalog(stock_root) as cat:
        rec = cat.get_by_provider_asset("openverse", "ov_ok")
        assert rec is not None
        assert rec.license == assets[0].license
        assert rec.source_url == assets[0].source_url


def test_openverse_requires_vision_qa_and_skips_429(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Task 12.4: Openverse skips when Vision QA is off, rejects bad hits & 429s."""
    from src.visual_qa import VisualQaVerdict

    cfg = _isolated_cfg(tmp_path)
    cfg = cfg.model_copy(
        update={
            "channel": cfg.channel.model_copy(
                update={
                    "visuals": cfg.channel.visuals.model_copy(
                        update={
                            "enable_public_domain_search": False,
                            "enable_openverse_search": True,
                        }
                    )
                }
            )
        }
    )
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2026-12-31"
    ep_dir.mkdir(parents=True)
    beats = [
        ScriptBeat(
            beat_id="b1",
            story_id="s1",
            section="story",
            chapter_title="Court Hearing Update",
            category="POLICY",
            narration="Court ne naya order diya hai.",
            on_screen_text="Court Order Issued",
            visual_type="stock_photo",
            visual_query="indian court building",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/court",
        )
    ]
    script_path = ep_dir / "script.json"
    script_path.write_text(
        _make_script(approved=True, beats=beats).model_dump_json(indent=2),
        encoding="utf-8",
    )

    ov_calls = 0
    img_bytes = _jpeg_bytes(1920, 1080, (90, 90, 110))

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal ov_calls
        url = str(request.url)
        if "api.openverse.org/v1/images/" in url:
            ov_calls += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov_taj",
                            "title": "Indian court building Taj Mahal",
                            "source": "flickr",
                            "license": "by",
                            "license_version": "2.0",
                            "width": 1920,
                            "height": 1080,
                            "url": "https://live.staticflickr.com/taj.jpg",
                            "foreign_landing_url": "https://flickr.com/photos/taj",
                            "creator": "Tourist",
                        }
                    ]
                },
            )
        if url.endswith("/taj.jpg"):
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(200, json={"hits": [], "results": []})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    # Without Vision QA active, Openverse is never queried.
    assets_no_qa, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=False,
        max_workers=1,
    )
    assert ov_calls == 0
    assert assets_no_qa[0].provider == "local_card"

    # With Vision QA rejecting Taj Mahal for court, falls back to local_card.
    def _reject_vision(*_args: object, **_kwargs: object) -> VisualQaVerdict:
        return VisualQaVerdict(
            approved=False,
            matches_query=False,
            source="gemini_vision",
            reason="Taj Mahal does not match court building",
        )

    assets_rej, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=True,
        vision_checker=_reject_vision,
        max_workers=1,
    )
    assert ov_calls == 1
    assert assets_rej[0].provider == "local_card"

    # A heuristic-only verdict must not approve Openverse Flickr hits either.
    def _heuristic_only(*_args: object, **_kwargs: object) -> VisualQaVerdict:
        return VisualQaVerdict(approved=True, source="heuristic", reason="pixel ok")

    assets_heur, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=client,
        enable_vision_qa=True,
        vision_checker=_heuristic_only,
        max_workers=1,
    )
    assert assets_heur[0].provider == "local_card"

    # HTTP 429 skips Openverse with warning.
    def _handler_429(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org/v1/images/" in str(request.url):
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json={"hits": [], "results": []})

    from src.visuals.providers import fetch_remote_candidates

    skipped: set[str] = set()
    with caplog.at_level("WARNING", logger="src.visuals.providers"):
        fetch_remote_candidates(
            beats[0],
            cfg,
            aspect="16x9",
            min_width=1080,
            min_height=600,
            http_client=httpx.Client(transport=httpx.MockTransport(_handler_429)),
            skip_providers=skipped,
            max_workers=1,
        )
    assert "openverse" in skipped
    assert any("openverse" in r.message and "429" in r.message for r in caplog.records)


def test_f41_second_pass_backfills_early_cards_with_cap_and_no_adjacent(
    tmp_path: Path,
) -> None:
    """F41: early photo-eligible cards borrow later same-story photos cleanly."""
    from src.visuals.resolver import MAX_SAME_STORY_ASSET_USES

    cfg = _isolated_cfg(tmp_path)
    stock_root = tmp_path / "stock"
    ep_dir = tmp_path / "output" / "2027-01-01"
    ep_dir.mkdir(parents=True)

    with StockCatalog(stock_root) as cat:
        p_a = cat.target_path("infra", "metro viaduct", 1920, 1080, "unsplash", "u101")
        p_a.write_bytes(_jpeg_bytes(1920, 1080, (20, 80, 140)))
        rec_a = cat.register_asset(
            provider="unsplash",
            provider_asset_id="u101",
            category="infra",
            rel_path=p_a.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="metro viaduct concrete bridge pillars",
            description="Elevated concrete metro rail viaduct.",
            query="metro viaduct concrete bridge",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/u101",
        )
        p_b = cat.target_path(
            "infra", "station platform", 1920, 1080, "unsplash", "u102"
        )
        p_b.write_bytes(_jpeg_bytes(1920, 1080, (140, 80, 20)))
        rec_b = cat.register_asset(
            provider="unsplash",
            provider_asset_id="u102",
            category="infra",
            rel_path=p_b.relative_to(stock_root).as_posix(),
            width=1920,
            height=1080,
            tags="railway station platform commuters train",
            description="Modern commuter railway station platform.",
            query="railway station platform commuters",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/u102",
        )

    beats = [
        ScriptBeat(
            beat_id="beat_00",
            story_id="s1",
            section="story",
            chapter_title="City Rail Corridor",
            narration="Naya rail corridor aaj shuru hua hai.",
            on_screen_text="Rail Corridor Opens",
            visual_type="stock_photo",
            visual_query="quantum nebula submarine galaxy",
            on_screen_source="Source: PIB",
            source_url="https://example.com/rail",
        ),
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="context",
            chapter_title="City Rail Corridor",
            narration="Passengers ko isse kaafi relief milega.",
            on_screen_text="Daily Commuters Benefit",
            visual_type="headline_card",
            on_screen_source="Source: PIB",
            source_url="https://example.com/rail",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="City Rail Corridor",
            narration="Metro viaduct trial run complete hua.",
            on_screen_text="Viaduct Trial Complete",
            visual_type="stock_photo",
            visual_query="metro viaduct concrete bridge",
            on_screen_source="Source: PIB",
            source_url="https://example.com/rail",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s1",
            section="context",
            chapter_title="City Rail Corridor",
            narration="Station platform par safety checks hue.",
            on_screen_text="Station Safety Ready",
            visual_type="stock_photo",
            visual_query="railway station platform commuters",
            on_screen_source="Source: PIB",
            source_url="https://example.com/rail",
        ),
        ScriptBeat(
            beat_id="beat_04",
            story_id="s1",
            section="context",
            chapter_title="City Rail Corridor",
            narration="Total line 24 km lambi hai.",
            on_screen_text="Line Length",
            visual_type="stat_card",
            stat_value="24 km",
            stat_label="Elevated Rail",
            on_screen_source="Source: PIB",
            source_url="https://example.com/rail",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=True,
        episode_title="Rail Corridor",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="City Rail Corridor",
                source_name="PIB",
                url="https://example.com/rail",
            )
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    empty_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"hits": [], "results": []})
        )
    )
    assets, _, _ = resolve_visuals_for_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        stock_root=stock_root,
        http_client=empty_client,
        enable_vision_qa=False,
        max_workers=1,
    )
    by_id = {a.beat_id: a for a in assets}
    # Early photo-eligible beats borrow from later verified beats.
    assert by_id["beat_00"].provider == "unsplash"
    assert by_id["beat_01"].provider == "unsplash"
    # beat_01 avoids repeating beat_02 back-to-back (picks rec_b instead of rec_a).
    assert by_id["beat_01"].catalog_asset_id == rec_b.id
    assert by_id["beat_02"].catalog_asset_id == rec_a.id
    # Intentional stat_card stays a local_card.
    assert by_id["beat_04"].provider == "local_card"
    # Reuse cap respected across the story.
    for cid in (rec_a.id, rec_b.id):
        uses = sum(1 for a in assets if a.catalog_asset_id == cid)
        assert uses <= MAX_SAME_STORY_ASSET_USES
