"""Unit and integration tests for per-story Reels/Shorts & IG carousel export."""

from __future__ import annotations

import math
from array import array
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from src.config_loader import AppConfig, load_config
from src.qa import probe_video_streams
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)
from src.social_export import (
    _select_beats_for_shorts_cap,
    export_episode_social,
    extract_story_groups,
)
from src.tts import (
    BeatAudioTiming,
    SpeechWindow,
    TtsTimingsReport,
    _pcm_to_wav_bytes,
    measure_wav_duration,
)


def _tone_wav(path: Path, duration_sec: float, freq_hz: float = 440.0) -> None:
    rate = 24000
    count = int(round(duration_sec * rate))
    buf = array(
        "h",
        [
            int(10000 * math.sin(2.0 * math.pi * freq_hz * i / rate))
            for i in range(count)
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_pcm_to_wav_bytes(buf, rate))


def _photo_jpg(path: Path, width: int = 1280, height: int = 720) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), (38, 92, 148)).save(path, format="JPEG")


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    cfg = load_config(env_file=env_file)
    return cfg.model_copy(update={"project_root": tmp_path})


def test_extract_story_groups_and_shorts_60s_cap() -> None:
    """Intro/outro are excluded and stories longer than 59s are capped cleanly."""
    script = EpisodeScript(
        run_date=date(2026, 12, 19),
        approved=True,
        episode_title="Test Briefing",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="RBI Updates Policy",
                source_name="Livemint",
                url="https://example.com/rbi",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="नमस्कार",
                on_screen_text="Welcome",
                visual_type="chapter_card",
                visual_query="NAFO",
                on_screen_source="NAFO",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="RBI Policy",
                narration="आरबीआई अपडेट।",
                on_screen_text="RBI Policy Update",
                visual_type="stock_photo",
                visual_query="rbi building",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/rbi",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="s1",
                section="context",
                chapter_title="RBI Policy",
                narration="दर स्थिर रही।",
                on_screen_text="Repo Rate Steady",
                visual_type="stat_card",
                visual_query="rate card",
                stat_value="6.5%",
                stat_label="Repo Rate",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/rbi",
            ),
            ScriptBeat(
                beat_id="beat_03",
                section="outro",
                chapter_title="Outro",
                narration="धन्यवाद",
                on_screen_text="Thank You",
                visual_type="chapter_card",
                visual_query="Outro",
                on_screen_source="NAFO",
            ),
        ],
    )
    groups = extract_story_groups(script)
    assert len(groups) == 1
    assert groups[0][0].story_id == "s1"
    assert [b.beat_id for b in groups[0][1]] == ["beat_01", "beat_02"]

    timing_map = {
        "beat_01": BeatTiming(
            beat_id="beat_01",
            audio_path="a.wav",
            duration_sec=35.0,
            visual_asset=VisualAsset(
                beat_id="beat_01",
                local_path="a.jpg",
                provider="unsplash",
                license="Unsplash",
                source_url="https://unsplash.com/a",
                width=1080,
                height=720,
            ),
        ),
        "beat_02": BeatTiming(
            beat_id="beat_02",
            audio_path="b.wav",
            duration_sec=30.0,
            visual_asset=VisualAsset(
                beat_id="beat_02",
                local_path="b.png",
                provider="local_card",
                license="Original",
                source_url="local",
                width=1920,
                height=1080,
            ),
        ),
    }
    capped = _select_beats_for_shorts_cap(groups[0][1], timing_map, 0.15)
    assert [b.beat_id for b in capped] == ["beat_01"]


def test_export_episode_social_carousels_and_shorts_end_to_end(
    tmp_path: Path,
) -> None:
    """Exports 1080x1920 Shorts MP4s and 1080x1350 IG carousels per story."""
    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-19"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    ep_dir.mkdir(parents=True)

    wav1 = audio_dir / "beat_01.wav"
    wav2 = audio_dir / "beat_02.wav"
    wav3 = audio_dir / "beat_03.wav"
    _tone_wav(wav1, 1.0, 440.0)
    _tone_wav(wav2, 1.0, 520.0)
    _tone_wav(wav3, 1.0, 600.0)

    photo1 = vis_dir / "beat_01.jpg"
    card2 = vis_dir / "beat_02.png"
    photo3 = vis_dir / "beat_03.jpg"
    _photo_jpg(photo1)
    Image.new("RGB", (1920, 1080), (44, 6, 14)).save(card2, format="PNG")
    _photo_jpg(photo3)

    script = EpisodeScript(
        run_date=date(2026, 12, 19),
        approved=False,
        style_preset="briefing_16x9",
        episode_title="Daily Briefing",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="ISRO Completes Gaganyaan Test",
                source_name="The Hindu",
                url="https://example.com/isro",
            ),
            StorySourceRef(
                story_id="s2",
                title="Data Center Capacity Expands",
                source_name="Economic Times",
                url="https://example.com/dc",
            ),
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Welcome",
                narration="नमस्कार",
                on_screen_text="Welcome",
                visual_type="chapter_card",
                visual_query="NAFO",
                on_screen_source="NAFO",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="ISRO Test",
                category="TECH",
                narration="इसरो ने परीक्षण पूरा किया।",
                on_screen_text="ISRO Completes Module Trial",
                visual_type="stock_photo",
                visual_query="space launch pad",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/isro",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="s1",
                section="context",
                chapter_title="ISRO Test",
                category="TECH",
                narration="कुल क्षमता अट्ठाईस गीगावाट है।",
                on_screen_text="Key Milestone Reached",
                visual_type="stat_card",
                visual_query="milestone",
                stat_value="28 GW",
                stat_label="Capacity Added",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/isro",
            ),
            ScriptBeat(
                beat_id="beat_03",
                story_id="s2",
                section="story",
                chapter_title="Data Centers",
                category="BUSINESS",
                narration="डेटा सेंटर निवेश बढ़ा।",
                on_screen_text="New Power Capacity Added",
                visual_type="stock_photo",
                visual_query="server room",
                on_screen_source="Source: Economic Times",
                source_url="https://example.com/dc",
            ),
        ],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    manifest = EpisodeManifest(
        run_date=date(2026, 12, 19),
        style_preset="briefing_16x9",
        total_duration_sec=3.5,
        beats=[
            BeatTiming(
                beat_id="beat_01",
                audio_path=str(wav1),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path=str(photo1),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/1",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path=str(wav2),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_02",
                    local_path=str(photo1),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/2",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_03",
                audio_path=str(wav3),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_03",
                    local_path=str(photo3),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/3",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    timings = TtsTimingsReport(
        run_date=date(2026, 12, 19),
        voice_id="Puck",
        total_duration_sec=3.5,
        full_audio_path=str(wav1),
        beats=[
            BeatAudioTiming(
                beat_id="beat_01",
                story_id="s1",
                audio_path=str(wav1),
                duration_sec=1.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
                speech_windows=[SpeechWindow(start_sec=0.1, end_sec=0.9, rms=5000.0)],
            ),
            BeatAudioTiming(
                beat_id="beat_02",
                story_id="s1",
                audio_path=str(wav2),
                duration_sec=1.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
            BeatAudioTiming(
                beat_id="beat_03",
                story_id="s2",
                audio_path=str(wav3),
                duration_sec=1.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
        ],
    )
    (audio_dir / "timings.json").write_text(
        timings.model_dump_json(indent=2), encoding="utf-8"
    )

    with pytest.raises(PermissionError, match="not approved"):
        export_episode_social(script_path, cfg, output_dir=ep_dir)

    script.approved = True
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    # F9: approved script alone must be blocked without passing QA + video review.
    with pytest.raises(PermissionError, match="qa_report.json"):
        export_episode_social(script_path, cfg, output_dir=ep_dir)

    from src.qa import PrePublishQaReport
    from src.video_review import record_video_review

    (ep_dir / "qa_report.json").write_text(
        PrePublishQaReport(
            run_date=date(2026, 12, 19), episode_dir=str(ep_dir), passed=True
        ).model_dump_json(),
        encoding="utf-8",
    )
    with pytest.raises(PermissionError, match="video-review sign-off"):
        export_episode_social(script_path, cfg, output_dir=ep_dir)

    record_video_review(ep_dir, approve=True)

    report, report_path = export_episode_social(
        script_path,
        cfg,
        output_dir=ep_dir,
        preferred_encoder="libx264",
    )
    assert report_path.is_file()
    assert len(report.shorts) == 2
    assert len(report.posts) == 2

    # Check 9:16 Reels/Shorts MP4 geometry & native 9:16 card re-render.
    short1 = report.shorts[0]
    info = probe_video_streams(Path(short1.video_path))
    assert (info.width, info.height) == (1080, 1920)
    assert Path(short1.captions_path).is_file()
    assert Path(short1.caption_text_path).is_file()
    native_card = Path(short1.output_dir) / "visuals" / "beat_02.png"
    with Image.open(native_card) as card_img:
        assert card_img.size == (1080, 1920)

    # Verify 0.5s lead delay on beat_01 WAV + shifted speech window + branding outro.
    short_dir = Path(short1.output_dir)
    assert measure_wav_duration(short_dir / "audio" / "beat_01.wav") == pytest.approx(
        1.5, abs=0.02
    )
    short_timings = TtsTimingsReport.model_validate_json(
        (short_dir / "audio" / "timings.json").read_text(encoding="utf-8")
    )
    assert short_timings.beats[0].speech_windows[0].start_sec == pytest.approx(
        0.6, abs=0.01
    )
    assert short_timings.beats[-1].beat_id == "beat_outro"
    short_script = EpisodeScript.model_validate_json(
        (short_dir / "script.json").read_text(encoding="utf-8")
    )
    assert short_script.beats[-1].section == "outro"
    assert short_script.beats[-1].visual_type == "chapter_card"
    outro_card = short_dir / "visuals" / "beat_outro.png"
    with Image.open(outro_card) as outro_img:
        assert outro_img.size == (1080, 1920)
    assert short1.duration_sec == pytest.approx(4.9, abs=0.25)

    # Check 1080x1350 (4:5) IG carousel slides.
    post1 = report.posts[0]
    assert len(post1.slide_paths) == 4  # cover + 2 beats + sources
    for slide in post1.slide_paths:
        with Image.open(slide) as img:
            assert img.size == (1080, 1350)
    assert Path(post1.caption_text_path).is_file()


def test_export_episode_social_story_ids_partial_and_merge(tmp_path: Path) -> None:
    """Task 10.4: --story-ids re-exports subset, keeps indices & merges report."""
    from src.social_export import _parse_story_ids

    assert _parse_story_ids(["s2, s1", "s2"]) == ["s2", "s1"]
    with pytest.raises(ValueError, match="at least one"):
        _parse_story_ids([" , "])

    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-28"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    audio_dir.mkdir(parents=True, exist_ok=True)
    vis_dir.mkdir(parents=True, exist_ok=True)

    wav1, wav2 = audio_dir / "beat_01.wav", audio_dir / "beat_02.wav"
    _tone_wav(wav1, 1.0, 440.0)
    _tone_wav(wav2, 1.0, 520.0)
    photo1, photo2 = vis_dir / "beat_01.jpg", vis_dir / "beat_02.jpg"
    _photo_jpg(photo1)
    _photo_jpg(photo2)

    script = EpisodeScript(
        run_date=date(2026, 12, 28),
        approved=True,
        episode_title="Partial Social Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="First Story Headline",
                source_name="The Hindu",
                url="https://example.com/s1",
            ),
            StorySourceRef(
                story_id="s2",
                title="Second Story Headline",
                source_name="Livemint",
                url="https://example.com/s2",
            ),
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="First",
                narration="Pehli khabar hai.",
                on_screen_text="First Story",
                visual_type="stock_photo",
                visual_query="city",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/s1",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="s2",
                section="story",
                chapter_title="Second",
                narration="Doosri khabar hai.",
                on_screen_text="Second Story",
                visual_type="stock_photo",
                visual_query="market",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/s2",
            ),
        ],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    manifest = EpisodeManifest(
        run_date=date(2026, 12, 28),
        total_duration_sec=2.5,
        beats=[
            BeatTiming(
                beat_id="beat_01",
                audio_path=str(wav1),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path=str(photo1),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/1",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path=str(wav2),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_02",
                    local_path=str(photo2),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/2",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    called_dirs: list[str] = []

    def _fake_assemble(
        story_script_path: Path,
        _cfg: AppConfig,
        *,
        output_dir: Path | None = None,
        **_kwargs: object,
    ) -> tuple[EpisodeManifest, Path, Path]:
        assert output_dir is not None
        called_dirs.append(output_dir.name)
        m = EpisodeManifest.model_validate_json(
            (output_dir / "manifest.json").read_text(encoding="utf-8")
        )
        mp4 = output_dir / "final.mp4"
        srt = output_dir / "captions.srt"
        mp4.write_bytes(b"fake")
        srt.write_text("", encoding="utf-8")
        return m, mp4, srt

    from src.qa import PrePublishQaReport
    from src.video_review import record_video_review

    (ep_dir / "qa_report.json").write_text(
        PrePublishQaReport(
            run_date=date(2026, 12, 27), episode_dir=str(ep_dir), passed=True
        ).model_dump_json(),
        encoding="utf-8",
    )
    record_video_review(ep_dir, approve=True)

    full_report, _ = export_episode_social(
        script_path, cfg, output_dir=ep_dir, assemble_fn=_fake_assemble
    )
    assert [s.story_id for s in full_report.shorts] == ["s1", "s2"]
    assert [p.story_id for p in full_report.posts] == ["s1", "s2"]
    assert set(called_dirs) == {"01_s1", "02_s2"}

    called_dirs.clear()
    partial_report, _ = export_episode_social(
        script_path,
        cfg,
        output_dir=ep_dir,
        include_posts=False,
        story_ids=["s2"],
        assemble_fn=_fake_assemble,
    )
    assert called_dirs == ["02_s2"]
    assert [s.story_id for s in partial_report.shorts] == ["s1", "s2"]
    assert [p.story_id for p in partial_report.posts] == ["s1", "s2"]
    assert Path(partial_report.shorts[1].output_dir).name == "02_s2"

    with pytest.raises(ValueError, match="Unknown story_id"):
        export_episode_social(
            script_path,
            cfg,
            output_dir=ep_dir,
            story_ids=["s_missing"],
            assemble_fn=_fake_assemble,
        )


def test_write_story_caption_clean_instagram_format(tmp_path: Path) -> None:
    """IG-1: clean narrative caption without raw URLs, bullets, or #Shorts."""
    from src.social_export import _write_story_caption

    ref = StorySourceRef(
        story_id="s_avalanche",
        title="Himachal Chamba avalanche blocks key highway",
        source_name="The Hindu",
        url="https://www.thehindu.com/news/national/example",  # type: ignore[arg-type]
    )
    beats = [
        ScriptBeat(
            beat_id="beat_01",
            story_id="s_avalanche",
            section="story",
            category="national",
            narration="Himachal ke Chamba mein avalanche se highway band hua.",
            english_text="Himachal Chamba avalanche blocks key highway",
            on_screen_text="Himachal Chamba avalanche blocks key highway",
            on_screen_source="Source: The Hindu",
            source_url=ref.url,
            visual_type="stock_photo",
            visual_query="himachal snow highway",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s_avalanche",
            section="story",
            category="national",
            narration="Rescue teams ne 40 yatriyon ko surakshit nikala.",
            english_text="Rescue teams moved 40 travellers to safety",
            on_screen_text="40 travellers rescued safely",
            on_screen_source="Source: The Hindu",
            source_url=ref.url,
            visual_type="stock_photo",
            visual_query="rescue team snow mountain",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s_avalanche",
            section="story",
            category="national",
            narration="Check details at https://example.com/raw for updates.",
            english_text="Check details at https://example.com/raw for updates",
            on_screen_text="Road clearing underway",
            on_screen_source="Source: The Hindu",
            source_url=ref.url,
            visual_type="stock_photo",
            visual_query="snow plow mountain road",
        ),
    ]

    cap_path = _write_story_caption(
        tmp_path / "caption.txt",
        ref,
        beats,
        format_label="Shorts #Reels",
    )
    text = cap_path.read_text(encoding="utf-8")

    assert "http://" not in text and "https://" not in text
    assert "• " not in text
    assert "#shorts" not in text.lower()
    assert "#instagrampost" not in text.lower()
    assert "#newscarousel" not in text.lower()
    assert "Source: The Hindu" in text
    assert "Rescue teams moved 40 travellers to safety." in text
    assert "#himachal" in text
    assert "#chamba" in text
    assert "#avalanche" in text
    assert "#nafo" in text
    hashtag_line = text.strip().splitlines()[-1]
    assert len(hashtag_line.split()) <= 5
    # Title sentence should not be duplicated in the narrative summary paragraph.
    assert text.count("Himachal Chamba avalanche blocks key highway") == 1


def test_export_episode_social_separate_reel_and_post_ids(tmp_path: Path) -> None:
    """IG-2: disjoint --reel-story-ids / --post-story-ids enforce separation."""
    from src.qa import PrePublishQaReport
    from src.video_review import record_video_review

    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2026-12-27"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    audio_dir.mkdir(parents=True, exist_ok=True)
    vis_dir.mkdir(parents=True, exist_ok=True)

    photo = tmp_path / "src_ig2.jpg"
    _photo_jpg(photo)
    wav = audio_dir / "beat_01.wav"
    _tone_wav(wav, 1.0, 440.0)
    wav2 = audio_dir / "beat_02.wav"
    _tone_wav(wav2, 1.0, 520.0)

    def _ref(sid: str, title: str) -> StorySourceRef:
        return StorySourceRef(
            story_id=sid,
            title=title,
            source_name="Example",
            url=f"https://example.com/{sid}",  # type: ignore[arg-type]
        )

    def _beat(bid: str, sid: str, text: str) -> ScriptBeat:
        return ScriptBeat(
            beat_id=bid,
            story_id=sid,
            section="story",
            narration=f"Aaj {text} ke baare mein badi khabar.",
            on_screen_text=text,
            on_screen_source="Source: Example",
            source_url=f"https://example.com/{sid}",  # type: ignore[arg-type]
            visual_type="stock_photo",
            visual_query="india city street",
        )

    script = EpisodeScript(
        run_date=date(2026, 12, 27),
        episode_title="IG-2 Test",
        stories_used=[_ref("s1", "Story One"), _ref("s2", "Story Two")],
        beats=[
            _beat("beat_01", "s1", "Story One"),
            _beat("beat_02", "s2", "Story Two"),
        ],
        approved=True,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    manifest = EpisodeManifest(
        run_date=date(2026, 12, 27),
        total_duration_sec=2.0,
        beats=[
            BeatTiming(
                beat_id="beat_01",
                audio_path=str(wav),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path=str(photo),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/1",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path=str(wav2),
                duration_sec=1.0,
                visual_asset=VisualAsset(
                    beat_id="beat_02",
                    local_path=str(photo),
                    provider="unsplash",
                    license="Unsplash",
                    source_url="https://unsplash.com/2",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    (ep_dir / "qa_report.json").write_text(
        PrePublishQaReport(
            run_date=date(2026, 12, 27), episode_dir=str(ep_dir), passed=True
        ).model_dump_json(),
        encoding="utf-8",
    )
    record_video_review(ep_dir, approve=True)

    def _fake_assemble(
        story_script_path: Path,
        _cfg: object,
        *,
        output_dir: Path | None = None,
        **_kw: object,
    ) -> tuple[EpisodeManifest, Path, Path]:
        assert output_dir is not None
        mp4 = output_dir / "final.mp4"
        srt = output_dir / "captions.srt"
        mp4.write_bytes(b"mp4")
        srt.write_text("", encoding="utf-8")
        return manifest, mp4, srt

    with pytest.raises(ValueError, match="separate stories"):
        export_episode_social(
            script_path,
            cfg,
            output_dir=ep_dir,
            short_story_ids=["s1"],
            post_story_ids=["s1", "s2"],
            assemble_fn=_fake_assemble,
        )

    with pytest.raises(ValueError, match="Do not combine"):
        export_episode_social(
            script_path,
            cfg,
            output_dir=ep_dir,
            story_ids=["s1"],
            short_story_ids=["s2"],
            assemble_fn=_fake_assemble,
        )

    report, _ = export_episode_social(
        script_path,
        cfg,
        output_dir=ep_dir,
        short_story_ids=["s1"],
        post_story_ids=["s2"],
        assemble_fn=_fake_assemble,
    )
    assert [s.story_id for s in report.shorts] == ["s1"]
    assert [p.story_id for p in report.posts] == ["s2"]


def test_ig4_reel_cover_gate_skips_cards_promotes_and_dedups(tmp_path: Path) -> None:
    """IG-4: skips text-only/duplicate covers, promotes unique later beat photo."""
    from src.qa import PrePublishQaReport
    from src.video_review import record_video_review

    cfg = _isolated_cfg(tmp_path)
    ep_dir = tmp_path / "output" / "2027-01-02"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    audio_dir.mkdir(parents=True, exist_ok=True)
    vis_dir.mkdir(parents=True, exist_ok=True)

    photo_a = vis_dir / "a.jpg"
    photo_b = vis_dir / "b.jpg"
    card_png = vis_dir / "card.png"
    _photo_jpg(photo_a)
    _photo_jpg(photo_b)
    Image.new("RGB", (1280, 720), (12, 23, 71)).save(card_png, format="PNG")

    wavs = {}
    for bid in ("b1", "b2", "b3", "b4", "b5"):
        w = audio_dir / f"{bid}.wav"
        _tone_wav(w, 0.8, 440.0)
        wavs[bid] = w

    def _ref(sid: str, title: str) -> StorySourceRef:
        return StorySourceRef(
            story_id=sid,
            title=title,
            source_name="The Hindu",
            url=f"https://example.com/{sid}",  # type: ignore[arg-type]
        )

    def _beat(bid: str, sid: str, vtype: str = "stock_photo") -> ScriptBeat:
        return ScriptBeat(
            beat_id=bid,
            story_id=sid,
            section="story",
            narration="Aaj badi khabar aayi hai.",
            on_screen_text=f"Headline {bid}",
            on_screen_source="Source: The Hindu",
            source_url=f"https://example.com/{sid}",  # type: ignore[arg-type]
            visual_type=vtype,  # type: ignore[arg-type]
            visual_query="india street scene",
        )

    # s1: opener photo_a (kept)
    # s2: opener card + beat 2 unique photo_b (promoted to Reel cover!)
    # s3: opener duplicate photo_a only (skipped!)
    # s4: opener local_card only (skipped!)
    script = EpisodeScript(
        run_date=date(2027, 1, 2),
        episode_title="IG-4 Test",
        stories_used=[
            _ref("s1", "Story 1"),
            _ref("s2", "Story 2"),
            _ref("s3", "Story 3"),
            _ref("s4", "Story 4"),
        ],
        beats=[
            _beat("b1", "s1"),
            _beat("b2", "s2", "headline_card"),
            _beat("b3", "s2", "stock_photo"),
            _beat("b4", "s3"),
            _beat("b5", "s4", "headline_card"),
        ],
        approved=True,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    def _va(bid: str, path: Path, provider: str = "unsplash") -> VisualAsset:
        return VisualAsset(
            beat_id=bid,
            local_path=str(path),
            provider=provider,  # type: ignore[arg-type]
            license="Unsplash" if provider != "local_card" else "Original",
            source_url=(
                "https://unsplash.com/x" if provider != "local_card" else "local"
            ),
            width=1280,
            height=720,
        )

    manifest = EpisodeManifest(
        run_date=date(2027, 1, 2),
        total_duration_sec=4.0,
        beats=[
            BeatTiming(
                beat_id="b1",
                audio_path=str(wavs["b1"]),
                duration_sec=0.8,
                visual_asset=_va("b1", photo_a),
            ),
            BeatTiming(
                beat_id="b2",
                audio_path=str(wavs["b2"]),
                duration_sec=0.8,
                visual_asset=_va("b2", card_png, "local_card"),
            ),
            BeatTiming(
                beat_id="b3",
                audio_path=str(wavs["b3"]),
                duration_sec=0.8,
                visual_asset=_va("b3", photo_b),
            ),
            BeatTiming(
                beat_id="b4",
                audio_path=str(wavs["b4"]),
                duration_sec=0.8,
                visual_asset=_va("b4", photo_a),
            ),
            BeatTiming(
                beat_id="b5",
                audio_path=str(wavs["b5"]),
                duration_sec=0.8,
                visual_asset=_va("b5", card_png, "local_card"),
            ),
        ],
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    (ep_dir / "qa_report.json").write_text(
        PrePublishQaReport(
            run_date=date(2027, 1, 2), episode_dir=str(ep_dir), passed=True
        ).model_dump_json(),
        encoding="utf-8",
    )
    record_video_review(ep_dir, approve=True)

    captured_s2_cover: dict[str, str] = {}

    def _fake_assemble(
        story_script_path: Path,
        _cfg: object,
        *,
        output_dir: Path | None = None,
        **_kw: object,
    ) -> tuple[EpisodeManifest, Path, Path]:
        assert output_dir is not None
        sm = EpisodeManifest.model_validate_json(
            (output_dir / "manifest.json").read_text(encoding="utf-8")
        )
        if output_dir.name == "02_s2":
            captured_s2_cover["path"] = sm.beats[0].visual_asset.local_path
            captured_s2_cover["provider"] = sm.beats[0].visual_asset.provider
        mp4 = output_dir / "final.mp4"
        srt = output_dir / "captions.srt"
        mp4.write_bytes(b"mp4")
        srt.write_text("", encoding="utf-8")
        return sm, mp4, srt

    report, _ = export_episode_social(
        script_path,
        cfg,
        output_dir=ep_dir,
        include_posts=False,
        assemble_fn=_fake_assemble,
    )
    assert [s.story_id for s in report.shorts] == ["s1", "s2"]
    assert captured_s2_cover["provider"] == "unsplash"
    assert Path(captured_s2_cover["path"]).resolve() == photo_b.resolve()

    # Override flag allows exporting all 4 stories when explicitly requested.
    report_all, _ = export_episode_social(
        script_path,
        cfg,
        output_dir=ep_dir,
        include_posts=False,
        require_photo_cover=False,
        assemble_fn=_fake_assemble,
    )
    assert [s.story_id for s in report_all.shorts] == ["s1", "s2", "s3", "s4"]
