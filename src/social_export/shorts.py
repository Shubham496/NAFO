"""Per-story 9:16 Instagram Reels / YouTube Shorts exporter."""

from __future__ import annotations

from array import array
from pathlib import Path
from typing import Callable, Optional

from src.assembler import assemble_episode
from src.cards import render_beat_card
from src.config_loader import AppConfig
from src.schemas import (
    BeatTiming,
    CardSpec,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VideoEncoder,
    VisualAsset,
    VisualsManifest,
)
from src.tts import (
    BeatAudioTiming,
    SpeechWindow,
    TtsTimingsReport,
    concat_beat_wavs,
    measure_wav_duration,
    read_wav_pcm,
    write_wav_pcm,
)

from .models import (
    _SHORTS_LEAD_DELAY_SEC,
    _SHORTS_MAX_SEC,
    _SHORTS_OUTRO_SEC,
    StoryShortExport,
    _write_story_caption,
)


def _select_beats_for_shorts_cap(
    beats: list[ScriptBeat],
    timing_by_id: dict[str, BeatTiming],
    gap_between_beats: float,
    *,
    reserve_sec: float = 0.0,
) -> list[ScriptBeat]:
    """Keep story beats within the 60-second YouTube Shorts cap."""
    budget = max(5.0, _SHORTS_MAX_SEC - max(0.0, reserve_sec))
    selected: list[ScriptBeat] = []
    total = 0.0
    for idx, beat in enumerate(beats):
        bt = timing_by_id.get(beat.beat_id)
        if bt is None:
            continue
        extra = bt.duration_sec + (gap_between_beats if idx > 0 else 0.0)
        # Always keep at least the first beat even if a single clip exceeds budget.
        if selected and total + extra > budget:
            break
        selected.append(beat)
        total += extra
    return selected


def _prepend_silence_to_wav(src_wav: Path, dst_wav: Path, delay_sec: float) -> float:
    """Copy ``src_wav`` to ``dst_wav`` with ``delay_sec`` of leading silence."""
    samples, sample_rate, _ = read_wav_pcm(src_wav)
    pad_count = max(0, int(round(delay_sec * sample_rate)))
    padded = array("h", [0] * pad_count)
    padded.extend(samples)
    write_wav_pcm(dst_wav, padded, sample_rate)
    return measure_wav_duration(dst_wav)


def _write_silence_wav(
    dst_wav: Path, duration_sec: float, sample_rate: int = 24000
) -> float:
    """Write a silent mono 16-bit PCM WAV of ``duration_sec`` seconds."""
    count = max(1, int(round(duration_sec * sample_rate)))
    write_wav_pcm(dst_wav, array("h", [0] * count), sample_rate)
    return measure_wav_duration(dst_wav)


def _build_shorts_outro_beat(cfg: AppConfig) -> ScriptBeat:
    """Create the channel-branded outro end-card beat for a Short."""
    channel = cfg.channel.channel
    sub = "Subscribe for Daily Verified Briefings"
    source_lbl = f"{channel.brand_badge} | {channel.name}"
    narration = (
        f"Verified news ke liye {channel.brand_badge} ko subscribe karein."
        if cfg.channel.audio.language_mode == "hinglish_audio_en_text"
        else f"Subscribe to {channel.name} for daily verified briefings."
    )
    return ScriptBeat(
        beat_id="beat_outro",
        section="outro",
        chapter_title=channel.name,
        category=channel.brand_badge,
        narration=narration,
        tts_text=narration,
        caption_text=narration,
        on_screen_headline=sub,
        visual_type="chapter_card",
        card=CardSpec(headline=sub, source_label=source_lbl),
        on_screen_source=source_lbl,
        motion="static",
    )


def export_story_short(
    story_idx: int,
    ref: StorySourceRef,
    story_beats: list[ScriptBeat],
    parent_script: EpisodeScript,
    parent_manifest: EpisodeManifest,
    parent_timings: Optional[TtsTimingsReport],
    cfg: AppConfig,
    social_dir: Path,
    *,
    cover_visual_override: Optional[VisualAsset] = None,
    music_path: Optional[Path] = None,
    preferred_encoder: VideoEncoder = "h264_amf",
    assemble_fn: Callable[..., tuple[EpisodeManifest, Path, Path]] = assemble_episode,
) -> StoryShortExport:
    """Export one ``1080x1920`` ``mews_9x16`` MP4 clip for a single story."""
    timing_by_id = {b.beat_id: b for b in parent_manifest.beats}
    reserve_sec = (
        _SHORTS_LEAD_DELAY_SEC
        + _SHORTS_OUTRO_SEC
        + cfg.channel.audio.gap_between_stories_sec
    )
    capped_beats = _select_beats_for_shorts_cap(
        story_beats,
        timing_by_id,
        cfg.channel.audio.gap_between_beats_sec,
        reserve_sec=reserve_sec,
    )
    if not capped_beats:
        raise ValueError(f"No timed beats available for story {ref.story_id!r}")

    story_dir = social_dir / "shorts" / f"{story_idx:02d}_{ref.story_id}"
    audio_dir = story_dir / "audio"
    visuals_dir = story_dir / "visuals"
    audio_dir.mkdir(parents=True, exist_ok=True)
    visuals_dir.mkdir(parents=True, exist_ok=True)

    outro_beat = _build_shorts_outro_beat(cfg)
    if cover_visual_override is not None and capped_beats:
        # Promote a unique verified story photo onto the Reel opener without
        # mutating the parent episode script or manifest.
        src_beat = next(
            (b for b in capped_beats if b.beat_id == cover_visual_override.beat_id),
            capped_beats[0],
        )
        promo_query = (
            capped_beats[0].stock_query
            or src_beat.stock_query
            or capped_beats[0].visual_query
            or capped_beats[0].on_screen_text
            or "news briefing"
        )
        promoted_first = capped_beats[0].model_copy(
            update={
                "visual_type": "stock_photo",
                "card": None,
                "stock_query": promo_query,
            }
        )
        capped_beats = [promoted_first, *capped_beats[1:]]
    short_beats = [*capped_beats, outro_beat]

    story_script = EpisodeScript(
        run_date=parent_script.run_date,
        # Caller already enforced parent script approval (or allow_unapproved).
        approved=True,
        style_preset="mews_9x16",
        language_mode=parent_script.language_mode,
        voice=parent_script.voice,
        episode_title=ref.title,
        stories_used=[ref],
        beats=short_beats,
    )
    story_script_path = story_dir / "script.json"
    story_script_path.write_text(
        story_script.model_dump_json(indent=2), encoding="utf-8"
    )

    story_manifest_beats: list[BeatTiming] = []
    beat_wav_pairs: list[tuple[ScriptBeat, Path]] = []
    shifted_first_dur: Optional[float] = None
    sample_rate = 24000

    for idx, beat in enumerate(capped_beats):
        parent_bt = timing_by_id[beat.beat_id]
        src_wav = Path(parent_bt.audio_path)
        if idx == 0:
            # Prepend brief lead-in silence so frame 1 renders before narration starts.
            wav_path = audio_dir / f"{beat.beat_id}.wav"
            beat_dur = _prepend_silence_to_wav(
                src_wav, wav_path, _SHORTS_LEAD_DELAY_SEC
            )
            _, sample_rate, _ = read_wav_pcm(wav_path)
            shifted_first_dur = beat_dur
        else:
            wav_path = src_wav
            beat_dur = parent_bt.duration_sec
        beat_wav_pairs.append((beat, wav_path))

        if idx == 0 and cover_visual_override is not None:
            visual = cover_visual_override.model_copy(
                deep=True, update={"beat_id": beat.beat_id}
            )
        else:
            visual = parent_bt.visual_asset.model_copy(deep=True)
        if visual.provider == "local_card" or beat.visual_type != "stock_photo":
            # Re-render cards natively at 9:16 instead of cropping 16:9 episode cards.
            card_path = visuals_dir / f"{beat.beat_id}.png"
            w, h = render_beat_card(beat, "mews_9x16", card_path, cfg)
            visual.local_path = str(card_path)
            visual.provider = "local_card"
            visual.license = "Original Branded Card"
            visual.source_url = "local"
            visual.width = w
            visual.height = h
        story_manifest_beats.append(
            BeatTiming(
                beat_id=beat.beat_id,
                audio_path=str(wav_path),
                duration_sec=beat_dur,
                tts_model=parent_bt.tts_model,
                visual_asset=visual,
            )
        )

    outro_wav = audio_dir / f"{outro_beat.beat_id}.wav"
    outro_dur = _write_silence_wav(outro_wav, _SHORTS_OUTRO_SEC, sample_rate)
    outro_card = visuals_dir / f"{outro_beat.beat_id}.png"
    outro_w, outro_h = render_beat_card(outro_beat, "mews_9x16", outro_card, cfg)
    outro_visual = VisualAsset(
        beat_id=outro_beat.beat_id,
        local_path=str(outro_card),
        provider="local_card",
        license="Original Branded Card",
        source_url="local",
        width=outro_w,
        height=outro_h,
    )
    beat_wav_pairs.append((outro_beat, outro_wav))
    story_manifest_beats.append(
        BeatTiming(
            beat_id=outro_beat.beat_id,
            audio_path=str(outro_wav),
            duration_sec=outro_dur,
            tts_model=None,
            visual_asset=outro_visual,
        )
    )

    narration_wav = audio_dir / "narration_full.wav"
    total_dur = concat_beat_wavs(
        beat_wav_pairs,
        narration_wav,
        gap_between_beats_sec=cfg.channel.audio.gap_between_beats_sec,
        gap_between_stories_sec=cfg.channel.audio.gap_between_stories_sec,
    )

    if parent_timings is not None:
        pt_by_id = {b.beat_id: b for b in parent_timings.beats}
        sub_timings: list[BeatAudioTiming] = []
        for idx, beat in enumerate(capped_beats):
            pt = pt_by_id.get(beat.beat_id)
            if pt is None:
                break
            if idx == 0 and shifted_first_dur is not None:
                # Offset speech windows by lead silence so karaoke/caption sync matches.
                shifted_windows = [
                    SpeechWindow(
                        start_sec=round(w.start_sec + _SHORTS_LEAD_DELAY_SEC, 4),
                        end_sec=round(w.end_sec + _SHORTS_LEAD_DELAY_SEC, 4),
                        rms=w.rms,
                    )
                    for w in pt.speech_windows
                ]
                sub_timings.append(
                    pt.model_copy(
                        update={
                            "audio_path": str(audio_dir / f"{beat.beat_id}.wav"),
                            "duration_sec": shifted_first_dur,
                            "speech_windows": shifted_windows,
                        }
                    )
                )
            else:
                sub_timings.append(pt)
        if len(sub_timings) == len(capped_beats):
            sub_timings.append(
                BeatAudioTiming(
                    beat_id=outro_beat.beat_id,
                    story_id=None,
                    audio_path=str(outro_wav),
                    duration_sec=outro_dur,
                    sample_rate=sample_rate,
                    channels=1,
                    tts_model="silence",
                    speech_windows=[],
                )
            )
            report = TtsTimingsReport(
                run_date=parent_script.run_date,
                voice_id=parent_timings.voice_id,
                language_mode=parent_script.language_mode,
                tts_strategy=parent_timings.tts_strategy,
                total_duration_sec=total_dur,
                full_audio_path=str(narration_wav),
                beats=sub_timings,
            )
            (audio_dir / "timings.json").write_text(
                report.model_dump_json(indent=2), encoding="utf-8"
            )

    visuals_manifest = VisualsManifest(
        run_date=parent_script.run_date,
        style_preset="mews_9x16",
        assets=[b.visual_asset for b in story_manifest_beats],
    )
    (visuals_dir / "visuals.json").write_text(
        visuals_manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    story_manifest = EpisodeManifest(
        run_date=parent_script.run_date,
        style_preset="mews_9x16",
        language_mode=parent_script.language_mode,
        voice_id=parent_manifest.voice_id,
        tts_strategy=parent_manifest.tts_strategy,
        encoder=preferred_encoder,
        total_duration_sec=total_dur,
        beats=story_manifest_beats,
    )
    (story_dir / "manifest.json").write_text(
        story_manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    final_manifest, final_mp4, srt_path = assemble_fn(
        story_script_path,
        cfg,
        output_dir=story_dir,
        music_path=music_path,
        preferred_encoder=preferred_encoder,
        allow_unapproved=True,
    )
    cap_txt = _write_story_caption(
        story_dir / "caption.txt",
        ref,
        capped_beats,
        format_label="reels",
    )
    return StoryShortExport(
        story_id=ref.story_id,
        title=ref.title,
        output_dir=str(story_dir),
        video_path=str(final_mp4),
        captions_path=str(srt_path),
        caption_text_path=str(cap_txt),
        duration_sec=final_manifest.total_duration_sec,
    )
