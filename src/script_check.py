"""Pre-Gate #1 script fact-pairing and Hinglish/hook verification helper.

Powers ``python -m src.patch_helper script check --date YYYY-MM-DD`` so human
and AI reviewers get compact claim-to-source snippets alongside Hinglish,
Devanagari, grounding, and hook checks without reading 400 KB ``stories.json``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from src.schemas import EpisodeScript, StoriesBundle, StoryItem
from src.scriptwriter.models import _DEVANAGARI_RE
from src.scriptwriter.review import verify_script_grounding
from src.scriptwriter.validation import check_hinglish_narration, check_reel_hook_words

_NUM_CLAIM_RE = re.compile(
    r"(?:₹|\$|€|£|Rs\.?\s*)?\d[\d,]*(?:\.\d+)?"
    r"(?:\s*(?:%|percent|cr|crore|lakh|billion|million|trillion|bn|mn|"
    r"km|mw|gw|kg|tonnes|tons|bps))?",
    re.IGNORECASE,
)
_DIGIT_CORE_RE = re.compile(r"\d+(?:\.\d+)?")
_TINY_NOISE_UNITS = {"%", "percent", "cr", "crore", "lakh", "billion", "million", "bn"}


def _extract_claim_tokens(text: str) -> list[str]:
    """Extract meaningful numeric claims (skipping bare single-digit noise)."""
    claims: list[str] = []
    seen: set[str] = set()
    for match in _NUM_CLAIM_RE.finditer(text or ""):
        raw = " ".join(match.group(0).split()).strip()
        lower = raw.lower()
        core = raw.replace(",", "").replace(" ", "")
        # Skip bare single digits like "1" or "2" unless attached to unit/currency.
        if core.isdigit() and int(core) < 10:
            continue
        has_context = any(tok in lower for tok in _TINY_NOISE_UNITS) or any(
            sym in raw for sym in ("₹", "$", "€", "£", "rs")
        )
        digits = _DIGIT_CORE_RE.search(core)
        if digits is None:
            continue
        num_val = digits.group(0)
        if not has_context and num_val.isdigit() and len(num_val) < 2:
            continue
        if lower not in seen:
            seen.add(lower)
            claims.append(raw)
    return claims


def _story_corpus(story: StoryItem) -> str:
    parts = [story.title or "", story.summary_text or ""]
    return " ".join(parts)


def _find_snippet(corpus: str, claim: str, *, radius: int = 48) -> Optional[str]:
    """Find a short source snippet containing ``claim``'s numeric core."""
    if not corpus:
        return None
    norm_claim = claim.replace(",", "")
    core_match = _DIGIT_CORE_RE.search(norm_claim)
    if core_match is None:
        return None
    num = core_match.group(0)
    # Allow optional commas inside integers (e.g. "1200" matches "1,200").
    if num.isdigit() and len(num) >= 4:
        pattern = r"\b" + r",?".join(re.escape(ch) for ch in num) + r"\b"
    else:
        pattern = r"(?<!\d)" + re.escape(num) + r"(?!\d)"
    hit = re.search(pattern, corpus)
    if hit is None:
        return None
    start = max(0, hit.start() - radius)
    end = min(len(corpus), hit.end() + radius)
    snippet = " ".join(corpus[start:end].split())
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(corpus) else ""
    return f"{prefix}{snippet}{suffix}"


def check_script_package(
    episode_dir: Path,
    *,
    max_hook_words: int = 10,
) -> dict[str, Any]:
    """Run grounding, Hinglish, Devanagari, hook & number-source pairing checks."""
    script_path = episode_dir / "script.json"
    if not script_path.is_file():
        raise FileNotFoundError(f"Missing script.json: {script_path}")
    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))

    stories_path = episode_dir / "stories.json"
    stories_by_id: dict[str, StoryItem] = {}
    if stories_path.is_file():
        bundle = StoriesBundle.model_validate_json(
            stories_path.read_text(encoding="utf-8")
        )
        stories_by_id = {s.id: s for s in bundle.stories}

    grounding_errors = verify_script_grounding(
        script, stories_path if stories_path.is_file() else None
    )
    hinglish_errors: list[str] = []
    devanagari_on_screen: list[str] = []
    hook_warnings: list[str] = []
    matched_claims: list[dict[str, str]] = []
    unverified_numbers: list[dict[str, str]] = []

    is_hinglish = script.language_mode == "hinglish_audio_en_text"
    checked_hook = False

    for beat in script.beats:
        if is_hinglish:
            err = check_hinglish_narration(beat.narration)
            if err is not None:
                hinglish_errors.append(f"{beat.beat_id}: {err}")

        for field_name in (
            "on_screen_text",
            "on_screen_headline",
            "english_text",
            "stat_label",
            "stat_note",
        ):
            val = getattr(beat, field_name, None)
            if val and _DEVANAGARI_RE.search(str(val)):
                devanagari_on_screen.append(f"{beat.beat_id}.{field_name}")

        if not checked_hook and beat.section == "story":
            checked_hook = True
            hook_text = (beat.on_screen_headline or beat.on_screen_text or "").strip()
            if hook_text:
                hook_err = check_reel_hook_words(hook_text, max_words=max_hook_words)
                if hook_err is not None:
                    hook_warnings.append(f"{beat.beat_id}: {hook_err}")

        if beat.section not in {"story", "context"} or not beat.story_id:
            continue
        story = stories_by_id.get(beat.story_id)
        if story is None:
            continue
        corpus = _story_corpus(story)
        claim_text = " ".join(
            str(x)
            for x in (
                beat.narration,
                beat.on_screen_text or "",
                beat.english_text or "",
                beat.stat_value or "",
            )
            if x
        )
        for claim in _extract_claim_tokens(claim_text):
            snippet = _find_snippet(corpus, claim)
            if snippet is not None:
                matched_claims.append(
                    {
                        "beat_id": beat.beat_id,
                        "story_id": beat.story_id,
                        "claim": claim,
                        "snippet": snippet,
                    }
                )
            else:
                unverified_numbers.append(
                    {
                        "beat_id": beat.beat_id,
                        "story_id": beat.story_id,
                        "claim": claim,
                        "source_url": str(story.url),
                    }
                )

    hard_errors = grounding_errors + hinglish_errors + devanagari_on_screen
    return {
        "run_date": script.run_date.isoformat(),
        "approved": script.approved,
        "language_mode": script.language_mode,
        "stories_loaded": len(stories_by_id),
        "beats_count": len(script.beats),
        "passed": len(hard_errors) == 0,
        "grounding_errors": grounding_errors,
        "hinglish_errors": hinglish_errors,
        "devanagari_on_screen": devanagari_on_screen,
        "hook_warnings": hook_warnings,
        "matched_claims": matched_claims,
        "unverified_numbers": unverified_numbers,
    }


def format_script_check(report: dict[str, Any]) -> str:
    """Format compact Markdown review output for Human Gate #1."""
    status = "PASS" if report["passed"] else "FAIL"
    lines = [
        f"# Script Check — {report['run_date']} ({status})",
        f"- approved={report['approved']} | mode={report['language_mode']} | "
        f"beats={report['beats_count']} | stories_loaded={report['stories_loaded']}",
        f"- grounding_errors={len(report['grounding_errors'])} | "
        f"hinglish_errors={len(report['hinglish_errors'])} | "
        f"devanagari_on_screen={len(report['devanagari_on_screen'])} | "
        f"hook_warnings={len(report['hook_warnings'])} | "
        f"unverified_numbers={len(report['unverified_numbers'])} | "
        f"matched_claims={len(report['matched_claims'])}",
    ]
    if report["grounding_errors"]:
        lines.append("\n## Grounding Errors")
        for err in report["grounding_errors"]:
            lines.append(f"- {err}")
    if report["hinglish_errors"]:
        lines.append("\n## Hinglish Errors")
        for err in report["hinglish_errors"]:
            lines.append(f"- {err}")
    if report["devanagari_on_screen"]:
        lines.append("\n## Devanagari On-Screen Fields")
        for fld in report["devanagari_on_screen"]:
            lines.append(f"- {fld}")
    if report["hook_warnings"]:
        lines.append("\n## Hook Warnings")
        for warn in report["hook_warnings"]:
            lines.append(f"- {warn}")
    if report["unverified_numbers"]:
        lines.append("\n## Unverified Numbers (check vs source)")
        for item in report["unverified_numbers"][:20]:
            lines.append(
                f"- `{item['beat_id']}` ({item['story_id']}): **{item['claim']}** "
                f"— {item['source_url']}"
            )
    if report["matched_claims"]:
        lines.append("\n## Matched Claims (sample)")
        for item in report["matched_claims"][:12]:
            lines.append(
                f"- `{item['beat_id']}` **{item['claim']}**: \"{item['snippet']}\""
            )
    return "\n".join(lines)
