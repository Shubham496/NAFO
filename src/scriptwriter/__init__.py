"""Stage 2: Fact-grounded scriptwriter, pronunciation pass & metadata package."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from typing import Optional

from src.config_loader import load_config
from src.gather import resolve_timezone
from src.scriptwriter.generation import (
    _LlmBeatRewrite,
    _call_gemini_structured,
    _draft_word_count,
    _generate_batched_production_draft,
    _is_transient_gemini_error,
    _needs_production_expansion,
    _repair_hinglish_draft,
    _rewrite_hinglish_beat,
    generate_script_and_metadata,
)
from src.scriptwriter.models import (
    _CARD_BLOCK_RE,
    _DEVANAGARI_RE,
    _HINGLISH_FUNCTION_WORDS,
    _INTRO_PREVIEW_RE,
    _META_EXCLUSION_RE,
    _WORD_TOKEN_RE,
    EpisodeMetadata,
    _LlmBeatDraft,
    _LlmEpisodeDraft,
    _LlmStoryScriptDraft,
)
from src.scriptwriter.prompts import (
    _beat_pacing_guide,
    build_scriptwriter_prompt,
    normalize_pronunciation,
    select_stories_for_episode,
)
from src.scriptwriter.review import (
    _apply_beat_edit,
    approve_script,
    format_script_review_summary,
    require_approved_script,
    verify_script_grounding,
)
from src.scriptwriter.validation import (
    _sanitize_intro_welcome,
    assemble_episode_script,
    build_episode_metadata,
    check_hinglish_narration,
    check_reel_hook_words,
    is_numeric_stat_value,
    validate_hinglish_narration,
)

__all__ = [
    "EpisodeMetadata",
    "_CARD_BLOCK_RE",
    "_DEVANAGARI_RE",
    "_HINGLISH_FUNCTION_WORDS",
    "_INTRO_PREVIEW_RE",
    "_LlmBeatDraft",
    "_LlmBeatRewrite",
    "_LlmEpisodeDraft",
    "_LlmStoryScriptDraft",
    "_META_EXCLUSION_RE",
    "_WORD_TOKEN_RE",
    "_apply_beat_edit",
    "_beat_pacing_guide",
    "_call_gemini_structured",
    "_draft_word_count",
    "_generate_batched_production_draft",
    "_is_transient_gemini_error",
    "_needs_production_expansion",
    "_repair_hinglish_draft",
    "_rewrite_hinglish_beat",
    "_sanitize_intro_welcome",
    "approve_script",
    "assemble_episode_script",
    "build_episode_metadata",
    "build_scriptwriter_prompt",
    "check_hinglish_narration",
    "check_reel_hook_words",
    "format_script_review_summary",
    "generate_script_and_metadata",
    "is_numeric_stat_value",
    "main",
    "normalize_pronunciation",
    "require_approved_script",
    "select_stories_for_episode",
    "validate_hinglish_narration",
    "verify_script_grounding",
]


def main() -> None:
    """CLI entrypoint for Stage 2 generation and human review gate."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 2: Fact-grounded script & review gate"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--stories",
        type=int,
        default=None,
        help="Override number of stories to include from stories.json",
    )
    parser.add_argument(
        "--mode",
        choices=("production", "test"),
        default=None,
        help="Duration mode: production (8-10 min) or test (1.2-1.5 min)",
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Run the Task 2.3 human review gate on existing script.json",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Non-interactively mark script.json approved=True (use with --review)",
    )
    parser.add_argument(
        "--reject",
        action="store_true",
        help="Non-interactively mark script.json approved=False (use with --review)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing approved or edited script.json",
    )
    args = parser.parse_args()
    if args.approve and args.reject:
        parser.error("Cannot specify both --approve and --reject")

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    stories_path = episode_dir / "stories.json"
    script_path = episode_dir / "script.json"

    if args.review or args.approve or args.reject:
        decision: Optional[bool] = None
        if args.approve:
            decision = True
        elif args.reject:
            decision = False
        reviewed = approve_script(
            script_path,
            approve=decision,
            stories_path=stories_path if stories_path.is_file() else None,
            pronunciation=cfg.pronunciation,
        )
        print(f"Review complete (approved={reviewed.approved}) -> {script_path}")
        return

    import time

    from src.cli_summary import print_stage_summary

    t0 = time.monotonic()
    script, metadata, script_path, meta_path = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=episode_dir,
        story_count=args.stories,
        mode=args.mode,
        force=args.force,
    )
    elapsed = time.monotonic() - t0
    iso = run_date.isoformat()
    print(
        f"Generated script ({len(script.beats)} beats, "
        f"{len(script.stories_used)} stories, approved={script.approved}) "
        f"-> {script_path}"
    )
    print(f"Generated metadata ({metadata.title!r}) -> {meta_path}")
    print_stage_summary(
        "script",
        status="OK",
        duration_sec=elapsed,
        run_date=iso,
        counts={
            "beats": len(script.beats),
            "stories": len(script.stories_used),
            "approved": script.approved,
        },
        warnings=0,
        artifact=script_path,
        next_cmd=f"python -m src.patch_helper script check --date {iso}",
    )
