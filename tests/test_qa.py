"""Unit and ffmpeg tests for Stage 6 Task 6.2 automated pre-publish QA."""

from __future__ import annotations

import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

from src.config_loader import AppConfig, load_config
from src.qa import (
    LoudnessMetrics,
    StreamProbeInfo,
    measure_audio_loudness,
    probe_video_streams,
    run_prepublish_qa,
)
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
    VisualAsset,
)
from src.scriptwriter import EpisodeMetadata


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    cfg = load_config(env_file=env_file)
    return cfg.model_copy(update={"project_root": tmp_path})


def _seed_valid_episode(
    ep_dir: Path,
    *,
    approved: bool = True,
    total_duration_sec: float = 18.0,
    omit_url_in_desc: bool = False,
) -> Path:
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "audio").mkdir(exist_ok=True)
    (ep_dir / "visuals").mkdir(exist_ok=True)

    run_dt = date(2026, 12, 18)
    story_url = "https://example.com/india-rail-project"
    stories = StoriesBundle(
        run_date=run_dt,
        cutoff_utc=datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc),
        stories=[
            StoryItem(
                id="st_rail01",
                title="Rail corridor opens",
                source_name="The Hindu",
                url=story_url,
                published_at=datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc),
            )
        ],
    )
    (ep_dir / "stories.json").write_text(
        stories.model_dump_json(indent=2), encoding="utf-8"
    )

    beat_ids = ["beat_00", "beat_01", "beat_02"]
    per_dur = round(total_duration_sec / len(beat_ids), 2)
    beats: list[ScriptBeat] = []
    timings: list[BeatTiming] = []
    for idx, bid in enumerate(beat_ids):
        wav_path = ep_dir / "audio" / f"{bid}.wav"
        wav_path.write_bytes(b"RIFFfakewav")
        img_path = ep_dir / "visuals" / f"{bid}.png"
        Image.new("RGB", (1920, 1080), (18, 22, 30)).save(img_path)

        beats.append(
            ScriptBeat(
                beat_id=bid,
                story_id="st_rail01",
                section="story",
                chapter_title="Rail Corridor Opens",
                narration="नया रेल कॉरिडोर शुरू हो गया है।",
                on_screen_text=f"Rail Update {idx + 1}",
                visual_type="stock_photo",
                visual_query="railway viaduct concrete",
                on_screen_source="Source: The Hindu",
                source_url=story_url,
            )
        )
        timings.append(
            BeatTiming(
                beat_id=bid,
                audio_path=str(wav_path),
                duration_sec=per_dur,
                tts_model="gemini-3.8-flash-tts",
                visual_asset=VisualAsset(
                    beat_id=bid,
                    local_path=str(img_path),
                    provider="unsplash",
                    license="Unsplash License",
                    source_url=f"https://unsplash.com/photos/rail-{idx}",
                    width=1920,
                    height=1080,
                    story_source_url=story_url,
                ),
            )
        )

    script = EpisodeScript(
        run_date=run_dt,
        approved=approved,
        episode_title="Rail Corridor Opens",
        stories_used=[
            StorySourceRef(
                story_id="st_rail01",
                title="Rail corridor opens",
                source_name="The Hindu",
                url=story_url,
            )
        ],
        beats=beats,
    )
    (ep_dir / "script.json").write_text(
        script.model_dump_json(indent=2), encoding="utf-8"
    )

    manifest = EpisodeManifest(
        run_date=run_dt,
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice_id="Puck",
        encoder="libx264",
        total_duration_sec=total_duration_sec,
        output_video_path=str(ep_dir / "final.mp4"),
        thumbnail_path=str(ep_dir / "thumbnail.png"),
        captions_path=str(ep_dir / "captions.srt"),
        beats=timings,
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    desc_url = "" if omit_url_in_desc else f"- {story_url}"
    meta = EpisodeMetadata(
        title="NAFO: Rail Corridor Opens | Dec 18, 2026",
        description=f"Daily briefing.\n\nVerified Sources:\n{desc_url}",
        chapters=[{"time": "00:00:00", "title": "Rail Corridor Opens"}],
        tags=["NAFO", "India"],
        hashtags=["#NAFO"],
        cta="Subscribe to NAFO.",
        language_mode="hi_audio_en_text",
        privacy_status="private",
    )
    (ep_dir / "metadata.json").write_text(
        meta.model_dump_json(indent=2), encoding="utf-8"
    )

    Image.new("RGB", (1280, 720), (20, 20, 25)).save(ep_dir / "thumbnail.png")
    (ep_dir / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:00:04,000\nRail corridor opens\n",
        encoding="utf-8",
    )
    video_path = ep_dir / "final.mp4"
    video_path.write_bytes(b"mp4-placeholder")
    return video_path


def test_prepublish_qa_passes_valid_episode_and_writes_report(
    tmp_path: Path,
) -> None:
    """Valid approved deliverables pass all four QA check groups."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_valid_episode(ep_dir, approved=True, total_duration_sec=18.0)

    probe_ok = StreamProbeInfo(
        video_codec="h264",
        width=1920,
        height=1080,
        fps=30.0,
        audio_codec="aac",
        sample_rate=44100,
        channel_layout="mono",
        duration_sec=18.0,
    )
    loud_ok = LoudnessMetrics(
        integrated_lufs=-14.6,
        lra_lu=3.4,
        true_peak_dbfs=-1.1,
    )

    report, report_path = run_prepublish_qa(
        ep_dir,
        cfg,
        stream_probe_fn=lambda _p, _d: probe_ok,
        loudness_fn=lambda _p: loud_ok,
    )

    assert report.passed is True
    assert report.errors == []
    assert [c.name for c in report.checks] == [
        "stream_integrity",
        "loudness_range",
        "duration_sanity",
        "source_citations",
        "image_gaps",
    ]
    assert report_path.is_file()


def test_prepublish_qa_catches_stream_loudness_duration_and_citation_errors(
    tmp_path: Path,
) -> None:
    """QA fails with specific errors for each violated pre-publish invariant."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-18"
    _seed_valid_episode(
        ep_dir,
        approved=False,
        total_duration_sec=12.0,
        omit_url_in_desc=True,
    )
    Image.new("RGB", (800, 600), (0, 0, 0)).save(ep_dir / "thumbnail.png")

    bad_probe = StreamProbeInfo(
        video_codec="h264",
        width=1280,
        height=720,
        fps=30.0,
        audio_codec=None,
        sample_rate=0,
        duration_sec=25.0,
        decode_errors=["corrupt NAL unit"],
    )
    bad_loud = LoudnessMetrics(
        integrated_lufs=-24.0,
        lra_lu=18.5,
        true_peak_dbfs=0.4,
    )

    report, _ = run_prepublish_qa(
        ep_dir,
        cfg,
        allow_unapproved=False,
        stream_probe_fn=lambda _p, _d: bad_probe,
        loudness_fn=lambda _p: bad_loud,
    )

    assert report.passed is False
    by_name = {c.name: c for c in report.checks}
    assert by_name["stream_integrity"].passed is False
    assert any("Resolution mismatch" in e for e in by_name["stream_integrity"].errors)
    assert any("thumbnail.png" in e for e in by_name["stream_integrity"].errors)
    assert by_name["loudness_range"].passed is False
    assert len(by_name["loudness_range"].errors) == 3
    assert by_name["duration_sanity"].passed is False
    assert any("below 15.0s" in e for e in by_name["duration_sanity"].errors)
    assert any("diverges from manifest" in e for e in by_name["duration_sanity"].errors)
    assert by_name["source_citations"].passed is False
    assert any("approved=False" in e for e in by_name["source_citations"].errors)
    assert any("missing source URL" in e for e in by_name["source_citations"].errors)


def test_real_ffmpeg_probe_and_ebur128_measurement(tmp_path: Path) -> None:
    """Real ffmpeg stream probe and ebur128 loudness parser work on MP4 output."""
    mp4_path = tmp_path / "sample.mp4"
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=640x360:r=30:d=1.5",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100:duration=1.5",
        "-af",
        "loudnorm=I=-14:TP=-1.0:LRA=7,aresample=44100",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    info = probe_video_streams(mp4_path, verify_decode=True)
    assert info.video_codec == "h264"
    assert (info.width, info.height) == (640, 360)
    assert info.fps == 30.0
    assert info.audio_codec == "aac"
    assert info.sample_rate == 44100
    assert info.decode_errors == []
    assert 1.2 <= info.duration_sec <= 1.8

    loud = measure_audio_loudness(mp4_path)
    assert -20.0 <= loud.integrated_lufs <= -10.0
    assert loud.true_peak_dbfs <= 0.0


def test_duration_sanity_warns_above_configured_beat_max_sec(
    tmp_path: Path,
) -> None:
    """Beats exceeding config video.beat_max_sec emit a QA pacing warning."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-27"
    _seed_valid_episode(ep_dir, approved=True, total_duration_sec=18.0)

    manifest_path = ep_dir / "manifest.json"
    manifest = manifest_path.read_text(encoding="utf-8")
    # _seed_valid_episode creates a 6.0s beat (> default beat_max_sec=5.5s).
    assert "6.0" in manifest or "duration_sec" in manifest

    probe_ok = StreamProbeInfo(
        video_codec="h264",
        width=1920,
        height=1080,
        fps=30.0,
        audio_codec="aac",
        sample_rate=44100,
        channel_layout="mono",
        duration_sec=18.0,
    )
    loud_ok = LoudnessMetrics(
        integrated_lufs=-14.0,
        lra_lu=3.0,
        true_peak_dbfs=-1.2,
    )
    report, _ = run_prepublish_qa(
        ep_dir,
        cfg,
        stream_probe_fn=lambda _p, _d: probe_ok,
        loudness_fn=lambda _p: loud_ok,
    )
    assert report.passed is True
    assert any("5.5s" in w and "long visual hold" in w for w in report.warnings)


def test_stat_card_numeric_consistency_warns_only_on_mismatch(
    tmp_path: Path,
) -> None:
    """check_source_citations warns when stat_card digits disagree with beat text."""
    from src.qa import check_source_citations
    from src.schemas import CardSpec, EpisodeScript, ScriptBeat, StorySourceRef

    ep_dir = tmp_path / "ep_stat"
    ep_dir.mkdir(parents=True)
    script = EpisodeScript(
        run_date=date(2026, 12, 27),
        approved=True,
        episode_title="Stat Check",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Test",
                source_name="Test",
                url="https://example.com/s1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_ok",
                story_id="s1",
                section="story",
                chapter_title="Ok",
                narration="Aaj 1200 crore ka nivesh approve hua hai.",
                english_text="Investment of Rs 1,200 crore was approved today.",
                visual_type="stat_card",
                card=CardSpec(
                    headline="Investment",
                    stat_value="Rs 1,200 Cr",
                    stat_label="Approved",
                    source_label="Source: Test",
                ),
                on_screen_source="Source: Test",
                source_url="https://example.com/s1",
            ),
            ScriptBeat(
                beat_id="beat_bad",
                story_id="s1",
                section="story",
                chapter_title="Mismatch",
                narration="Sarkar ne 15 saal ka plan announce kiya hai.",
                english_text="The government announced a 15-year plan.",
                visual_type="stat_card",
                card=CardSpec(
                    headline="Plan Horizon",
                    stat_value="17 Years",
                    stat_label="Target",
                    source_label="Source: Test",
                ),
                on_screen_source="Source: Test",
                source_url="https://example.com/s1",
            ),
        ],
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(), encoding="utf-8")
    res = check_source_citations(ep_dir, allow_unapproved=True)
    assert res.details["stat_card_mismatches"] == 1
    assert any("beat_bad" in w and "17" in w for w in res.warnings)
    assert not any("beat_ok" in w for w in res.warnings)


def test_stat_card_word_numbers_reduce_false_positives_and_catch_decimal_mismatch(
    tmp_path: Path,
) -> None:
    """Spelled-out English numbers match cards while 40.5 vs 44.5 still warns."""
    from src.qa import check_source_citations
    from src.schemas import CardSpec, EpisodeScript, ScriptBeat, StorySourceRef

    ep_dir = tmp_path / "ep_words"
    ep_dir.mkdir(parents=True)
    ref = StorySourceRef(
        story_id="s1",
        title="Test",
        source_name="Test",
        url="https://example.com/s1",
    )

    def _beat(bid: str, nar: str, eng: str, stat: str) -> ScriptBeat:
        return ScriptBeat(
            beat_id=bid,
            story_id="s1",
            section="story",
            chapter_title="Stat",
            narration=nar,
            english_text=eng,
            visual_type="stat_card",
            card=CardSpec(
                headline="Stat",
                stat_value=stat,
                stat_label="Label",
                source_label="Source: Test",
            ),
            on_screen_source="Source: Test",
            source_url="https://example.com/s1",
        )

    script = EpisodeScript(
        run_date=date(2026, 12, 27),
        approved=True,
        episode_title="Word Numbers",
        stories_used=[ref],
        beats=[
            _beat(
                "b_eight",
                "Economy aath percent grow hui.",
                "Grew eight percent.",
                "8% GDP",
            ),
            _beat(
                "b_tf",
                "Cheques twenty-five lakh ke diye gaye.",
                "Cheques of twenty-five lakh rupees.",
                "₹25 Lakh",
            ),
            _beat(
                "b_age",
                "Nominee seventy-three years ke hain.",
                "Nominee is seventy-three years old.",
                "Age 73",
            ),
            _beat(
                "b_clock",
                "Border par round-the-clock monitoring.",
                "Round-the-clock monitoring at border.",
                "24 Hours",
            ),
            _beat(
                "b_dec_bad",
                "Milk ne chalis point paanch crore record kiye.",
                "Milk recorded forty point five crore purchases.",
                "44.5 Crore",
            ),
        ],
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(), encoding="utf-8")
    res = check_source_citations(ep_dir, allow_unapproved=True)
    assert res.details["stat_card_mismatches"] == 1
    assert any("b_dec_bad" in w and "44.5" in w for w in res.warnings)
    for ok_id in ("b_eight", "b_tf", "b_age", "b_clock"):
        assert not any(ok_id in w for w in res.warnings)


def test_qa_accepts_committed_fixtures() -> None:
    """T-E2: committed tests/fixtures/ match StoriesBundle & EpisodeScript schemas."""
    fx = Path(__file__).parent / "fixtures"
    stories = StoriesBundle.model_validate_json(
        (fx / "stories.json").read_text(encoding="utf-8")
    )
    script = EpisodeScript.model_validate_json(
        (fx / "script.json").read_text(encoding="utf-8")
    )
    assert stories.stories and script.beats
    assert script.language_mode == "hinglish_audio_en_text"
    total_bytes = sum(p.stat().st_size for p in fx.iterdir() if p.is_file())
    assert total_bytes < 200 * 1024


def test_check_source_citations_enforces_max_stories(tmp_path: Path) -> None:
    """check_source_citations fails when stories_used exceeds max_stories."""
    from src.qa import check_source_citations

    ep_dir = tmp_path / "2026-12-28"
    ep_dir.mkdir(parents=True)
    refs = [
        StorySourceRef(
            story_id=f"s{i}",
            title=f"Story {i}",
            url=f"https://example.com/{i}",  # type: ignore[arg-type]
            source_name="Example",
        )
        for i in range(11)
    ]
    beats = [
        ScriptBeat(
            beat_id=f"b{i}",
            story_id=f"s{i}",
            section="story",
            narration="Aaj sarkar ne naya faisla liya hai.",
            on_screen_text=f"Story {i}",
            source_url=f"https://example.com/{i}",  # type: ignore[arg-type]
            on_screen_source="Example",
            visual_type="stock_photo",
            visual_query="india parliament",
        )
        for i in range(11)
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 28),
        episode_title="Daily Briefing",
        approved=True,
        stories_used=refs,
        beats=beats,
    )
    (ep_dir / "script.json").write_text(script.model_dump_json(), encoding="utf-8")
    res_fail = check_source_citations(ep_dir, allow_unapproved=True, max_stories=10)
    assert res_fail.passed is False
    assert any("11 stories" in e and "max_stories=10" in e for e in res_fail.errors)
    res_ok = check_source_citations(ep_dir, allow_unapproved=True, max_stories=11)
    assert res_ok.passed is True


def _make_gap_beat(
    beat_id: str,
    *,
    section: str = "story",
    visual_type: str = "stock_photo",
    narration: str = "Aaj desh mein ek bada economic update aaya hai.",
    story_id: str | None = "s1",
) -> ScriptBeat:
    kwargs: dict[str, object] = {
        "beat_id": beat_id,
        "section": section,
        "narration": narration,
        "on_screen_text": f"Headline {beat_id}",
        "visual_type": visual_type,
        "on_screen_source": "Source: PIB",
    }
    if section in {"story", "context"}:
        kwargs["story_id"] = story_id or "s1"
        kwargs["source_url"] = "https://example.com/s1"
    if visual_type == "stock_photo":
        kwargs["visual_query"] = "new delhi parliament"
    elif visual_type == "stat_card":
        kwargs["stat_value"] = "6.5%"
        kwargs["stat_label"] = "Repo Rate"
    return ScriptBeat(**kwargs)  # type: ignore[arg-type]


def _make_gap_asset(beat_id: str, provider: str = "unsplash") -> VisualAsset:
    return VisualAsset(
        beat_id=beat_id,
        local_path=f"{beat_id}.png",
        provider=provider,  # type: ignore[arg-type]
        license="Original Branded Card" if provider == "local_card" else "Unsplash",
        source_url="local" if provider == "local_card" else f"https://u.test/{beat_id}",
        width=1920,
        height=1080,
        story_source_url="https://example.com/s1",
    )


def _gap_script(beats: list[ScriptBeat]) -> EpisodeScript:
    return EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=True,
        episode_title="Gap Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Story 1",
                source_name="PIB",
                url="https://example.com/s1",
            )
        ],
        beats=beats,
    )


def test_f43_opening_window_fails_even_for_exempt_card() -> None:
    """F43: any card inside the opening 5s fails with zero exemptions."""
    from src.qa import evaluate_image_gaps

    beats = [
        _make_gap_beat("b0", section="story", visual_type="stat_card"),
        _make_gap_beat("b1"),
    ]
    res = evaluate_image_gaps(
        _gap_script(beats),
        {"b0": _make_gap_asset("b0", "local_card"), "b1": _make_gap_asset("b1")},
        {"b0": 4.0, "b1": 40.0},
    )
    assert res.passed is False
    assert res.details["opening_card_beat_ids"] == ["b0"]
    assert any("Opening image gap" in e for e in res.errors)


def test_f43_consecutive_card_limit_and_f42_non_stock_fallback() -> None:
    """F43/F42: consecutive >6s non-exempt cards fail; headline_card warns too."""
    from src.qa import evaluate_image_gaps

    beats = [
        _make_gap_beat("b0"),
        _make_gap_beat("b1", section="context", visual_type="headline_card"),
        _make_gap_beat("b2", section="context", visual_type="stock_photo"),
        _make_gap_beat("b3"),
    ]
    assets = {
        "b0": _make_gap_asset("b0", "unsplash"),
        "b1": _make_gap_asset("b1", "local_card"),
        "b2": _make_gap_asset("b2", "local_card"),
        "b3": _make_gap_asset("b3", "unsplash"),
    }
    res_fail = evaluate_image_gaps(
        _gap_script(beats),
        assets,
        {"b0": 10.0, "b1": 3.5, "b2": 3.0, "b3": 80.0},
    )
    assert res_fail.passed is False
    assert res_fail.details["fallback_beat_ids"] == ["b1", "b2"]
    assert any("b1" in w and "headline_card" in w for w in res_fail.warnings)
    assert any("Consecutive non-photo gap 6.50s" in e for e in res_fail.errors)

    res_ok = evaluate_image_gaps(
        _gap_script(beats),
        assets,
        {"b0": 10.0, "b1": 3.0, "b2": 3.0, "b3": 80.0},
    )
    assert res_ok.passed is True


def test_f43_share_limit_fails_over_10_pct_and_exempts_stat_and_outro() -> None:
    """F43: >10% non-exempt cards fail; stat_card and outro are exempt after 5s."""
    from src.qa import evaluate_image_gaps

    beats = [
        _make_gap_beat("b0"),
        _make_gap_beat("b1", section="context", visual_type="quote_card"),
        _make_gap_beat("b2"),
        _make_gap_beat("b3", section="context", visual_type="stock_photo"),
        _make_gap_beat("b4", section="context", visual_type="stat_card"),
        _make_gap_beat(
            "b5", section="outro", visual_type="chapter_card", story_id=None
        ),
    ]
    assets = {
        "b0": _make_gap_asset("b0", "unsplash"),
        "b1": _make_gap_asset("b1", "local_card"),
        "b2": _make_gap_asset("b2", "unsplash"),
        "b3": _make_gap_asset("b3", "local_card"),
        "b4": _make_gap_asset("b4", "local_card"),
        "b5": _make_gap_asset("b5", "local_card"),
    }
    # Non-exempt fallbacks: 6 + 6 = 12s / 100s = 12% -> fail.
    res_fail = evaluate_image_gaps(
        _gap_script(beats),
        assets,
        {"b0": 35.0, "b1": 6.0, "b2": 33.0, "b3": 6.0, "b4": 12.0, "b5": 8.0},
    )
    assert res_fail.passed is False
    assert any("Non-photo share 12.0%" in e for e in res_fail.errors)
    assert res_fail.details["exempt_card_beat_ids"] == ["b4", "b5"]

    # Non-exempt fallbacks: 5 + 5 = 10s / 100s = 10% (stat + outro = 20s) -> pass!
    res_ok = evaluate_image_gaps(
        _gap_script(beats),
        assets,
        {"b0": 35.0, "b1": 5.0, "b2": 35.0, "b3": 5.0, "b4": 12.0, "b5": 8.0},
    )
    assert res_ok.passed is True
    assert res_ok.details["non_photo_share_pct"] == 10.0


def test_f43_post_visuals_stage_fails_closed_with_estimated_durations(
    tmp_path: Path,
) -> None:
    """F43: _run_visuals hard-fails before render when visuals.json fails gap gate."""
    import pytest

    from src.pipeline.stages import PipelineStageRunners, _run_visuals
    from src.schemas import VisualsManifest

    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2027-01-01"
    (ep_dir / "visuals").mkdir(parents=True)
    beats = [_make_gap_beat("b0"), _make_gap_beat("b1")]
    (ep_dir / "script.json").write_text(
        _gap_script(beats).model_dump_json(indent=2), encoding="utf-8"
    )
    assets = [_make_gap_asset("b0", "local_card"), _make_gap_asset("b1", "unsplash")]
    vis_path = ep_dir / "visuals" / "visuals.json"
    vis_path.write_text(
        VisualsManifest(run_date=date(2027, 1, 1), assets=assets).model_dump_json(
            indent=2
        ),
        encoding="utf-8",
    )

    runners = PipelineStageRunners(
        visuals_fn=lambda **_kw: (assets, None, vis_path)
    )
    with pytest.raises(RuntimeError, match="Post-visuals image-gap gate failed"):
        _run_visuals(cfg, ep_dir, allow_unapproved=False, runners=runners)
