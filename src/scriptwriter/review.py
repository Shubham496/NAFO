"""Stage 2 human QA verification, editing, and approval gate helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from src.config_loader import PronunciationConfig
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    StoriesBundle,
)
from src.scriptwriter.models import _META_EXCLUSION_RE
from src.scriptwriter.prompts import normalize_pronunciation
from src.scriptwriter.validation import check_hinglish_narration


def verify_script_grounding(
    script: EpisodeScript,
    stories_path: Optional[Path] = None,
) -> list[str]:
    """Validate fact-grounding invariants and return any error messages."""
    errors: list[str] = []
    refs_by_id = {ref.story_id: ref for ref in script.stories_used}

    if stories_path is not None:
        if not stories_path.is_file():
            errors.append(f"Stories file not found for verification: {stories_path}")
        else:
            bundle = StoriesBundle.model_validate_json(
                stories_path.read_text(encoding="utf-8")
            )
            bundle_by_id = {s.id: s for s in bundle.stories}
            for ref in script.stories_used:
                story = bundle_by_id.get(ref.story_id)
                if story is None:
                    errors.append(
                        f"Story {ref.story_id!r} missing from {stories_path.name}"
                    )
                elif str(ref.url) != str(story.url):
                    errors.append(
                        f"Story {ref.story_id!r} URL mismatch against "
                        f"{stories_path.name}"
                    )

    for beat in script.beats:
        if beat.section in {"story", "context"}:
            ref = refs_by_id.get(beat.story_id or "")
            if ref is None:
                errors.append(
                    f"Beat {beat.beat_id!r} references unknown story_id "
                    f"{beat.story_id!r}"
                )
            elif str(beat.source_url) != str(ref.url):
                errors.append(
                    f"Beat {beat.beat_id!r} source_url does not match story "
                    f"{ref.story_id!r}"
                )
        for text_field in (beat.narration, beat.on_screen_text or ""):
            if _META_EXCLUSION_RE.search(text_field):
                errors.append(
                    f"Beat {beat.beat_id!r} contains forbidden meta-exclusion " "copy"
                )
    return errors


def format_script_review_summary(script: EpisodeScript) -> str:
    """Format an episode script into a human-readable QA review checklist."""
    lines = [
        f"=== SCRIPT REVIEW: {script.run_date.isoformat()} ===",
        f"Title   : {script.episode_title}",
        f"Mode    : {script.language_mode} | Voice: {script.voice} | "
        f"Preset: {script.style_preset}",
        f"Approved: {script.approved}",
        "",
        "Sources:",
    ]
    for ref in script.stories_used:
        lines.append(f"  - [{ref.story_id}] {ref.source_name}: {ref.url}")

    lines.append("\nBeats:")
    for beat in script.beats:
        lines.append(
            f"  [{beat.beat_id}] ({beat.section} / {beat.visual_type}) "
            f"{beat.chapter_title or ''}".rstrip()
        )
        if beat.on_screen_text:
            lines.append(f"    Screen   : {beat.on_screen_text}")
        if beat.stat_value:
            lines.append(f"    Stat     : {beat.stat_value} — {beat.stat_label or ''}")
        lines.append(f"    Narration: {beat.narration}")
        if beat.tts_text and beat.tts_text != beat.narration:
            lines.append(f"    TTS Text : {beat.tts_text}")
        lines.append(f"    Source   : {beat.on_screen_source}")
    return "\n".join(lines)


def _apply_beat_edit(
    script: EpisodeScript,
    beat_id: str,
    pronunciation: Optional[PronunciationConfig],
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> bool:
    """Interactively edit one beat and return whether any field changed."""
    target = next((b for b in script.beats if b.beat_id == beat_id), None)
    if target is None:
        output_fn(f"Beat {beat_id!r} not found.")
        return False

    changed = False
    output_fn(f"Current narration: {target.narration}")
    while True:
        new_narration = input_fn("New narration (Enter to keep): ").strip()
        if not new_narration:
            break
        if script.language_mode == "hinglish_audio_en_text":
            err = check_hinglish_narration(new_narration)
            if err is not None:
                output_fn(f"Invalid Hinglish narration: {err}. Please try again.")
                continue
        break
    narration_changed = bool(new_narration) and new_narration != target.narration
    if new_narration:
        if narration_changed:
            changed = True
        target.narration = new_narration
        target.caption_text = new_narration
        if pronunciation is not None:
            target.tts_text = normalize_pronunciation(new_narration, pronunciation)
        else:
            target.tts_text = new_narration

    output_fn(f"Current on-screen text: {target.on_screen_text or ''}")
    new_screen = input_fn("New on-screen text (Enter to keep): ").strip()
    if new_screen:
        if new_screen != (target.on_screen_text or ""):
            changed = True
        target.on_screen_text = new_screen

    extra_changed = _edit_english_and_stat_fields(
        target,
        narration_changed=narration_changed,
        input_fn=input_fn,
        output_fn=output_fn,
    )
    return changed or extra_changed


def _edit_english_and_stat_fields(
    target: ScriptBeat,
    *,
    narration_changed: bool,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> bool:
    """Prompt for ``english_text`` and stat fields; return whether any changed."""
    changed = False
    if target.english_text and target.english_text.strip():
        output_fn(f"Current english_text: {target.english_text}")
        prompt = (
            "New english_text (Enter to clear stale value): "
            if narration_changed
            else "New english_text (Enter to keep): "
        )
        new_english = input_fn(prompt).strip()
        if new_english:
            if new_english != target.english_text:
                changed = True
            target.english_text = new_english
        elif narration_changed:
            target.english_text = None
            changed = True
            output_fn("Cleared stale english_text because narration changed.")
    elif narration_changed and target.english_text is not None:
        target.english_text = None
        changed = True

    has_stats = target.visual_type == "stat_card" or any(
        getattr(target, field) or (target.card and getattr(target.card, field))
        for field in ("stat_value", "stat_label", "stat_note")
    )
    if not has_stats:
        return changed

    for field in ("stat_value", "stat_label", "stat_note"):
        current_val = getattr(target, field)
        if current_val is None and target.card is not None:
            current_val = getattr(target.card, field)
        output_fn(f"Current {field}: {current_val or ''}")
        raw = input_fn(f"New {field} (Enter to keep, '-' to clear): ").strip()
        if not raw:
            continue
        updated: Optional[str] = None if raw == "-" else raw
        if updated != current_val:
            changed = True
        setattr(target, field, updated)
        if target.card is not None:
            setattr(target.card, field, updated)
    return changed


def _check_script_hinglish(script: EpisodeScript) -> list[str]:
    """Return per-beat Hinglish validation errors for Hinglish-mode scripts."""
    if script.language_mode != "hinglish_audio_en_text":
        return []
    return [
        f"Beat {b.beat_id!r}: {err}"
        for b in script.beats
        if (err := check_hinglish_narration(b.narration)) is not None
    ]


def approve_script(
    script_path: Path,
    *,
    approve: Optional[bool] = None,
    stories_path: Optional[Path] = None,
    pronunciation: Optional[PronunciationConfig] = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> EpisodeScript:
    """Human review gate for ``script.json`` before TTS/visuals/rendering.

    Pass ``approve=True`` or ``approve=False`` for non-interactive CLI updates,
    or leave ``approve=None`` for interactive review and optional inline edits.
    """
    if not script_path.is_file():
        raise FileNotFoundError(f"Script file not found: {script_path}")

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    resolved_stories = stories_path
    if resolved_stories is None:
        sibling = script_path.parent / "stories.json"
        if sibling.is_file():
            resolved_stories = sibling

    errors = verify_script_grounding(script, stories_path=resolved_stories)
    if errors:
        raise ValueError(
            "Script failed fact-grounding check:\n- " + "\n- ".join(errors)
        )

    if approve is True:
        hinglish_errors = _check_script_hinglish(script)
        if hinglish_errors:
            raise ValueError(
                "Cannot approve — Hinglish check failed:\n- "
                + "\n- ".join(hinglish_errors)
            )
        script.approved = True
        script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        return script

    if approve is False:
        script.approved = False
        script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        return script

    output_fn(format_script_review_summary(script))
    has_unsaved_edits = False
    while True:
        choice = input_fn(
            "\nAction: [a]pprove / [r]eject / [e <beat_id>] edit / [q]uit: "
        ).strip()
        lower = choice.lower()
        if lower in {"a", "approve"}:
            post_errors = verify_script_grounding(script, stories_path=resolved_stories)
            if post_errors:
                raise ValueError(
                    "Script failed fact-grounding check:\n- " + "\n- ".join(post_errors)
                )
            hinglish_errors = _check_script_hinglish(script)
            if hinglish_errors:
                output_fn(
                    "Cannot approve — Hinglish check failed:\n- "
                    + "\n- ".join(hinglish_errors)
                )
                continue
            script.approved = True
            script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
            output_fn(f"Approved script saved -> {script_path}")
            return script
        if lower in {"r", "reject"}:
            script.approved = False
            script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
            output_fn(f"Rejected script (approved=False) saved -> {script_path}")
            return script
        if lower in {"q", "quit"}:
            if has_unsaved_edits:
                confirm = (
                    input_fn("You have unsaved edits. Discard and quit? [y/N]: ")
                    .strip()
                    .lower()
                )
                if confirm not in {"y", "yes"}:
                    output_fn("Quit cancelled; edits kept in session.")
                    continue
            output_fn("Exited review without changing approval status.")
            return script
        if lower.startswith("e "):
            beat_id = choice[2:].strip()
            if _apply_beat_edit(script, beat_id, pronunciation, input_fn, output_fn):
                has_unsaved_edits = True
            continue
        output_fn("Invalid choice. Enter a, r, e <beat_id>, or q.")


def require_approved_script(script_path: Path) -> EpisodeScript:
    """Load ``script.json`` and enforce ``approved=True`` for downstream stages."""
    if not script_path.is_file():
        raise FileNotFoundError(f"Script file not found: {script_path}")
    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    if not script.approved:
        raise PermissionError(
            f"Script {script_path} is not approved yet (approved=False). "
            f"Review and approve it first with: python -m src.scriptwriter "
            f"--review --date {script.run_date.isoformat()} --approve"
        )
    return script
