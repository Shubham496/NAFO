"""Gemini structured generation, batched expansion & Hinglish beat retry."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Callable, Literal, Optional, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config_loader import AppConfig
from src.schemas import (
    EpisodeScript,
    StoriesBundle,
    StoryItem,
)
from src.scriptwriter.models import (
    EpisodeMetadata,
    _LlmBeatDraft,
    _LlmEpisodeDraft,
    _LlmStoryScriptDraft,
)
from src.scriptwriter.prompts import (
    _beat_pacing_guide,
    build_scriptwriter_prompt,
    select_stories_for_episode,
)
from src.scriptwriter.validation import (
    assemble_episode_script,
    build_episode_metadata,
    check_hinglish_narration,
)

logger = logging.getLogger(__name__)
_SchemaT = TypeVar("_SchemaT", bound=BaseModel)


def _is_transient_gemini_error(exc: Exception) -> bool:
    """Identify transient 429/503/timeout API errors eligible for fallback."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return True
    msg = f"{type(exc).__name__} {exc}".upper()
    return any(
        tok in msg
        for tok in (
            "429",
            "503",
            "UNAVAILABLE",
            "RESOURCE_EXHAUSTED",
            "HIGH DEMAND",
            "TIMEOUT",
            "TIMED OUT",
        )
    )


def _scripting_model_chain(cfg: AppConfig) -> list[str]:
    """Return deduplicated primary + fallback Gemini scripting models."""
    candidates = [
        cfg.channel.scripting.model.strip(),
        *(m.strip() for m in cfg.channel.scripting.fallback_models),
    ]
    return list(dict.fromkeys(m for m in candidates if m))


def _call_gemini_schema(
    prompt: str,
    cfg: AppConfig,
    schema: type[_SchemaT],
    *,
    timeout_ms: int = 60_000,
    client: Optional[genai.Client] = None,
) -> _SchemaT:
    """Invoke Gemini structured output with timeout and transient model fallback."""
    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                # Disable SDK internal retries so model_chain fallback triggers quickly.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    model_chain = _scripting_model_chain(cfg)
    last_exc: Optional[Exception] = None

    for idx, model_name in enumerate(model_chain):
        try:
            response = active_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            raw_text = (getattr(response, "text", None) or "").strip()
            if not raw_text:
                raise ValueError("Gemini scriptwriter returned an empty response")
            return schema.model_validate_json(raw_text)
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(model_chain) and _is_transient_gemini_error(exc):
                continue
            raise

    assert last_exc is not None
    raise last_exc


def _call_gemini_structured(
    prompt: str,
    cfg: AppConfig,
    client: Optional[genai.Client] = None,
) -> _LlmEpisodeDraft:
    """Invoke Gemini structured output for an episode draft with model fallback."""
    return _call_gemini_schema(
        prompt, cfg, _LlmEpisodeDraft, timeout_ms=60_000, client=client
    )


def _draft_word_count(draft: _LlmEpisodeDraft) -> int:
    """Count total spoken narration words across intro, stories, and outro."""
    total = len(draft.intro_narration.split()) + len(draft.outro_narration.split())
    for story in draft.stories:
        total += sum(len(beat.narration.split()) for beat in story.beats)
    return total


def _needs_production_expansion(
    draft: _LlmEpisodeDraft,
    cfg: AppConfig,
) -> bool:
    """Return True when a production draft is too short for the 8-10 min target."""
    scripting = cfg.channel.scripting
    min_total_words = int(scripting.target_duration_minutes * 165)
    if _draft_word_count(draft) < min_total_words:
        return True
    return any(len(st.beats) < scripting.min_beats_per_story for st in draft.stories)


class _LlmEpisodeMetaSummary(BaseModel):
    """Lightweight title/description synthesis across all merged stories."""

    episode_title: str = Field(
        description="Concise YouTube briefing title covering the top stories."
    )
    youtube_description: str = Field(
        description="2-3 sentence summary covering the full episode's key stories."
    )


def _synthesize_episode_metadata(
    stories: list[StoryItem],
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
) -> _LlmEpisodeMetaSummary:
    """Synthesize episode title and description across all covered headlines."""
    headlines = "\n".join(
        f"- [{s.category.upper()}] {s.title} ({s.source_name})" for s in stories
    )
    prompt = (
        "Write an English YouTube `episode_title` (<= 85 chars, plain text, no "
        "angle brackets) and a 2-3 sentence English `youtube_description` covering "
        "this full daily news briefing. Mention ONLY facts present in the headlines "
        "below; do not invent numbers, quotes, or claims.\n\n"
        f"Headlines covered:\n{headlines}"
    )
    return _call_gemini_schema(
        prompt, cfg, _LlmEpisodeMetaSummary, timeout_ms=30_000, client=client
    )


def _retry_single_story_draft(
    story: StoryItem,
    cfg: AppConfig,
    *,
    words_guide: str,
    client: Optional[genai.Client] = None,
) -> Optional[_LlmEpisodeDraft]:
    """Retry a single omitted story individually; return None if it still fails."""
    scripting = cfg.channel.scripting
    single_prompt = (
        f"{build_scriptwriter_prompt([story], cfg, mode='production')}\n\n"
        f"IMPORTANT: Return ONLY story_id `{story.id}` with "
        f"{scripting.min_beats_per_story}-{scripting.max_beats_per_story} "
        f"beats ({words_guide}). Keep its opening `on_screen_text` <= 10 words."
    )
    try:
        return _call_gemini_structured(single_prompt, cfg, client=client)
    except Exception as exc:
        logger.warning(
            "Single-story retry failed for '%s' (%s): %s",
            story.id,
            story.title,
            exc,
        )
        return None


def _generate_batched_production_draft(
    selected: list[StoryItem],
    cfg: AppConfig,
    *,
    client: Optional[genai.Client] = None,
    batch_size: int = 3,
) -> _LlmEpisodeDraft:
    """Generate production drafts in small batches so Gemini never drops stories."""
    scripting = cfg.channel.scripting
    _min_w, _max_w, words_guide = _beat_pacing_guide(cfg)
    all_story_drafts: list[_LlmStoryScriptDraft] = []
    all_tags: list[str] = []
    first_draft: Optional[_LlmEpisodeDraft] = None
    last_draft: Optional[_LlmEpisodeDraft] = None

    for start in range(0, len(selected), batch_size):
        chunk = selected[start : start + batch_size]
        want_ids = [s.id for s in chunk]
        batch_prompt = (
            f"{build_scriptwriter_prompt(chunk, cfg, mode='production')}\n\n"
            f"IMPORTANT: Return ALL {len(chunk)} stories in order with "
            f"{scripting.min_beats_per_story}-{scripting.max_beats_per_story} "
            f"beats each ({words_guide}). Keep each story's opening "
            "`on_screen_text` <= 10 words."
        )
        batch_draft = _call_gemini_structured(batch_prompt, cfg, client=client)
        got_ids = [s.story_id for s in batch_draft.stories]
        # Retry once if the batch omitted a story_id; keep whichever covered more.
        if any(sid not in got_ids for sid in want_ids):
            retry_draft = _call_gemini_structured(batch_prompt, cfg, client=client)
            retry_ids = [s.story_id for s in retry_draft.stories]
            if len(set(retry_ids) & set(want_ids)) >= len(set(got_ids) & set(want_ids)):
                batch_draft = retry_draft

        if first_draft is None:
            first_draft = batch_draft
        last_draft = batch_draft
        by_sid = {s.story_id: s for s in batch_draft.stories}
        for story in chunk:
            if story.id in by_sid:
                all_story_drafts.append(by_sid[story.id])
                continue
            single_draft = _retry_single_story_draft(
                story, cfg, words_guide=words_guide, client=client
            )
            single_by_sid = (
                {s.story_id: s for s in single_draft.stories} if single_draft else {}
            )
            if story.id in single_by_sid:
                all_story_drafts.append(single_by_sid[story.id])
                if single_draft is not None:
                    all_tags.extend(single_draft.tags)
            else:
                logger.warning(
                    "Story '%s' (%s) was still omitted after batch and single-story "
                    "retries; skipping it from episode draft.",
                    story.id,
                    story.title,
                )
        all_tags.extend(batch_draft.tags)

    assert first_draft is not None and last_draft is not None
    episode_title = first_draft.episode_title
    youtube_description = first_draft.youtube_description
    covered_ids = {s.story_id for s in all_story_drafts}
    covered_stories = [s for s in selected if s.id in covered_ids]
    if covered_stories and len(selected) > batch_size:
        try:
            meta = _synthesize_episode_metadata(covered_stories, cfg, client=client)
            if meta.episode_title.strip():
                episode_title = meta.episode_title.strip()
            if meta.youtube_description.strip():
                youtube_description = meta.youtube_description.strip()
        except Exception as exc:
            logger.warning(
                "Cross-batch metadata synthesis failed (%s); falling back to "
                "Batch 1 title/description.",
                exc,
            )
    return first_draft.model_copy(
        update={
            "episode_title": episode_title,
            "youtube_description": youtube_description,
            "stories": all_story_drafts,
            "outro_narration": last_draft.outro_narration,
            "outro_on_screen": last_draft.outro_on_screen,
            "tags": list(dict.fromkeys(all_tags))[:15],
        }
    )


class _LlmBeatRewrite(BaseModel):
    """Single-beat Roman-script Hinglish rewrite emitted on validation retry."""

    narration: str = Field(
        description="Rewritten beat narration in Roman-script Hinglish only."
    )


def _rewrite_hinglish_beat(
    bad_text: str,
    reason: str,
    story_context: str,
    cfg: AppConfig,
    client: Optional[genai.Client] = None,
) -> str:
    """Ask Gemini once to rewrite a single failing beat into Roman Hinglish."""
    active_client = client
    if active_client is None:
        api_key = cfg.env.require_gemini_key()
        active_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=30_000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    prompt = (
        "Rewrite ONLY the single news narration beat below into natural, "
        "conversational Roman-script Hinglish (Latin letters ONLY — zero "
        "Devanagari characters, NOT purely English). Preserve every fact, "
        "number, date, and name accurately without adding new claims.\n"
        f"Story context: {story_context}\n"
        f"Validation error: {reason}\n"
        f"Beat to rewrite: {bad_text}"
    )
    model_chain = _scripting_model_chain(cfg)
    last_exc: Optional[Exception] = None
    for idx, model_name in enumerate(model_chain):
        try:
            response = active_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=_LlmBeatRewrite,
                ),
            )
            raw = (getattr(response, "text", None) or "").strip()
            if not raw:
                raise ValueError("Empty response during single-beat Hinglish retry")
            return _LlmBeatRewrite.model_validate_json(raw).narration.strip()
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(model_chain) and _is_transient_gemini_error(exc):
                continue
            raise

    assert last_exc is not None
    raise last_exc


def _repair_hinglish_draft(
    draft: _LlmEpisodeDraft,
    stories: list[StoryItem],
    cfg: AppConfig,
    *,
    rewriter: Callable[[str, str, str, AppConfig], str],
) -> _LlmEpisodeDraft:
    """Perform at most one bounded single-beat retry for failing Hinglish beats."""
    story_titles = {s.id: s.title for s in stories}
    updates: dict[str, object] = {}

    if not cfg.channel.video.skip_intro_card:
        intro_err = check_hinglish_narration(draft.intro_narration)
        if intro_err is not None:
            updates["intro_narration"] = rewriter(
                draft.intro_narration, intro_err, "Channel welcome intro", cfg
            )

    new_stories: list[_LlmStoryScriptDraft] = []
    changed_story = False
    for st in draft.stories:
        new_beats: list[_LlmBeatDraft] = []
        changed_beat = False
        ctx = story_titles.get(st.story_id, st.chapter_title)
        for beat in st.beats:
            err = check_hinglish_narration(beat.narration)
            if err is not None:
                fixed = rewriter(beat.narration, err, ctx, cfg)
                new_beats.append(beat.model_copy(update={"narration": fixed}))
                changed_beat = True
            else:
                new_beats.append(beat)
        if changed_beat:
            new_stories.append(st.model_copy(update={"beats": new_beats}))
            changed_story = True
        else:
            new_stories.append(st)
    if changed_story:
        updates["stories"] = new_stories

    outro_err = check_hinglish_narration(draft.outro_narration)
    if outro_err is not None:
        updates["outro_narration"] = rewriter(
            draft.outro_narration, outro_err, "Episode outro", cfg
        )
    return draft.model_copy(update=updates) if updates else draft


def _script_sha_path(script_path: Path) -> Path:
    """Return sidecar path storing the SHA-256 of the last generated script."""
    return script_path.with_name(f"{script_path.name}.sha256")


def _guard_existing_script(script_path: Path, *, force: bool) -> None:
    """Refuse to overwrite an approved, edited, or pre-existing ``script.json``."""
    if force or not script_path.is_file():
        return
    try:
        existing = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    except ValueError as exc:
        raise FileExistsError(
            f"Refusing to overwrite unparseable existing script {script_path}. "
            "Pass --force to overwrite."
        ) from exc
    if existing.approved:
        raise FileExistsError(
            f"Refusing to overwrite approved script {script_path}. "
            "Pass --force to overwrite."
        )
    sha_path = _script_sha_path(script_path)
    if sha_path.is_file():
        recorded = sha_path.read_text(encoding="utf-8").strip()
        current = hashlib.sha256(script_path.read_bytes()).hexdigest()
        if recorded == current:
            return
    raise FileExistsError(
        f"Refusing to overwrite edited or pre-existing script {script_path}. "
        "Pass --force to overwrite."
    )


def generate_script_and_metadata(
    stories_path: Path,
    cfg: AppConfig,
    output_dir: Optional[Path] = None,
    story_count: Optional[int] = None,
    mode: Optional[Literal["production", "test"]] = None,
    client: Optional[genai.Client] = None,
    draft_generator: Optional[Callable[[str, AppConfig], _LlmEpisodeDraft]] = None,
    beat_rewriter: Optional[Callable[[str, str, str, AppConfig], str]] = None,
    force: bool = False,
) -> tuple[EpisodeScript, EpisodeMetadata, Path, Path]:
    """Generate and persist ``script.json`` and ``metadata.json`` from Stage 1."""
    if not stories_path.is_file():
        raise FileNotFoundError(f"Stage 1 stories file not found: {stories_path}")

    target_dir = output_dir or stories_path.parent
    script_path = target_dir / "script.json"
    _guard_existing_script(script_path, force=force)

    bundle = StoriesBundle.model_validate_json(stories_path.read_text(encoding="utf-8"))
    active_mode = mode or cfg.channel.channel.default_run_mode
    default_count = (
        cfg.channel.channel.test_stories_per_episode
        if active_mode == "test"
        else cfg.channel.channel.stories_per_episode
    )
    target_count = story_count or default_count
    selected = select_stories_for_episode(bundle, target_count)
    if not selected:
        raise ValueError(f"No stories available in {stories_path}")

    prompt = build_scriptwriter_prompt(selected, cfg, mode=active_mode)
    if draft_generator is not None:
        draft = draft_generator(prompt, cfg)
    elif active_mode == "production" and len(selected) > 4:
        draft = _generate_batched_production_draft(selected, cfg, client=client)
    else:
        draft = _call_gemini_structured(prompt, cfg, client=client)
        if active_mode == "production" and _needs_production_expansion(draft, cfg):
            scripting = cfg.channel.scripting
            _min_w, _max_w, words_guide = _beat_pacing_guide(cfg)
            expand_prompt = (
                f"{prompt}\n\n"
                "CRITICAL LENGTH CORRECTION: Your previous draft was only "
                f"{_draft_word_count(draft)} words, which is too short for an "
                "8-10 minute video. Rewrite with EXACTLY "
                f"{scripting.min_beats_per_story}-{scripting.max_beats_per_story} "
                f"beats per story and {words_guide} narration "
                f"(target ~{int(scripting.target_duration_minutes * 180)}-"
                f"{int(scripting.target_duration_minutes * 210)} total words)."
            )
            retry_draft = _call_gemini_structured(expand_prompt, cfg, client=client)
            if _draft_word_count(retry_draft) > _draft_word_count(draft):
                draft = retry_draft

    if cfg.channel.audio.language_mode == "hinglish_audio_en_text":
        active_rewriter = beat_rewriter
        if active_rewriter is None and draft_generator is None:

            def _default_rewriter(txt: str, err: str, ctx: str, c: AppConfig) -> str:
                return _rewrite_hinglish_beat(txt, err, ctx, c, client=client)

            active_rewriter = _default_rewriter
        if active_rewriter is not None:
            draft = _repair_hinglish_draft(
                draft, selected, cfg, rewriter=active_rewriter
            )

    script = assemble_episode_script(draft, selected, bundle.run_date, cfg)
    metadata = build_episode_metadata(draft, script, cfg)

    target_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = target_dir / "metadata.json"

    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    _script_sha_path(script_path).write_text(
        hashlib.sha256(script_path.read_bytes()).hexdigest(), encoding="utf-8"
    )
    metadata_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    return script, metadata, script_path, metadata_path
