"""Duration parity, numeric stat consistency, and source-citation QA checks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from src.config_loader import AppConfig
from src.qa.models import QaCheckResult, StreamProbeInfo
from src.schemas import EpisodeManifest, EpisodeScript, VisualsManifest
from src.scriptwriter import (
    _META_EXCLUSION_RE,
    EpisodeMetadata,
    verify_script_grounding,
)

_PLACEHOLDER_SOURCES = {"unknown", "n/a", "na", "none", "todo", "tbd", "-"}
_NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_WORD_NUM_TOKEN_RE = re.compile(r"[a-z]+")
_WORD_UNITS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_WORD_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


def _extract_word_numbers(text: str) -> set[str]:
    """Parse spelled-out English numbers (incl. compounds and 'point' decimals)."""
    low = text.lower()
    found: set[str] = set()
    if "round-the-clock" in low or "round the clock" in low:
        found.add("24")
    tokens = _WORD_NUM_TOKEN_RE.findall(low)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok not in _WORD_UNITS and tok not in _WORD_TENS:
            i += 1
            continue
        val = _WORD_UNITS[tok] if tok in _WORD_UNITS else _WORD_TENS[tok]
        j = i + 1
        if tok in _WORD_TENS and j < len(tokens) and tokens[j] in _WORD_UNITS:
            if _WORD_UNITS[tokens[j]] < 10:
                val += _WORD_UNITS[tokens[j]]
                j += 1
        if j < len(tokens) and tokens[j] == "hundred" and 0 < val < 100:
            val *= 100
            j += 1
            if j < len(tokens) and tokens[j] == "and":
                j += 1
            if j < len(tokens) and tokens[j] in _WORD_TENS:
                val += _WORD_TENS[tokens[j]]
                j += 1
                if j < len(tokens) and tokens[j] in _WORD_UNITS:
                    if _WORD_UNITS[tokens[j]] < 10:
                        val += _WORD_UNITS[tokens[j]]
                        j += 1
            elif j < len(tokens) and tokens[j] in _WORD_UNITS:
                val += _WORD_UNITS[tokens[j]]
                j += 1
        if j + 1 < len(tokens) and tokens[j] == "point":
            frac_digits: list[str] = []
            k = j + 1
            while k < len(tokens) and tokens[k] in _WORD_UNITS:
                u = _WORD_UNITS[tokens[k]]
                if u >= 10:
                    break
                frac_digits.append(str(u))
                k += 1
            if frac_digits:
                found.add(f"{val}.{''.join(frac_digits)}".rstrip("0").rstrip("."))
                i = k
                continue
        found.add(str(val))
        i = j
    return found


def _extract_normalized_numbers(text: str) -> set[str]:
    """Extract digit and spelled-out English numeric tokens, normalized."""
    found: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace(",", "")
        if "." in cleaned:
            cleaned = cleaned.rstrip("0").rstrip(".")
        if cleaned:
            found.add(cleaned)
    found.update(_extract_word_numbers(text))
    return found


def _check_stat_card_numbers(
    script: EpisodeScript,
    warnings: list[str],
    details: dict[str, object],
) -> None:
    """Warn whenever a stat_card value disagrees with numbers in its beat text."""
    mismatches = 0
    for beat in script.beats:
        if beat.visual_type != "stat_card":
            continue
        stat_val = (
            beat.card.stat_value
            if beat.card and beat.card.stat_value
            else beat.stat_value
        )
        if not stat_val:
            continue
        card_nums = _extract_normalized_numbers(stat_val)
        if not card_nums:
            continue
        beat_nums = _extract_normalized_numbers(
            f"{beat.narration} {beat.english_text or ''}"
        )
        missing = sorted(card_nums - beat_nums)
        if missing:
            mismatches += 1
            warnings.append(
                f"Beat {beat.beat_id!r} stat_card value {stat_val!r} has number(s) "
                f"{', '.join(missing)} missing from narration/english_text"
            )
    details["stat_card_mismatches"] = mismatches


def check_duration_sanity(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    stream_info: Optional[StreamProbeInfo] = None,
    allow_english: bool = False,
) -> QaCheckResult:
    """Validate manifest/stream duration parity, beat pacing, and Hindi audio."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}

    manifest_path = episode_dir / "manifest.json"
    if not manifest_path.is_file():
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=[f"Missing manifest.json at {manifest_path}"],
        )

    try:
        manifest = EpisodeManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=[f"Invalid manifest.json: {exc}"],
        )

    if manifest.language_mode != "hinglish_audio_en_text" and not allow_english:
        errors.append(
            f"Mandatory Hindi/Hinglish audio rule violated in manifest: "
            f"{manifest.language_mode!r}"
        )

    if not manifest.beats:
        errors.append("manifest.json contains zero beats")
        return QaCheckResult(
            name="duration_sanity",
            passed=False,
            errors=errors,
            details=details,
        )

    beat_max_sec = cfg.channel.video.beat_max_sec
    beat_sum = 0.0
    for timing in manifest.beats:
        beat_sum += timing.duration_sec
        if not Path(timing.audio_path).is_file():
            errors.append(
                f"Beat {timing.beat_id!r} missing audio file {timing.audio_path}"
            )
        if timing.duration_sec < 0.4:
            errors.append(
                f"Beat {timing.beat_id!r} too short ({timing.duration_sec:.2f}s)"
            )
        elif timing.duration_sec > 25.0:
            errors.append(
                f"Beat {timing.beat_id!r} too long ({timing.duration_sec:.2f}s)"
            )
        elif timing.duration_sec > beat_max_sec:
            warnings.append(
                f"Beat {timing.beat_id!r} long visual hold "
                f"({timing.duration_sec:.2f}s > {beat_max_sec:g}s)"
            )

    total_sec = manifest.total_duration_sec
    if total_sec is None or total_sec <= 0.0:
        errors.append("manifest.total_duration_sec is missing or non-positive")
        total_sec = beat_sum

    details["manifest_duration_sec"] = round(total_sec, 2)
    details["beat_count"] = len(manifest.beats)
    details["beat_audio_sum_sec"] = round(beat_sum, 2)

    if total_sec < 15.0:
        errors.append(f"Episode duration {total_sec:.2f}s is below 15.0s minimum")
    max_sec = 180.0 if manifest.style_preset == "mews_9x16" else 1800.0
    if total_sec > max_sec:
        errors.append(
            f"Episode duration {total_sec:.2f}s exceeds {max_sec:.0f}s "
            f"limit for {manifest.style_preset}"
        )
    elif manifest.style_preset == "mews_9x16" and total_sec > 60.0:
        warnings.append(
            f"Shorts duration {total_sec:.2f}s exceeds 60s YouTube Shorts cap"
        )

    if stream_info is not None and stream_info.duration_sec > 0.0:
        delta = abs(stream_info.duration_sec - total_sec)
        # Allow minor AAC/container padding (at least 2.5s or 5% of total runtime).
        tolerance = max(2.5, 0.05 * total_sec)
        details["probed_duration_sec"] = stream_info.duration_sec
        details["duration_delta_sec"] = round(delta, 2)
        if delta > tolerance:
            errors.append(
                f"MP4 duration {stream_info.duration_sec:.2f}s diverges from "
                f"manifest {total_sec:.2f}s by {delta:.2f}s"
            )

    return QaCheckResult(
        name="duration_sanity",
        passed=not errors,
        errors=errors,
        warnings=warnings,
        details=details,
    )


def check_source_citations(
    episode_dir: Path,
    *,
    allow_unapproved: bool = False,
    max_stories: Optional[int] = None,
) -> QaCheckResult:
    """Verify script approval, beat source citations, assets, and description."""
    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, object] = {}

    script_path = episode_dir / "script.json"
    if not script_path.is_file():
        return QaCheckResult(
            name="source_citations",
            passed=False,
            errors=[f"Missing script.json at {script_path}"],
        )

    try:
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return QaCheckResult(
            name="source_citations",
            passed=False,
            errors=[f"Invalid script.json: {exc}"],
        )

    details["approved"] = script.approved
    details["stories_used"] = len(script.stories_used)
    if max_stories is not None and len(script.stories_used) > max_stories:
        errors.append(
            f"script.json has {len(script.stories_used)} stories, "
            f"exceeding max_stories={max_stories}"
        )
    if not script.approved:
        msg = "script.json has approved=False (human QA sign-off required)"
        if allow_unapproved:
            warnings.append(msg)
        else:
            errors.append(msg)

    stories_path = episode_dir / "stories.json"
    # Preset subdirs (e.g. output/YYYY-MM-DD/instagram/) share the parent stories.json.
    if not stories_path.is_file() and episode_dir.parent.name != "output":
        parent_stories = episode_dir.parent / "stories.json"
        if parent_stories.is_file():
            stories_path = parent_stories

    errors.extend(
        verify_script_grounding(
            script, stories_path if stories_path.is_file() else None
        )
    )
    _check_stat_card_numbers(script, warnings, details)
    if not stories_path.is_file():
        warnings.append("stories.json not found; skipped cross-file URL check")

    beat_by_id = {b.beat_id: b for b in script.beats}
    for beat in script.beats:
        if beat.section in {"story", "context"}:
            src_label = beat.on_screen_source.strip().lower()
            if src_label in _PLACEHOLDER_SOURCES:
                errors.append(
                    f"Beat {beat.beat_id!r} has placeholder on_screen_source "
                    f"{beat.on_screen_source!r}"
                )

    manifest_path = episode_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = EpisodeManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
            manifest_ids = {t.beat_id for t in manifest.beats}
            for beat in script.beats:
                if beat.beat_id not in manifest_ids:
                    errors.append(f"Beat {beat.beat_id!r} missing from manifest.json")
            for timing in manifest.beats:
                va = timing.visual_asset
                if not Path(va.local_path).is_file():
                    errors.append(
                        f"Beat {timing.beat_id!r} missing visual {va.local_path}"
                    )
                s_beat = beat_by_id.get(timing.beat_id)
                if s_beat and s_beat.section in {"story", "context"}:
                    if va.story_source_url is None:
                        errors.append(
                            f"Beat {timing.beat_id!r} visual missing "
                            "story_source_url"
                        )
                    if (
                        s_beat.visual_type == "stock_photo"
                        and va.provider == "local_card"
                    ):
                        warnings.append(
                            f"Beat {timing.beat_id!r} used local_card fallback "
                            "instead of stock photo"
                        )
        except Exception as exc:
            errors.append(f"Invalid manifest.json during citation check: {exc}")

    meta_path = episode_dir / "metadata.json"
    if meta_path.is_file():
        try:
            meta = EpisodeMetadata.model_validate_json(
                meta_path.read_text(encoding="utf-8")
            )
            for ref in script.stories_used:
                if str(ref.url) not in meta.description:
                    errors.append(
                        f"metadata.json description missing source URL for "
                        f"{ref.story_id!r}"
                    )
            for field_text in (meta.title, meta.description):
                if _META_EXCLUSION_RE.search(field_text):
                    errors.append(
                        "metadata.json contains forbidden meta-exclusion copy"
                    )
        except Exception as exc:
            errors.append(f"Invalid metadata.json during citation check: {exc}")

    visuals_path = episode_dir / "visuals" / "visuals.json"
    if visuals_path.is_file():
        try:
            visuals_manifest = VisualsManifest.model_validate_json(
                visuals_path.read_text(encoding="utf-8")
            )
            if visuals_manifest.vision_qa_checked is not None:
                details["vision_qa_checked"] = visuals_manifest.vision_qa_checked
            if visuals_manifest.vision_qa_cache_hits is not None:
                details["vision_qa_cache_hits"] = visuals_manifest.vision_qa_cache_hits
            if visuals_manifest.vision_qa_unavailable_count is not None:
                unavail = visuals_manifest.vision_qa_unavailable_count
                details["vision_qa_unavailable_count"] = unavail
                if unavail > 0:
                    warnings.append(
                        f"Vision QA was unavailable for {unavail} check(s); "
                        "affected beats fell back to verified same-story photos "
                        "or branded cards"
                    )
        except Exception as exc:
            warnings.append(f"Could not read visuals/visuals.json QA counters: {exc}")

    return QaCheckResult(
        name="source_citations",
        passed=not errors,
        errors=errors,
        warnings=warnings,
        details=details,
    )
