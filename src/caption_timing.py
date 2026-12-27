"""Hinglish karaoke word-timestamp alignment (Task T-D1).

Primary method: optional ``faster-whisper`` word timestamps (language ``hi``)
fuzzy-aligned to each beat's Roman-script ``caption_text`` words.
Fallback method: deterministic proportional word timing distributed across the
beat's measured RMS speech windows (or full beat duration when no windows exist).
"""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from src.tts.models import SpeechWindow
from src.tts.splitting import detect_speech_windows

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")
_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CLAUSE_PUNCT = (".", ",", ";", ":", "?", "!", "—", "–")

TimingSource = Literal["whisper", "proportional"]


class WhisperWord(BaseModel):
    """Raw word timestamp emitted by ``faster-whisper`` (or a test double)."""

    model_config = ConfigDict(extra="forbid")

    word: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)


class WordTiming(BaseModel):
    """Aligned timing for a single display word in ``caption_text``."""

    model_config = ConfigDict(extra="forbid")

    word: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    source: TimingSource = "proportional"


class KaraokeChunk(BaseModel):
    """2–4 word caption highlight chunk backed by per-word timings."""

    model_config = ConfigDict(extra="forbid")

    words: list[str]
    text: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    word_timings: list[WordTiming]


WhisperTranscriber = Callable[[Path], Optional[Sequence[WhisperWord]]]


def normalize_caption_token(token: str) -> str:
    """Lowercase and strip punctuation for fuzzy Roman-Hinglish matching."""
    return _ALNUM_RE.sub("", (token or "").lower())


def _tokenize(text: str) -> list[str]:
    cleaned = _WHITESPACE_RE.sub(" ", (text or "").strip())
    return cleaned.split(" ") if cleaned else []


def _normalize_windows(
    speech_windows: Optional[Sequence[SpeechWindow]],
    duration_sec: float,
) -> list[tuple[float, float]]:
    """Clamp, sort, and merge overlapping speech windows into ``[0, duration_sec]``."""
    if not speech_windows:
        return [(0.0, duration_sec)]

    clamped: list[tuple[float, float]] = []
    for win in speech_windows:
        start = max(0.0, min(duration_sec, float(win.start_sec)))
        end = max(0.0, min(duration_sec, float(win.end_sec)))
        if end > start + 1e-3:
            clamped.append((start, end))

    if not clamped:
        return [(0.0, duration_sec)]

    clamped.sort(key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[float, float]] = [clamped[0]]
    for start, end in clamped[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1e-3:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _speech_offset_to_time(
    offset: float,
    windows: Sequence[tuple[float, float]],
) -> float:
    """Map a cumulative speech-time offset onto real clock time across windows."""
    remaining = max(0.0, offset)
    for start, end in windows:
        span = end - start
        if remaining <= span:
            return start + remaining
        remaining -= span
    return windows[-1][1]


def _word_weights(words: Sequence[str]) -> list[int]:
    return [max(1, len(normalize_caption_token(w)) or len(w)) for w in words]


def _interpolate_span(
    words: Sequence[str],
    start_sec: float,
    end_sec: float,
) -> list[WordTiming]:
    """Distribute ``words`` proportionally by length inside ``[start_sec, end_sec]``."""
    if not words:
        return []
    lo = max(0.0, start_sec)
    hi = max(lo, end_sec)
    weights = _word_weights(words)
    total_w = sum(weights)
    span = hi - lo
    cursor = lo
    out: list[WordTiming] = []
    for idx, (word, weight) in enumerate(zip(words, weights)):
        t_end = hi if idx == len(words) - 1 else cursor + span * (weight / total_w)
        out.append(
            WordTiming(
                word=word,
                start_sec=round(cursor, 4),
                end_sec=round(max(cursor, t_end), 4),
                source="proportional",
            )
        )
        cursor = max(cursor, t_end)
    return out


def proportional_word_timings(
    caption_text: str,
    duration_sec: float,
    *,
    speech_windows: Optional[Sequence[SpeechWindow]] = None,
) -> list[WordTiming]:
    """Compute deterministic word timings across measured speech windows."""
    if duration_sec <= 0.0:
        raise ValueError(f"duration_sec must be > 0, got {duration_sec}")
    words = _tokenize(caption_text)
    if not words:
        return []

    windows = _normalize_windows(speech_windows, float(duration_sec))
    total_speech = sum(end - start for start, end in windows)
    weights = _word_weights(words)
    total_w = sum(weights)

    cursor = 0.0
    timings: list[WordTiming] = []
    for idx, (word, weight) in enumerate(zip(words, weights)):
        next_cursor = (
            total_speech
            if idx == len(words) - 1
            else cursor + total_speech * (weight / total_w)
        )
        t_start = _speech_offset_to_time(cursor, windows)
        t_end = _speech_offset_to_time(next_cursor, windows)
        timings.append(
            WordTiming(
                word=word,
                start_sec=round(t_start, 4),
                end_sec=round(max(t_start, t_end), 4),
                source="proportional",
            )
        )
        cursor = next_cursor
    return timings


def _match_fuzzy_block(
    cap_norms: Sequence[str],
    wh_norms: Sequence[str],
    i1: int,
    i2: int,
    j1: int,
    j2: int,
    threshold: float,
) -> list[tuple[int, int]]:
    """Monotonically match similar tokens inside a ``replace`` opcode span."""
    matches: list[tuple[int, int]] = []
    j_cursor = j1
    for i in range(i1, i2):
        c_tok = cap_norms[i]
        if not c_tok:
            continue
        best_j: Optional[int] = None
        best_ratio = 0.0
        for j in range(j_cursor, j2):
            w_tok = wh_norms[j]
            if not w_tok:
                continue
            ratio = SequenceMatcher(None, c_tok, w_tok).ratio()
            if ratio >= threshold and ratio > best_ratio:
                best_ratio = ratio
                best_j = j
        if best_j is not None:
            matches.append((i, best_j))
            j_cursor = best_j + 1
    return matches


def align_whisper_words(
    caption_text: str,
    whisper_words: Sequence[WhisperWord],
    duration_sec: float,
    *,
    speech_windows: Optional[Sequence[SpeechWindow]] = None,
    fuzzy_threshold: float = 0.65,
) -> list[WordTiming]:
    """Align Whisper word timestamps monotonically to exact ``caption_text`` words.

    Exact matches are anchored first via ``SequenceMatcher``; remaining words
    within ``replace`` spans are fuzzy-matched above ``fuzzy_threshold``. Any
    unmatched words are proportionally interpolated between neighboring anchors
    (bounded by measured speech windows when available) so timestamps remain
    monotonic and no word is ever dropped.
    """
    if duration_sec <= 0.0:
        raise ValueError(f"duration_sec must be > 0, got {duration_sec}")
    words = _tokenize(caption_text)
    if not words:
        return []
    if not whisper_words:
        return proportional_word_timings(
            caption_text, duration_sec, speech_windows=speech_windows
        )

    cap_norms = [normalize_caption_token(w) for w in words]
    wh_norms = [normalize_caption_token(w.word) for w in whisper_words]
    matcher = SequenceMatcher(None, cap_norms, wh_norms, autojunk=False)

    anchors: dict[int, tuple[float, float]] = {}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                ww = whisper_words[j1 + offset]
                t0 = max(0.0, min(duration_sec, float(ww.start_sec)))
                t1 = max(t0, min(duration_sec, float(ww.end_sec)))
                anchors[i1 + offset] = (t0, t1)
        elif tag == "replace":
            for ci, wj in _match_fuzzy_block(
                cap_norms, wh_norms, i1, i2, j1, j2, fuzzy_threshold
            ):
                ww = whisper_words[wj]
                t0 = max(0.0, min(duration_sec, float(ww.start_sec)))
                t1 = max(t0, min(duration_sec, float(ww.end_sec)))
                anchors[ci] = (t0, t1)

    if not anchors:
        return proportional_word_timings(
            caption_text, duration_sec, speech_windows=speech_windows
        )

    windows = _normalize_windows(speech_windows, float(duration_sec))
    bounds_start, bounds_end = windows[0][0], windows[-1][1]

    # Enforce monotonic anchor timings before interpolating gaps.
    ordered_idx = sorted(anchors)
    mono_anchors: dict[int, tuple[float, float]] = {}
    prev_end = 0.0
    for idx in ordered_idx:
        raw_s, raw_e = anchors[idx]
        s = max(prev_end, raw_s)
        e = max(s, raw_e)
        mono_anchors[idx] = (s, e)
        prev_end = e

    timings: list[WordTiming] = []
    pos = 0
    for anchor_idx in ordered_idx:
        a_start, a_end = mono_anchors[anchor_idx]
        if pos < anchor_idx:
            gap_start = timings[-1].end_sec if timings else min(bounds_start, a_start)
            gap_end = max(gap_start, a_start)
            timings.extend(_interpolate_span(words[pos:anchor_idx], gap_start, gap_end))
        timings.append(
            WordTiming(
                word=words[anchor_idx],
                start_sec=round(a_start, 4),
                end_sec=round(a_end, 4),
                source="whisper",
            )
        )
        pos = anchor_idx + 1

    if pos < len(words):
        tail_start = timings[-1].end_sec
        tail_end = max(tail_start, bounds_end)
        timings.extend(_interpolate_span(words[pos:], tail_start, tail_end))

    return timings


def chunk_karaoke_words(
    word_timings: Sequence[WordTiming],
    *,
    min_words: int = 2,
    max_words: int = 4,
) -> list[KaraokeChunk]:
    """Group aligned words into balanced 2–4 word karaoke highlight chunks."""
    if min_words < 1 or max_words < min_words:
        raise ValueError(
            f"Invalid chunk word bounds: min_words={min_words}, max_words={max_words}"
        )
    if not word_timings:
        return []

    groups: list[list[WordTiming]] = []
    buf: list[WordTiming] = []
    for wt in word_timings:
        buf.append(wt)
        ends_clause = wt.word.endswith(_CLAUSE_PUNCT)
        if len(buf) >= max_words or (ends_clause and len(buf) >= min_words):
            groups.append(buf)
            buf = []
    if buf:
        groups.append(buf)

    # Avoid an orphaned 1-word tail chunk whenever we have >= 2 chunks.
    if len(groups) >= 2 and len(groups[-1]) == 1 and min_words >= 2:
        prev = groups[-2]
        if len(prev) < max_words:
            prev.append(groups.pop()[0])
        elif len(prev) > min_words:
            groups[-1].insert(0, prev.pop())

    chunks: list[KaraokeChunk] = []
    for grp in groups:
        words = [wt.word for wt in grp]
        chunks.append(
            KaraokeChunk(
                words=words,
                text=" ".join(words),
                start_sec=grp[0].start_sec,
                end_sec=max(grp[0].start_sec, grp[-1].end_sec),
                word_timings=list(grp),
            )
        )
    return chunks


def transcribe_words_faster_whisper(
    wav_path: Path,
    *,
    language: str = "hi",
    model_size: str = "small",
    device: str = "cpu",
    compute_type: str = "int8",
) -> Optional[list[WhisperWord]]:
    """Run optional ``faster-whisper`` word-timestamp transcription on a beat WAV.

    Returns ``None`` cleanly when ``faster-whisper`` is not installed or fails,
    so callers always fall back to proportional speech-window timing.
    """
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError:
        logger.debug("faster-whisper not installed; using proportional caption timing")
        return None

    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        segments, _info = model.transcribe(
            str(wav_path),
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )
        words: list[WhisperWord] = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                token = str(getattr(w, "word", "")).strip()
                if not token:
                    continue
                start = max(0.0, float(getattr(w, "start", 0.0)))
                end = max(start, float(getattr(w, "end", start)))
                words.append(WhisperWord(word=token, start_sec=start, end_sec=end))
        return words or None
    except Exception as exc:  # pragma: no cover - runtime guard for optional dep
        logger.warning("faster-whisper failed on %s: %s", wav_path, exc)
        return None


def compute_beat_karaoke_timings(
    caption_text: str,
    wav_path: Optional[Path],
    duration_sec: float,
    *,
    speech_windows: Optional[Sequence[SpeechWindow]] = None,
    use_whisper: bool = True,
    language: str = "hi",
    model_size: str = "small",
    min_chunk_words: int = 2,
    max_chunk_words: int = 4,
    whisper_transcriber: Optional[WhisperTranscriber] = None,
) -> tuple[list[KaraokeChunk], TimingSource]:
    """Derive 2–4 word karaoke chunks for one beat (Whisper or fallback)."""
    windows = speech_windows
    if windows is None and wav_path is not None and wav_path.is_file():
        try:
            windows = detect_speech_windows(wav_path)
        except Exception as exc:
            logger.debug("Speech window detection failed on %s: %s", wav_path, exc)
            windows = None

    whisper_words: Optional[Sequence[WhisperWord]] = None
    if use_whisper and wav_path is not None and wav_path.is_file():
        if whisper_transcriber is not None:
            whisper_words = whisper_transcriber(wav_path)
        else:
            whisper_words = transcribe_words_faster_whisper(
                wav_path, language=language, model_size=model_size
            )

    if whisper_words:
        word_timings = align_whisper_words(
            caption_text,
            whisper_words,
            duration_sec,
            speech_windows=windows,
        )
        method: TimingSource = (
            "whisper"
            if any(wt.source == "whisper" for wt in word_timings)
            else "proportional"
        )
    else:
        word_timings = proportional_word_timings(
            caption_text, duration_sec, speech_windows=windows
        )
        method = "proportional"

    chunks = chunk_karaoke_words(
        word_timings, min_words=min_chunk_words, max_words=max_chunk_words
    )
    return chunks, method
