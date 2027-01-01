"""Unit tests for `src.episode_ops` and new `src.patch_helper` subcommands."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from src.config_loader import load_config
from src.episode_ops import (
    build_episode_digest,
    find_audio_anomalies,
    swap_beat_visual,
)
from src.patch_helper import main as patch_main
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
    VisualsManifest,
)
from src.stock_catalog import StockCatalog
from src.tts import BeatAudioTiming, TtsTimingsReport


def _make_episode(ep_dir: Path, tmp_path: Path) -> tuple[Path, int, int]:
    """Create a minimal 2-story episode and 2 catalog assets for ops tests."""
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    audio_dir.mkdir(parents=True)
    vis_dir.mkdir(parents=True)

    stock_root = tmp_path / "stock"
    img_dir = stock_root / "infra"
    img_dir.mkdir(parents=True)
    p1 = img_dir / "infra__old__16x9__unsplash_old1.jpg"
    p2 = img_dir / "infra__new__16x9__unsplash_new2.jpg"
    Image.new("RGB", (1280, 720), (30, 60, 120)).save(p1)
    Image.new("RGB", (1280, 720), (120, 60, 30)).save(p2)

    with StockCatalog(stock_root) as catalog:
        r1 = catalog.register_asset(
            provider="unsplash",
            provider_asset_id="old1",
            category="infra",
            rel_path="infra/infra__old__16x9__unsplash_old1.jpg",
            width=1280,
            height=720,
            tags="bridge, india",
            query="indian bridge",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/old1",
        )
        r2 = catalog.register_asset(
            provider="unsplash",
            provider_asset_id="new2",
            category="infra",
            rel_path="infra/infra__new__16x9__unsplash_new2.jpg",
            width=1280,
            height=720,
            tags="parliament, delhi",
            query="new delhi parliament",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/new2",
        )

    beats = [
        ScriptBeat(
            beat_id="beat_00",
            section="story",
            story_id="s1",
            chapter_title="Bridge Update",
            narration="Aaj desh mein ek bada infrastructure project shuru hua hai.",
            on_screen_source="The Hindu",
            visual_type="stock_photo",
            stock_query="indian bridge",
            source_url="https://example.com/s1",
        ),
        ScriptBeat(
            beat_id="beat_01",
            section="story",
            story_id="s1",
            chapter_title="Bridge Update",
            narration="Is project se kai shahron ko direct benefit milne wala hai.",
            on_screen_source="The Hindu",
            visual_type="stock_photo",
            stock_query="new delhi highway",
            source_url="https://example.com/s1",
        ),
        ScriptBeat(
            beat_id="beat_02",
            section="story",
            story_id="s2",
            chapter_title="Policy Shift",
            narration="Yeh beat bahut dheere bola gaya ya repeat audio wala beat hai.",
            on_screen_source="Livemint",
            visual_type="stock_photo",
            stock_query="new delhi parliament",
            source_url="https://example.com/s2",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=True,
        episode_title="Daily Briefing",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Bridge Opens",
                source_name="The Hindu",
                url="https://example.com/s1",
            ),
            StorySourceRef(
                story_id="s2",
                title="Policy Shift",
                source_name="Livemint",
                url="https://example.com/s2",
            ),
        ],
        beats=beats,
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(indent=2), "utf-8")
    (ep_dir / "stories.json").write_text(
        json.dumps(
            {
                "stories": [
                    {
                        "title": "Bridge Opens",
                        "source_name": "The Hindu",
                        "url": "https://example.com/s1",
                    }
                ]
            }
        ),
        "utf-8",
    )

    timings = TtsTimingsReport(
        run_date=date(2027, 1, 1),
        voice_id="Puck",
        total_duration_sec=14.0,
        full_audio_path=str(audio_dir / "narration_full.wav"),
        beats=[
            BeatAudioTiming(
                beat_id="beat_00",
                story_id="s1",
                audio_path=str(audio_dir / "beat_00.wav"),
                duration_sec=3.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
            BeatAudioTiming(
                beat_id="beat_01",
                story_id="s1",
                audio_path=str(audio_dir / "beat_01.wav"),
                duration_sec=3.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
            BeatAudioTiming(
                beat_id="beat_02",
                story_id="s2",
                audio_path=str(audio_dir / "beat_02.wav"),
                duration_sec=8.0,  # slow/repeat CPS outlier AND > 5.5s long hold
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
        ],
    )
    (audio_dir / "timings.json").write_text(timings.model_dump_json(indent=2), "utf-8")

    vis = VisualsManifest(
        run_date=date(2027, 1, 1),
        style_preset="briefing_16x9",
        assets=[
            VisualAsset(
                beat_id="beat_00",
                local_path=str(p1),
                provider="unsplash",
                license="Unsplash License",
                source_url="https://unsplash.com/photos/old1",
                width=1280,
                height=720,
                catalog_asset_id=r1.id,
                story_source_url="https://example.com/s1",
            ),
            VisualAsset(
                beat_id="beat_01",
                local_path=str(p1),
                provider="unsplash",
                license="Unsplash License",
                source_url="https://unsplash.com/photos/old1",
                width=1280,
                height=720,
                catalog_asset_id=r1.id,
                story_source_url="https://example.com/s1",
            ),
            VisualAsset(
                beat_id="beat_02",
                local_path=str(p1),
                provider="unsplash",
                license="Unsplash License",
                source_url="https://unsplash.com/photos/old1",
                width=1280,
                height=720,
                catalog_asset_id=r1.id,
                story_source_url="https://example.com/s2",
            ),
        ],
        vision_qa_checked=12,
        vision_qa_cache_hits=3,
        vision_qa_unavailable_count=0,
    )
    (vis_dir / "visuals.json").write_text(vis.model_dump_json(indent=2), "utf-8")
    return stock_root, r1.id, r2.id


def test_find_audio_anomalies_and_episode_digest(tmp_path: Path) -> None:
    ep_dir = tmp_path / "output" / "2027-01-01"
    _make_episode(ep_dir, tmp_path)

    anomalies = find_audio_anomalies(ep_dir)
    assert anomalies["timing_source"] == "timings.json"
    assert [o["beat_id"] for o in anomalies["cps_outliers"]] == ["beat_02"]
    assert anomalies["cps_outliers"][0]["kind"] == "slow_or_repeat"
    assert [h["beat_id"] for h in anomalies["long_holds"]] == ["beat_02"]

    digest = build_episode_digest(ep_dir, stage="all")
    assert "Bridge Opens" in digest
    assert "vision_qa**: checked=12, cache_hits=3, unavailable=0" in digest
    assert "cps_outliers**: 1" in digest
    assert "long_holds (>5.5s)**: 1" in digest


def test_swap_beat_visual_catalog_and_card_and_ban(tmp_path: Path) -> None:
    cfg = load_config()
    ep_dir = tmp_path / "output" / "2027-01-01"
    stock_root, old_id, _ = _make_episode(ep_dir, tmp_path)

    # Requires --reason when banning current asset.
    with pytest.raises(ValueError, match="reason"):
        swap_beat_visual(
            ep_dir,
            "beat_02",
            cfg,
            replace_with="unsplash_new2",
            ban_current=True,
            stock_root=stock_root,
        )

    swapped = swap_beat_visual(
        ep_dir,
        "beat_02",
        cfg,
        replace_with="unsplash_new2",
        ban_current=True,
        ban_reason="wrong country bridge",
        stock_root=stock_root,
    )
    assert swapped["chapter_id"] == "ch_01"
    assert swapped["banned_key"] == "unsplash_old1"
    assert swapped["new_provider"] == "unsplash"
    assert swapped["image_gaps_passed"] is True

    with StockCatalog(stock_root) as catalog:
        old_rec = catalog.get_by_id(old_id)
        assert old_rec is not None and old_rec.visual_ok is False

    # Cannot swap to a newly banned asset.
    with pytest.raises(ValueError, match="banned"):
        swap_beat_visual(
            ep_dir,
            "beat_01",
            cfg,
            replace_with="unsplash_old1",
            stock_root=stock_root,
        )

    # Swap to locally rendered branded card works and returns chapter_id.
    card_res = swap_beat_visual(
        ep_dir,
        "beat_01",
        cfg,
        replace_with="card",
        stock_root=stock_root,
    )
    assert card_res["chapter_id"] == "ch_00"
    assert card_res["new_provider"] == "local_card"
    assert Path(card_res["new_local_path"]).is_file()


def test_patch_helper_cli_smoke(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ep_dir = tmp_path / "output" / "2027-01-01"
    _make_episode(ep_dir, tmp_path)

    rc = patch_main(["episode", "digest", "--output-dir", str(ep_dir)])
    assert rc == 0
    assert "# Episode Digest" in capsys.readouterr().out

    rc = patch_main(["audio", "anomalies", "--output-dir", str(ep_dir)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cps_outliers"][0]["beat_id"] == "beat_02"
