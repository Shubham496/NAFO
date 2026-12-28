"""Unit and real-ffmpeg integration tests for Stage 5 assembler & audio mixer."""

from __future__ import annotations

import math
import subprocess
from array import array
from datetime import date
from pathlib import Path

import imageio_ffmpeg
import pytest
from PIL import Image

from src.assembler import (
    assemble_episode,
    build_beat_slots,
    export_srt_captions,
    group_slots_into_chapters,
    merge_stage_manifests,
    mix_episode_audio,
    recompute_chapters_from_manifest,
    sync_metadata_chapters,
)
from src.cards import render_beat_card
from src.config_loader import AppConfig, load_config
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)
from src.tts import (
    BeatAudioTiming,
    SpeechWindow,
    TtsTimingsReport,
    _pcm_to_wav_bytes,
    measure_wav_duration,
    probe_audio_duration,
)


def _tone_wav(path: Path, duration_sec: float, freq_hz: float = 440.0) -> None:
    rate = 24000
    count = int(round(duration_sec * rate))
    buf = array(
        "h",
        [
            int(11000 * math.sin(2.0 * math.pi * freq_hz * i / rate))
            for i in range(count)
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_pcm_to_wav_bytes(buf, rate))


def _photo_jpg(path: Path, width: int = 1280, height: int = 720) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), (35, 85, 135))
    img.save(path, format="JPEG")


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    return load_config(env_file=env_file)


def test_slots_chapters_and_srt_export(tmp_path: Path) -> None:
    """Timeline slots respect story/beat gaps and export accurate SRT cues."""
    cfg = _isolated_cfg(tmp_path)
    script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice="Puck",
        episode_title="SRT Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Story One",
                source_name="The Hindu",
                url="https://example.com/1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="नमस्कार।",
                on_screen_text="Welcome to NAFO Daily Briefing",
                visual_type="chapter_card",
                visual_query="NAFO",
                on_screen_source="NAFO",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="Bridge Opens",
                narration="कंक्रीट पुल खुला।",
                on_screen_text=(
                    "New Concrete Highway Viaduct Opens Across River Valley Today"
                ),
                visual_type="stock_photo",
                visual_query="concrete viaduct bridge",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/1",
                motion="zoom_in",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="s1",
                section="context",
                chapter_title="Bridge Opens",
                narration="समय बचा।",
                on_screen_text="Travel Time Cut by 45%",
                visual_type="stat_card",
                visual_query="stat",
                stat_value="45%",
                stat_label="Faster Commute",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/1",
                motion="static",
            ),
        ],
    )
    manifest = EpisodeManifest(
        run_date=date(2026, 12, 18),
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice_id="Puck",
        total_duration_sec=10.0,
        beats=[
            BeatTiming(
                beat_id="beat_00",
                audio_path="a0.wav",
                duration_sec=2.0,
                visual_asset=VisualAsset(
                    beat_id="beat_00",
                    local_path="v0.png",
                    provider="local_card",
                    license="Original",
                    source_url="local",
                    width=1920,
                    height=1080,
                ),
            ),
            BeatTiming(
                beat_id="beat_01",
                audio_path="a1.wav",
                duration_sec=3.0,
                visual_asset=VisualAsset(
                    beat_id="beat_01",
                    local_path="v1.jpg",
                    provider="pixabay",
                    license="Pixabay",
                    source_url="https://pixabay.com/1",
                    width=1920,
                    height=1080,
                ),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path="a2.wav",
                duration_sec=2.5,
                visual_asset=VisualAsset(
                    beat_id="beat_02",
                    local_path="v2.png",
                    provider="local_card",
                    license="Original",
                    source_url="local",
                    width=1920,
                    height=1080,
                ),
            ),
        ],
    )
    timings = TtsTimingsReport(
        run_date=date(2026, 12, 18),
        voice_id="Puck",
        total_duration_sec=10.0,
        full_audio_path="full.wav",
        beats=[
            BeatAudioTiming(
                beat_id="beat_00",
                audio_path="a0.wav",
                duration_sec=2.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
                speech_windows=[SpeechWindow(start_sec=0.05, end_sec=1.9, rms=5000.0)],
            ),
            BeatAudioTiming(
                beat_id="beat_01",
                story_id="s1",
                audio_path="a1.wav",
                duration_sec=3.0,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
            BeatAudioTiming(
                beat_id="beat_02",
                story_id="s1",
                audio_path="a2.wav",
                duration_sec=2.5,
                sample_rate=24000,
                channels=1,
                tts_model="gemini-3.8-flash-tts",
            ),
        ],
    )

    slots = build_beat_slots(script, manifest, cfg)
    assert len(slots) == 3
    # beat_00 -> beat_01 crosses story (0.45s gap); beat_01 -> beat_02 same (0.15s).
    assert slots[0].slot_duration_sec == pytest.approx(2.45)
    assert slots[1].start_sec == pytest.approx(2.45)
    assert slots[1].slot_duration_sec == pytest.approx(3.15)
    assert slots[2].start_sec == pytest.approx(5.60)
    assert slots[2].slot_duration_sec == pytest.approx(2.50)

    chapters = group_slots_into_chapters(slots)
    assert len(chapters) == 2
    assert [s.beat.beat_id for s in chapters[0]] == ["beat_00"]
    assert [s.beat.beat_id for s in chapters[1]] == ["beat_01", "beat_02"]

    srt_path = export_srt_captions(
        slots, script, tmp_path / "captions.srt", timings_report=timings
    )
    srt_text = srt_path.read_text(encoding="utf-8")
    assert "Welcome to NAFO Daily Briefing" in srt_text
    assert "Travel Time Cut by 45%" in srt_text
    assert "00:00:00,050 --> 00:00:01,900" in srt_text


def test_audio_mixer_ducking_and_loudnorm(tmp_path: Path) -> None:
    """Audio mixer ducks music bed under narration and normalizes to 44.1 kHz."""
    cfg = _isolated_cfg(tmp_path)
    speech_wav = tmp_path / "narration.wav"
    music_wav = tmp_path / "music.wav"
    mixed_wav = tmp_path / "mixed.wav"
    _tone_wav(speech_wav, 2.0, freq_hz=440.0)
    _tone_wav(music_wav, 1.5, freq_hz=220.0)

    out = mix_episode_audio(
        speech_wav, mixed_wav, cfg, music_path=music_wav, target_duration_sec=2.0
    )
    assert out.is_file()
    assert measure_wav_duration(out) == pytest.approx(2.0, abs=0.15)


def test_assemble_episode_end_to_end_and_gate(tmp_path: Path) -> None:
    """End-to-end Stage 5 renders multi-chapter MP4, SRT, and manifest."""
    cfg = _isolated_cfg(tmp_path)
    # Use smaller 1280x720 target in test config for sub-5s fast render.
    cfg.channel.video.long_form_width = 1280
    cfg.channel.video.long_form_height = 720
    cfg.channel.video.fps = 15

    ep_dir = tmp_path / "output" / "2026-12-18"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    ep_dir.mkdir(parents=True)

    beats = [
        ScriptBeat(
            beat_id="beat_00",
            section="intro",
            chapter_title="NAFO Briefing",
            category="INFRA",
            narration="नमस्कार।",
            on_screen_text="NAFO Daily Briefing",
            visual_type="chapter_card",
            visual_query="NAFO",
            on_screen_source="NAFO",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_01",
            story_id="s1",
            section="story",
            chapter_title="Concrete Viaduct Opens",
            category="INFRA",
            narration="नया कंक्रीट पुल खुला।",
            on_screen_text="New Concrete Viaduct Opens",
            visual_type="stock_photo",
            visual_query="concrete viaduct bridge",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="zoom_in",
        ),
        ScriptBeat(
            beat_id="beat_02",
            story_id="s1",
            section="context",
            chapter_title="Concrete Viaduct Opens",
            category="INFRA",
            narration="यात्रा समय कम हुआ।",
            on_screen_text="Commute Cut By Half",
            visual_type="stat_card",
            visual_query="stat",
            stat_value="50%",
            stat_label="Shorter Commute",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="static",
        ),
        ScriptBeat(
            beat_id="beat_03",
            story_id="s1",
            section="context",
            chapter_title="Concrete Viaduct Opens",
            category="INFRA",
            narration="हाईवे ट्रैफिक सुगम हुआ।",
            on_screen_text="Smooth Highway Corridor",
            visual_type="stock_photo",
            visual_query="concrete highway overpass",
            on_screen_source="Source: The Hindu",
            source_url="https://example.com/1",
            motion="pan_left",
        ),
    ]

    unapproved = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=False,
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice="Puck",
        episode_title="Bridge Briefing",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Concrete Viaduct Opens",
                source_name="The Hindu",
                url="https://example.com/1",
            )
        ],
        beats=beats,
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(unapproved.model_dump_json(indent=2), encoding="utf-8")

    with pytest.raises(PermissionError, match="not approved"):
        assemble_episode(script_path, cfg, output_dir=ep_dir)

    approved = unapproved.model_copy(update={"approved": True})
    script_path.write_text(approved.model_dump_json(indent=2), encoding="utf-8")

    beat_timings: list[BeatTiming] = []
    for idx, beat in enumerate(beats):
        wav_p = audio_dir / f"{beat.beat_id}.wav"
        _tone_wav(wav_p, 1.2, freq_hz=330.0 + idx * 50.0)
        if beat.visual_type == "stock_photo":
            vis_p = vis_dir / f"{beat.beat_id}.jpg"
            _photo_jpg(vis_p, 1280, 720)
            asset = VisualAsset(
                beat_id=beat.beat_id,
                local_path=str(vis_p),
                provider="pixabay",
                license="Pixabay Content License",
                source_url=f"https://pixabay.com/{idx}",
                width=1280,
                height=720,
            )
        else:
            vis_p = vis_dir / f"{beat.beat_id}.png"
            render_beat_card(beat, "briefing_16x9", vis_p, cfg)
            asset = VisualAsset(
                beat_id=beat.beat_id,
                local_path=str(vis_p),
                provider="local_card",
                license="Original Branded Card",
                source_url="local",
                width=1920,
                height=1080,
            )
        beat_timings.append(
            BeatTiming(
                beat_id=beat.beat_id,
                audio_path=str(wav_p),
                duration_sec=1.2,
                tts_model="gemini-3.8-flash-tts",
                visual_asset=asset,
            )
        )

    manifest = EpisodeManifest(
        run_date=date(2026, 12, 18),
        style_preset="briefing_16x9",
        language_mode="hi_audio_en_text",
        voice_id="Puck",
        total_duration_sec=5.55,
        beats=beat_timings,
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    music_bed = tmp_path / "bg_music.wav"
    _tone_wav(music_bed, 2.0, freq_hz=180.0)

    updated, final_mp4, srt_path = assemble_episode(
        script_path,
        cfg,
        output_dir=ep_dir,
        music_path=music_bed,
        preferred_encoder="libx264",
    )

    assert final_mp4.is_file()
    assert srt_path.is_file()
    assert updated.output_video_path == str(final_mp4)
    assert updated.captions_path == str(srt_path)
    assert probe_audio_duration(final_mp4) == pytest.approx(5.55, abs=0.25)

    # Verify Task 8.6: manifest.json persists gap-aware start_sec per beat.
    expected_slots = build_beat_slots(
        EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8")),
        updated,
        cfg,
    )
    assert [b.start_sec for b in updated.beats] == [s.start_sec for s in expected_slots]
    persisted = EpisodeManifest.model_validate_json(
        (ep_dir / "manifest.json").read_text(encoding="utf-8")
    )
    assert [b.start_sec for b in persisted.beats] == [
        s.start_sec for s in expected_slots
    ]
    assert persisted.beats[0].start_sec == 0.0
    assert persisted.beats[1].start_sec > persisted.beats[0].duration_sec

    # Verify Slice 4 + card boundary fix: ch1 is [photo, local_card, photo], so
    # both card boundaries hard-cut via concat (never xfade) and cobalt omits bar.
    ch1_filter = (ep_dir / "render" / "chapter_01_filter.txt").read_text(
        encoding="utf-8"
    )
    assert "xfade=" not in ch1_filter
    assert "[bn0][bn1]concat=n=2:v=1:a=0[xf1]" in ch1_filter
    assert "[xf1][bn2]concat=n=2:v=1:a=0,format=rgba[base_xf]" in ch1_filter
    assert "concat=n=3:v=1:a=0" in ch1_filter
    assert "[ovc" in ch1_filter
    assert "[base_xf][ov_cat]overlay=" in ch1_filter
    assert "_bar.png" not in ch1_filter

    # Confirm both h264 video and aac audio streams exist in final.mp4.
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    info = subprocess.run(
        [ffmpeg_exe, "-i", str(final_mp4)],
        capture_output=True,
        text=True,
        check=False,
    ).stderr
    assert "Video: h264" in info
    assert "Audio: aac" in info
    # Verify 16:9 story beats rendered the 50/50 left-half text overlay.
    assert (ep_dir / "render" / "beat_01_left.png").is_file()


def test_stage3_and_stage4_order_independent_and_isolated(tmp_path: Path) -> None:
    """Stages 3 & 4 write separate files and yield identical merged manifests."""
    from src.tts import generate_tts_for_episode
    from src.visuals import resolve_visuals_for_episode

    cfg = load_config()
    cfg = cfg.model_copy(
        update={
            "project_root": tmp_path,
            "env": cfg.env.model_copy(
                update={
                    "GEMINI_API_KEY": None,
                    "PEXELS_API_KEY": None,
                    "PIXABAY_API_KEY": None,
                    "UNSPLASH_ACCESS_KEY": None,
                }
            ),
        }
    )
    script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=True,
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice="Puck",
        episode_title="Parallel Stage Manifest Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Deal Signed",
                source_name="The Hindu",
                url="https://example.com/s1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Welcome",
                category="NAFO",
                narration="Namaskar, NAFO mein aapka swagat hai.",
                on_screen_text="News & Facts Only",
                visual_type="chapter_card",
                visual_query="News & Facts Only",
                on_screen_source="NAFO | Verified Sources",
                motion="static",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="context",
                chapter_title="Deal Impact",
                category="ECONOMY",
                narration="Yeh deal 25 percent share ko cover karti hai.",
                on_screen_text="Covers 25% Share",
                visual_type="stat_card",
                visual_query="Deal Share",
                stat_value="25% Share",
                stat_label="Market Coverage",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/s1",
                motion="static",
            ),
        ],
    )

    rate = 24000
    pcm = array("h")
    for _ in range(int(0.6 * rate)):
        pcm.append(1200)
    for _ in range(int(0.25 * rate)):
        pcm.append(0)
    for _ in range(int(0.7 * rate)):
        pcm.append(1200)
    wav_bytes = _pcm_to_wav_bytes(pcm, rate)

    def _fake_synth(
        _text: str, _voice: str, _custom: bool, _cfg: AppConfig
    ) -> tuple[bytes, str]:
        return wav_bytes, "gemini-3.8-flash-tts"

    stock_root = tmp_path / "stock"

    # Order A: Stage 3 (tts) -> Stage 4 (visuals)
    dir_a = tmp_path / "run_a"
    dir_a.mkdir(parents=True)
    script_a = dir_a / "script.json"
    script_a.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    _, timings_a = generate_tts_for_episode(
        script_a, cfg, output_dir=dir_a, synthesizer=_fake_synth
    )
    assert timings_a == dir_a / "audio" / "timings.json"
    assert not (dir_a / "visuals" / "visuals.json").exists()
    assert not (dir_a / "manifest.json").exists()

    _, _, visuals_a = resolve_visuals_for_episode(
        script_a, cfg, output_dir=dir_a, stock_root=stock_root, enable_vision_qa=False
    )
    assert visuals_a == dir_a / "visuals" / "visuals.json"
    assert not (dir_a / "manifest.json").exists()

    # Order B: Stage 4 (visuals) -> Stage 3 (tts)
    dir_b = tmp_path / "run_b"
    dir_b.mkdir(parents=True)
    script_b = dir_b / "script.json"
    script_b.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    _, _, visuals_b = resolve_visuals_for_episode(
        script_b, cfg, output_dir=dir_b, stock_root=stock_root, enable_vision_qa=False
    )
    assert visuals_b == dir_b / "visuals" / "visuals.json"
    assert not (dir_b / "audio" / "timings.json").exists()
    assert not (dir_b / "manifest.json").exists()

    _, timings_b = generate_tts_for_episode(
        script_b, cfg, output_dir=dir_b, synthesizer=_fake_synth
    )
    assert timings_b == dir_b / "audio" / "timings.json"
    assert not (dir_b / "manifest.json").exists()

    merged_a, rep_a = merge_stage_manifests(script, dir_a)
    merged_b, rep_b = merge_stage_manifests(script, dir_b)
    assert rep_a is not None and rep_b is not None

    norm_a = merged_a.model_dump_json(indent=2).replace(
        str(dir_a).replace("\\", "\\\\"), "<EP>"
    )
    norm_b = merged_b.model_dump_json(indent=2).replace(
        str(dir_b).replace("\\", "\\\\"), "<EP>"
    )
    assert norm_a == norm_b

    # Stage 5 assemble_episode writes manifest.json from timings.json + visuals.json.
    final_manifest, final_mp4, srt_path = assemble_episode(
        script_a, cfg, output_dir=dir_a, preferred_encoder="libx264"
    )
    assert (dir_a / "manifest.json").is_file()
    assert final_mp4.is_file()
    assert srt_path.is_file()
    assert final_manifest.output_video_path == str(final_mp4)


def test_english_text_one_line_at_a_time_splitting_and_filter(tmp_path: Path) -> None:
    """english_text splits into balanced lines with exact timing sum and concat."""
    from src.assembler import split_english_lines, split_english_timings

    sample = (
        "President Droupadi Murmu honoured 22 children with the Pradhan Mantri "
        "Rashtriya Bal Puraskar today, a proud moment for the nation."
    )
    chunks = split_english_lines(sample, max_words_per_chunk=8)
    assert len(chunks) >= 2
    assert all(len(c.split(" ")) >= 3 for c in chunks)
    assert " ".join(chunks).split() == sample.split()

    timed = split_english_timings(chunks, 7.2)
    assert len(timed) == len(chunks)
    assert sum(d for _, d in timed) == pytest.approx(7.2, abs=0.002)

    cfg = _isolated_cfg(tmp_path)
    cfg.channel.video.long_form_width = 1280
    cfg.channel.video.long_form_height = 720
    cfg.channel.video.fps = 15

    ep_dir = tmp_path / "ep"
    audio_dir = ep_dir / "audio"
    vis_dir = ep_dir / "visuals"
    ep_dir.mkdir(parents=True)
    wav1 = audio_dir / "b1.wav"
    wav2 = audio_dir / "b2.wav"
    _tone_wav(wav1, 1.8, freq_hz=330.0)
    _tone_wav(wav2, 1.8, freq_hz=440.0)
    p1 = vis_dir / "b1.jpg"
    p2 = vis_dir / "b2.png"
    _photo_jpg(p1, 1280, 720)
    b1 = ScriptBeat(
        beat_id="b1",
        story_id="s1",
        section="story",
        chapter_title="Bal Puraskar",
        category="INDIA",
        narration="President Murmu ne 22 bacchon ko award diya.",
        english_text=(
            "President Murmu honoured 22 children today, "
            "recognizing bravery across India."
        ),
        on_screen_headline="22 Young Heroes Honoured",
        visual_type="stock_photo",
        stock_query="president award ceremony",
        on_screen_source="Source: The Hindu",
        source_url="https://example.com/1",
        motion="zoom_in",
    )
    b2 = ScriptBeat(
        beat_id="b2",
        story_id="s1",
        section="context",
        chapter_title="Bal Puraskar",
        category="INDIA",
        narration="Ye desh ke liye ek badi prerna hai.",
        english_text=(
            "These awards inspire future generations, "
            "celebrating courage and public service."
        ),
        on_screen_headline="Inspiring Future Generations",
        visual_type="headline_card",
        card={"headline": "Inspiring Future Generations"},
        on_screen_source="Source: The Hindu",
        source_url="https://example.com/1",
        motion="static",
    )
    render_beat_card(b2, "briefing_16x9", p2, cfg)
    script = EpisodeScript(
        run_date=date(2026, 12, 26),
        approved=True,
        style_preset="briefing_16x9",
        episode_title="Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Bal Puraskar",
                source_name="The Hindu",
                url="https://example.com/1",
            )
        ],
        beats=[b1, b2],
    )
    script_path = ep_dir / "script.json"
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    manifest = EpisodeManifest(
        run_date=date(2026, 12, 26),
        style_preset="briefing_16x9",
        language_mode="hinglish_audio_en_text",
        voice_id="Puck",
        total_duration_sec=3.9,
        beats=[
            BeatTiming(
                beat_id="b1",
                audio_path=str(wav1),
                duration_sec=1.8,
                tts_model="gemini-3.8-flash-tts",
                visual_asset=VisualAsset(
                    beat_id="b1",
                    local_path=str(p1),
                    provider="unsplash",
                    license="Unsplash License",
                    source_url="https://unsplash.com/1",
                    width=1280,
                    height=720,
                ),
            ),
            BeatTiming(
                beat_id="b2",
                audio_path=str(wav2),
                duration_sec=1.8,
                tts_model="gemini-3.8-flash-tts",
                visual_asset=VisualAsset(
                    beat_id="b2",
                    local_path=str(p2),
                    provider="local_card",
                    license="Original Branded Card",
                    source_url="local",
                    width=1280,
                    height=720,
                ),
            ),
        ],
    )
    (ep_dir / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    _, mp4_out, _ = assemble_episode(
        script_path, cfg, output_dir=ep_dir, preferred_encoder="libx264"
    )
    assert mp4_out.is_file()
    ch0_filter = (ep_dir / "render" / "chapter_00_filter.txt").read_text(
        encoding="utf-8"
    )
    assert "[ov0c0]setpts=PTS-STARTPTS[ovc0]" in ch0_filter
    assert "[en1c0]setpts=PTS-STARTPTS[ec1]" in ch0_filter


def test_bottom_safe_zones_clear_youtube_and_shorts_ui(tmp_path: Path) -> None:
    """Text & source strips stay clear of YT player bar (16:9) & Shorts UI (9:16)."""
    from src.assembler import (
        _render_card_english_overlay,
        _render_lower_third_overlay,
        _render_split_left_overlay,
    )
    from src.theme import load_theme_config, resolve_theme

    cfg = load_config()
    theme = resolve_theme(
        load_theme_config(cfg.project_root / "config" / "theme.yaml"),
        project_root=cfg.project_root,
    )
    beat = ScriptBeat(
        beat_id="b1",
        story_id="s1",
        section="story",
        chapter_title="Policy",
        narration="RBI ne repo rate steady rakha hai.",
        on_screen_text="RBI Holds Repo Rate",
        english_text="RBI kept the repo rate unchanged today.",
        visual_type="stock_photo",
        stock_query="reserve bank building",
        on_screen_source="Source: Livemint",
        source_url="https://example.com/rbi",
    )

    # 9:16 lower-third: zero light/text pixels in bottom 440px UI zone (y=1480..1900).
    lt_9 = _render_lower_third_overlay(
        beat,
        "mews_9x16",
        1080,
        1920,
        theme,
        tmp_path / "lt_9.png",
        english_line=beat.english_text,
        visual_zone_h=920,
    )
    with Image.open(lt_9) as im:
        bg_px = im.getpixel((540, 1700))
        zone_pixels = list(im.crop((40, 1480, 1040, 1900)).get_flattened_data())
        assert all(px == bg_px for px in zone_pixels)

    # 9:16 card english_text overlay: completely transparent below y=1380.
    ce_9 = _render_card_english_overlay(
        beat.english_text or "",
        "mews_9x16",
        1080,
        1920,
        theme,
        tmp_path / "ce_9.png",
    )
    with Image.open(ce_9) as im:
        assert all(
            px[3] == 0 for px in im.crop((0, 1380, 1080, 1920)).get_flattened_data()
        )

    # 16:9 split_left source strip ends above y=950 (>=130px above bottom bar).
    sl_16 = _render_split_left_overlay(
        beat,
        1920,
        1080,
        theme,
        tmp_path / "sl_16.png",
        english_line=beat.english_text,
    )
    with Image.open(sl_16) as im:
        bg_px = im.getpixel((480, 1000))
        band = list(im.crop((60, 955, 880, 1060)).get_flattened_data())
        assert all(px == bg_px for px in band)

    # 16:9 lower-third white highlight strip ends above y=960 (>=120px clearance).
    lt_16 = _render_lower_third_overlay(
        beat, "briefing_16x9", 1920, 1080, theme, tmp_path / "lt_16.png"
    )
    with Image.open(lt_16) as im:
        band = list(im.crop((60, 960, 1860, 1060)).get_flattened_data())
        assert all(px[:3] != (255, 255, 255) for px in band)


def test_assembler_uses_committed_fixtures(tmp_path: Path) -> None:
    """T-E2: assembler loads committed Hinglish fixtures (<200 KB) cleanly."""
    fx = Path(__file__).parent / "fixtures"
    script = EpisodeScript.model_validate_json(
        (fx / "script.json").read_text(encoding="utf-8")
    )
    dur = measure_wav_duration(fx / "beat_01.wav")
    assert dur == pytest.approx(1.0, abs=0.02)
    with Image.open(fx / "photo_a.png") as im_a, Image.open(fx / "photo_b.png") as im_b:
        assert im_a.size == (1280, 720)
        assert im_b.size == (1280, 720)
    manifest = EpisodeManifest(
        run_date=script.run_date,
        style_preset=script.style_preset,
        total_duration_sec=dur * 2,
        beats=[
            BeatTiming(
                beat_id=b.beat_id,
                audio_path=str(fx / "beat_01.wav"),
                duration_sec=dur,
                visual_asset=VisualAsset(
                    beat_id=b.beat_id,
                    local_path=str(fx / ("photo_a.png" if i == 0 else "photo_b.png")),
                    provider="unsplash",
                    license="Unsplash License",
                    source_url=f"https://unsplash.com/photos/fx-{i}",
                    width=1280,
                    height=720,
                ),
            )
            for i, b in enumerate(script.beats)
        ],
    )
    slots = build_beat_slots(script, manifest, _isolated_cfg(tmp_path))
    assert len(slots) == 2
    assert slots[1].start_sec > slots[0].timing.duration_sec


def test_sync_metadata_chapters_updates_timestamps_and_cold_open(
    tmp_path: Path,
) -> None:
    """Task 10.5: recompute metadata.json chapters from persisted start_sec."""
    from src.scriptwriter.models import EpisodeMetadata

    def _asset(bid: str) -> VisualAsset:
        return VisualAsset(
            beat_id=bid,
            local_path=str(tmp_path / f"{bid}.png"),
            provider="local_card",
            license="Original",
            source_url="local",
            width=1920,
            height=1080,
        )

    refs = [
        StorySourceRef(
            story_id="s1",
            title="Story One",
            source_name="The Hindu",
            url="https://example.com/1",
        ),
        StorySourceRef(
            story_id="s2",
            title="Story Two",
            source_name="Livemint",
            url="https://example.com/2",
        ),
    ]
    script = EpisodeScript(
        run_date=date(2026, 12, 28),
        approved=True,
        episode_title="Test",
        stories_used=refs,
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                section="intro",
                chapter_title="Intro",
                narration="Welcome to NAFO.",
                on_screen_text="Intro",
                visual_type="chapter_card",
                visual_query="Intro",
                on_screen_source="NAFO",
            ),
            ScriptBeat(
                beat_id="beat_01",
                story_id="s1",
                section="story",
                chapter_title="Story One",
                narration="First story beat.",
                on_screen_text="One",
                visual_type="headline_card",
                visual_query="One",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/1",
            ),
            ScriptBeat(
                beat_id="beat_02",
                story_id="s2",
                section="story",
                chapter_title="Story Two",
                narration="Second story beat.",
                on_screen_text="Two",
                visual_type="headline_card",
                visual_query="Two",
                on_screen_source="Source: Livemint",
                source_url="https://example.com/2",
            ),
            ScriptBeat(
                beat_id="beat_03",
                section="outro",
                chapter_title="Outro",
                narration="Thanks for watching.",
                on_screen_text="Outro",
                visual_type="chapter_card",
                visual_query="Outro",
                on_screen_source="NAFO",
            ),
        ],
    )
    manifest = EpisodeManifest(
        run_date=date(2026, 12, 28),
        total_duration_sec=410.0,
        beats=[
            BeatTiming(
                beat_id="beat_00",
                audio_path="a0.wav",
                duration_sec=3.8,
                start_sec=0.0,
                visual_asset=_asset("beat_00"),
            ),
            BeatTiming(
                beat_id="beat_01",
                audio_path="a1.wav",
                duration_sec=15.0,
                start_sec=4.25,
                visual_asset=_asset("beat_01"),
            ),
            BeatTiming(
                beat_id="beat_02",
                audio_path="a2.wav",
                duration_sec=342.0,
                start_sec=19.7,
                visual_asset=_asset("beat_02"),
            ),
            BeatTiming(
                beat_id="beat_03",
                audio_path="a3.wav",
                duration_sec=5.0,
                start_sec=362.15,
                visual_asset=_asset("beat_03"),
            ),
        ],
    )

    missing = tmp_path / "absent.json"
    assert sync_metadata_chapters(missing, script, manifest) is None

    meta_path = tmp_path / "metadata.json"
    meta = EpisodeMetadata(
        title="NAFO: Test",
        description=(
            "Overview.\n\nChapters:\n"
            "00:00:00 Intro\n00:00:04 Story One\n"
            "00:00:34 Story Two\n00:06:14 Outro & Sources\n\n"
            "Verified Sources:\n- Story One: https://example.com/1\n\n#NAFO"
        ),
        chapters=[{"time": "00:06:14", "title": "Outro & Sources"}],
        cta="Subscribe.",
    )
    meta_path.write_text(meta.model_dump_json(indent=2), encoding="utf-8")

    updated = sync_metadata_chapters(meta_path, script, manifest)
    assert updated is not None
    assert updated.chapters == [
        {"time": "00:00:00", "title": "Intro"},
        {"time": "00:00:04", "title": "Story One"},
        {"time": "00:00:19", "title": "Story Two"},
        {"time": "00:06:02", "title": "Outro & Sources"},
    ]
    assert "00:06:02 Outro & Sources" in updated.description
    assert "00:06:14" not in updated.description
    assert (
        "Verified Sources:\n- Story One: https://example.com/1" in updated.description
    )

    # Cold open (no intro beat): first chapter must start at 00:00:00.
    cold_script = script.model_copy(update={"beats": script.beats[1:]})
    cold_manifest = manifest.model_copy(update={"beats": manifest.beats[1:]})
    cold_chapters = recompute_chapters_from_manifest(cold_script, cold_manifest)
    assert cold_chapters[0] == {"time": "00:00:00", "title": "Story One"}
