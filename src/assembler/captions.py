"""Timeline slots, chapter grouping, SRT export, and English caption chunking."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from src.caption_timing import (
    KaraokeChunk,
    WhisperTranscriber,
    compute_beat_karaoke_timings,
)
from src.config_loader import AppConfig
from src.schemas import BeatTiming, EpisodeManifest, EpisodeScript, ScriptBeat
from src.scriptwriter.models import EpisodeMetadata
from src.tts import TtsTimingsReport

_WHITESPACE_RE = re.compile(r"\s+")
_CHAPTERS_BLOCK_RE = re.compile(
    r"(Chapters:\n)(.*?)(\n\nVerified Sources:|\n\n#|\Z)",
    re.DOTALL,
)


class BeatSlot(BaseModel):
    """Exact timeline window for a beat in the assembled episode."""

    model_config = ConfigDict(extra="forbid")

    beat_index: int = Field(ge=0)
    beat: ScriptBeat
    timing: BeatTiming
    start_sec: float = Field(ge=0.0)
    speech_end_sec: float = Field(gt=0.0)
    slot_duration_sec: float = Field(gt=0.0)


def _format_chapter_timestamp(seconds: float) -> str:
    """Format seconds into ``HH:MM:SS`` floored for YouTube chapter markers."""
    whole = max(0, int(seconds))
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def recompute_chapters_from_manifest(
    script: EpisodeScript,
    manifest: EpisodeManifest,
) -> list[dict[str, str]]:
    """Compute exact ``HH:MM:SS`` YouTube chapters from persisted ``start_sec``."""
    start_by_id = {
        b.beat_id: b.start_sec for b in manifest.beats if b.start_sec is not None
    }
    if not start_by_id:
        return []

    chapters: list[dict[str, str]] = []
    seen_chapters: set[str] = set()
    has_outro = False
    for beat in script.beats:
        if beat.beat_id not in start_by_id:
            continue
        t_sec = start_by_id[beat.beat_id]
        if beat.section == "intro" and not chapters:
            chapters.append({"time": "00:00:00", "title": "Intro"})
        elif beat.section in {"story", "context"} and beat.chapter_title:
            if beat.chapter_title not in seen_chapters:
                seen_chapters.add(beat.chapter_title)
                # YouTube requires the first chapter to start at 00:00:00.
                time_str = (
                    "00:00:00" if not chapters else _format_chapter_timestamp(t_sec)
                )
                chapters.append({"time": time_str, "title": beat.chapter_title})
        elif beat.section == "outro" and not has_outro:
            has_outro = True
            chapters.append(
                {
                    "time": _format_chapter_timestamp(t_sec),
                    "title": "Outro & Sources",
                }
            )
    return chapters


def sync_metadata_chapters(
    metadata_path: Path,
    script: EpisodeScript,
    manifest: EpisodeManifest,
) -> Optional[EpisodeMetadata]:
    """Rewrite ``metadata.json`` chapters & description block from ``start_sec``."""
    if not metadata_path.is_file():
        return None
    chapters = recompute_chapters_from_manifest(script, manifest)
    if not chapters:
        return None
    meta = EpisodeMetadata.model_validate_json(
        metadata_path.read_text(encoding="utf-8")
    )
    chapters_block = "\n".join(f"{c['time']} {c['title']}" for c in chapters)
    new_desc = _CHAPTERS_BLOCK_RE.sub(
        lambda m: f"{m.group(1)}{chapters_block}{m.group(3)}",
        meta.description,
        count=1,
    )
    updated = meta.model_copy(update={"chapters": chapters, "description": new_desc})
    metadata_path.write_text(updated.model_dump_json(indent=2), encoding="utf-8")
    return updated


def _format_srt_timestamp(seconds: float) -> str:
    """Format seconds into ``HH:MM:SS,mmm`` SRT timestamp."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_beat_slots(
    script: EpisodeScript,
    manifest: EpisodeManifest,
    cfg: AppConfig,
) -> list[BeatSlot]:
    """Compute exact start/end timeline slots matching ``concat_beat_wavs`` gaps."""
    beat_by_id = {b.beat_id: b for b in script.beats}
    timing_by_id = {t.beat_id: t for t in manifest.beats}
    gap_beat = cfg.channel.audio.gap_between_beats_sec
    gap_story = cfg.channel.audio.gap_between_stories_sec

    slots: list[BeatSlot] = []
    cursor = 0.0
    ordered_beats = [b for b in script.beats if b.beat_id in timing_by_id]
    for idx, beat in enumerate(ordered_beats):
        timing = timing_by_id[beat.beat_id]
        trailing_gap = 0.0
        if idx < len(ordered_beats) - 1:
            next_beat = ordered_beats[idx + 1]
            is_new_story = next_beat.story_id != beat.story_id
            trailing_gap = gap_story if is_new_story else gap_beat
        speech_end = cursor + timing.duration_sec
        slot_dur = timing.duration_sec + trailing_gap
        slots.append(
            BeatSlot(
                beat_index=idx,
                beat=beat_by_id[beat.beat_id],
                timing=timing,
                start_sec=round(cursor, 4),
                speech_end_sec=round(speech_end, 4),
                slot_duration_sec=round(slot_dur, 4),
            )
        )
        cursor += slot_dur
    return slots


def group_slots_into_chapters(slots: list[BeatSlot]) -> list[list[BeatSlot]]:
    """Group ordered beat slots into chapter chunks for per-chapter rendering."""
    if not slots:
        return []
    chapters: list[list[BeatSlot]] = []
    current: list[BeatSlot] = [slots[0]]
    for slot in slots[1:]:
        prev = current[-1]
        same_story = (
            slot.beat.story_id is not None
            and slot.beat.story_id == prev.beat.story_id
            and prev.beat.section not in {"intro", "outro"}
            and slot.beat.section not in {"intro", "outro"}
        )
        if same_story:
            current.append(slot)
        else:
            chapters.append(current)
            current = [slot]
    chapters.append(current)
    return chapters


def _split_caption_cues(
    text: str, start_sec: float, end_sec: float, max_chars: int = 58
) -> list[tuple[float, float, str]]:
    """Split a beat caption into 1-2 balanced SRT cues proportionally by words."""
    cleaned = _WHITESPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return []
    words = cleaned.split(" ")
    if len(cleaned) <= max_chars or len(words) <= 4:
        return [(start_sec, end_sec, cleaned)]

    mid = len(words) // 2
    chunks = [" ".join(words[:mid]), " ".join(words[mid:])]
    total_chars = max(1, sum(len(c) for c in chunks))
    dur = max(0.2, end_sec - start_sec)
    t0 = start_sec
    cues: list[tuple[float, float, str]] = []
    for i, chunk in enumerate(chunks):
        frac = len(chunk) / total_chars
        t1 = end_sec if i == len(chunks) - 1 else round(t0 + dur * frac, 3)
        cues.append((t0, t1, chunk))
        t0 = t1
    return cues


def export_srt_captions(
    slots: list[BeatSlot],
    script: EpisodeScript,
    output_path: Path,
    *,
    timings_report: Optional[TtsTimingsReport] = None,
) -> Path:
    """Export synced ``captions.srt`` aligned to Stage 3 WAV durations."""
    windows_by_beat = (
        {b.beat_id: b.speech_windows for b in timings_report.beats}
        if timings_report is not None
        else {}
    )
    entries: list[str] = []
    cue_num = 1

    for slot in slots:
        beat = slot.beat
        if script.language_mode == "hinglish_audio_en_text":
            caption_text = (beat.on_screen_text or beat.narration).strip()
        else:
            caption_text = beat.narration.strip()

        win_list = windows_by_beat.get(beat.beat_id) or []
        if win_list:
            c_start = slot.start_sec + win_list[0].start_sec
            c_end = min(slot.speech_end_sec, slot.start_sec + win_list[-1].end_sec)
            if c_end <= c_start + 0.15:
                c_start, c_end = slot.start_sec, slot.speech_end_sec
        else:
            c_start, c_end = slot.start_sec, slot.speech_end_sec

        for t0, t1, text in _split_caption_cues(caption_text, c_start, c_end):
            entries.append(
                f"{cue_num}\n"
                f"{_format_srt_timestamp(t0)} --> {_format_srt_timestamp(t1)}\n"
                f"{text}\n"
            )
            cue_num += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(entries), encoding="utf-8")
    return output_path


def split_english_lines(text: str, *, max_words_per_chunk: int = 8) -> list[str]:
    """Split a beat's English translation into short one-line chunks."""
    cleaned = _WHITESPACE_RE.sub(" ", text or "").strip()
    if not cleaned:
        return []

    raw_clauses = [
        c.strip() for c in re.split(r"(?<=[.,;:?!—–])\s+", cleaned) if c.strip()
    ]
    merged: list[str] = []
    for clause in raw_clauses:
        words = clause.split(" ")
        if len(words) <= max_words_per_chunk:
            if (
                merged
                and len(merged[-1].split(" ")) + len(words) <= max_words_per_chunk
            ):
                merged[-1] = f"{merged[-1]} {clause}"
            elif merged and len(words) <= 2:
                merged[-1] = f"{merged[-1]} {clause}"
            else:
                merged.append(clause)
        else:
            # Split long clause evenly into chunks of <= max_words_per_chunk.
            n_parts = max(
                2, (len(words) + max_words_per_chunk - 1) // max_words_per_chunk
            )
            base_sz, rem = divmod(len(words), n_parts)
            pos = 0
            for part_i in range(n_parts):
                take = base_sz + (1 if part_i < rem else 0)
                merged.append(" ".join(words[pos : pos + take]))
                pos += take

    # Avoid splitting immediately between a number and its unit (e.g. "500 billion").
    _UNIT_WORDS = {
        "hundred",
        "thousand",
        "million",
        "billion",
        "trillion",
        "lakh",
        "lakhs",
        "crore",
        "crores",
        "percent",
        "dollar",
        "dollars",
        "rupee",
        "rupees",
        "gw",
        "mw",
        "km",
    }
    for i in range(len(merged) - 1):
        left_w = merged[i].split(" ")
        right_w = merged[i + 1].split(" ")
        if (
            left_w
            and right_w
            and (
                any(ch.isdigit() for ch in left_w[-1])
                or left_w[-1].lower().strip(",.;:") in _UNIT_WORDS
            )
            and right_w[0].lower().strip(",.;:") in _UNIT_WORDS
        ):
            left_w.append(right_w.pop(0))
            if right_w and right_w[0].lower().strip(",.;:") in _UNIT_WORDS:
                left_w.append(right_w.pop(0))
            merged[i] = " ".join(left_w)
            merged[i + 1] = " ".join(right_w)
    merged = [m for m in merged if m.strip()]

    # Avoid an orphaned 1-2 word tail chunk when it fits or can rebalance cleanly.
    if len(merged) >= 2 and len(merged[-1].split(" ")) <= 2:
        comb = f"{merged[-2]} {merged[-1]}".split(" ")
        if len(comb) <= max_words_per_chunk + 2:
            merged[-2:] = [" ".join(comb)]
        else:
            mid = len(comb) // 2
            merged[-2:] = [" ".join(comb[:mid]), " ".join(comb[mid:])]
    return merged


def split_english_timings(
    chunks: list[str], total_dur_sec: float
) -> list[tuple[str, float]]:
    """Allocate beat duration across chunks proportionally by word count."""
    if not chunks:
        return []
    if len(chunks) == 1:
        return [(chunks[0], round(max(0.05, total_dur_sec), 4))]

    weights = [max(1, len(c.split(" "))) for c in chunks]
    w_sum = sum(weights)
    timings: list[tuple[str, float]] = []
    used = 0.0
    for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
        if idx == len(chunks) - 1:
            dur = max(0.05, total_dur_sec - used)
        else:
            dur = max(0.25, round(total_dur_sec * (weight / w_sum), 4))
            used += dur
        timings.append((chunk, round(dur, 4)))
    return timings


def build_episode_karaoke_timings(
    slots: list[BeatSlot],
    *,
    timings_report: Optional[TtsTimingsReport] = None,
    use_whisper: bool = True,
    language: str = "hi",
    whisper_transcriber: Optional[WhisperTranscriber] = None,
) -> dict[str, list[KaraokeChunk]]:
    """Build episode-offset 2–4 word karaoke chunks for every beat slot."""
    windows_by_beat = (
        {b.beat_id: b.speech_windows for b in timings_report.beats}
        if timings_report is not None
        else {}
    )
    out: dict[str, list[KaraokeChunk]] = {}
    for slot in slots:
        beat = slot.beat
        caption_src = (beat.caption_text or beat.narration).strip()
        wav_path = Path(slot.timing.audio_path) if slot.timing.audio_path else None
        raw_chunks, _method = compute_beat_karaoke_timings(
            caption_src,
            wav_path,
            slot.timing.duration_sec,
            speech_windows=windows_by_beat.get(beat.beat_id),
            use_whisper=use_whisper,
            language=language,
            whisper_transcriber=whisper_transcriber,
        )
        shifted: list[KaraokeChunk] = []
        offset = slot.start_sec
        for chunk in raw_chunks:
            shifted_words = [
                wt.model_copy(
                    update={
                        "start_sec": round(offset + wt.start_sec, 4),
                        "end_sec": round(offset + wt.end_sec, 4),
                    }
                )
                for wt in chunk.word_timings
            ]
            shifted.append(
                chunk.model_copy(
                    update={
                        "start_sec": round(offset + chunk.start_sec, 4),
                        "end_sec": round(offset + chunk.end_sec, 4),
                        "word_timings": shifted_words,
                    }
                )
            )
        out[beat.beat_id] = shifted
    return out
