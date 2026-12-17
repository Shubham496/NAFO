"""Stage 2: Fact-grounded scriptwriter, pronunciation pass, and metadata builder.

Reads ``output/YYYY-MM-DD/stories.json`` (``StoriesBundle``), generates a
fact-grounded beat-by-beat script via ``google-genai`` structured JSON output
(``gemini-3.5-flash-lite`` default), enforces mandatory ``hi_audio_en_text``
narration and verified source URLs per beat, normalizes TTS text via
``config/pronunciation.json``, and writes ``script.json`` + ``metadata.json``
with ``approved=False`` pending human review.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, PronunciationConfig, load_config
from src.gather import resolve_timezone
from src.schemas import (
    EpisodeScript,
    LanguageMode,
    MotionType,
    ScriptBeat,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
    VisualType,
)

_CARD_BLOCK_RE = re.compile(r"\s+")


class _LlmBeatDraft(BaseModel):
    """Structured beat emitted by Gemini inside a single story block."""

    section: str = Field(
        description="Beat section: 'story' or 'context'.",
    )
    narration: str = Field(
        description="Spoken narration strictly grounded in the source story.",
    )
    on_screen_text: str = Field(
        description="Concise English card/caption headline (<= 14 words).",
    )
    visual_type: VisualType = Field(
        description=(
            "One of: stock_photo, headline_card, chapter_card, "
            "stat_card, quote_card."
        ),
    )
    visual_query: str = Field(
        description=(
            "Descriptive English stock search query (3-6 words, no people "
            "names/celebrities) or concise card title."
        ),
    )
    stat_value: Optional[str] = Field(
        default=None,
        description="Short metric value if visual_type is stat_card (e.g. '25%').",
    )
    stat_label: Optional[str] = Field(
        default=None,
        description="Short English metric label if visual_type is stat_card.",
    )
    stat_note: Optional[str] = Field(
        default=None,
        description="Optional short factual note grounded in the article.",
    )
    motion: MotionType = Field(default="zoom_in")


class _LlmStoryScriptDraft(BaseModel):
    """Structured per-story block linking strictly to an existing story_id."""

    story_id: str = Field(
        description="Exact id of one story from the provided stories list.",
    )
    chapter_title: str = Field(
        description="Concise English chapter title (3-7 words).",
    )
    category: str = Field(
        description="Uppercase English category label (e.g. 'TECH · INDIA').",
    )
    beats: list[_LlmBeatDraft] = Field(
        min_length=2,
        max_length=5,
        description="2 to 5 concise 3-6 second beats for this story.",
    )


class _LlmEpisodeDraft(BaseModel):
    """Top-level structured output returned by Gemini for Stage 2."""

    episode_title: str = Field(
        description="Engaging factual English YouTube title (<= 90 chars).",
    )
    intro_narration: str = Field(
        description="Spoken intro greeting in the configured narration language.",
    )
    intro_on_screen: str = Field(
        description="Short English intro headline card text.",
    )
    stories: list[_LlmStoryScriptDraft] = Field(min_length=1)
    outro_narration: str = Field(
        description="Brief closing narration and channel CTA.",
    )
    outro_on_screen: str = Field(
        description="Short English outro card text.",
    )
    youtube_description: str = Field(
        description="2-3 sentence factual English overview of today's stories.",
    )
    tags: list[str] = Field(min_length=3, max_length=15)


class EpisodeMetadata(BaseModel):
    """Stage 2 YouTube metadata written to ``output/YYYY-MM-DD/metadata.json``."""

    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    chapters: list[dict[str, str]] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    cta: str
    language_mode: LanguageMode = "hi_audio_en_text"
    privacy_status: str = "private"


def normalize_pronunciation(
    text: str,
    pronunciation: PronunciationConfig,
) -> str:
    """Replace acronyms and proper nouns using ``config/pronunciation.json``.

    Uses boundary-aware matching so acronyms like ``AI`` or ``Cr`` are expanded
    without altering substrings inside unrelated words.
    """
    normalized = " ".join(text.split())
    if not normalized or not pronunciation.exact_replacements:
        return normalized

    # Sort longest terms first to prevent partial prefix collisions.
    items = sorted(
        pronunciation.exact_replacements.items(),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
    for term, spoken in items:
        escaped = re.escape(term.strip())
        pattern = re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])")
        normalized = pattern.sub(spoken.strip(), normalized)
    return _CARD_BLOCK_RE.sub(" ", normalized).strip()


def select_stories_for_episode(
    bundle: StoriesBundle,
    count: int,
) -> list[StoryItem]:
    """Select top ``count`` stories, balancing categories before filling."""
    if count <= 0 or not bundle.stories:
        return []
    if len(bundle.stories) <= count:
        return list(bundle.stories)

    selected: list[StoryItem] = []
    seen_ids: set[str] = set()
    seen_categories: set[str] = set()

    # First pass: take highest-ranked representative per category.
    for story in bundle.stories:
        cat = story.category.lower()
        if cat not in seen_categories:
            selected.append(story)
            seen_ids.add(story.id)
            seen_categories.add(cat)
            if len(selected) == count:
                return selected

    # Second pass: fill remaining slots in rank order.
    for story in bundle.stories:
        if story.id not in seen_ids:
            selected.append(story)
            seen_ids.add(story.id)
            if len(selected) == count:
                break
    return selected


def build_scriptwriter_prompt(
    stories: list[StoryItem],
    cfg: AppConfig,
) -> str:
    """Build a strict fact-grounding prompt from selected ``stories.json`` items."""
    channel = cfg.channel.channel
    language_mode = cfg.channel.audio.language_mode
    if language_mode == "hi_audio_en_text":
        narration_rule = (
            "MANDATORY LANGUAGE MODE (hi_audio_en_text): Write `intro_narration`, "
            "every beat's `narration`, and `outro_narration` in clear, natural "
            "Hindi (Devanagari script, conversational broadcast tone suitable "
            "for Gemini TTS voice Puck). Keep `on_screen_text`, `chapter_title`, "
            "`category`, `stat_value`, `stat_label`, `visual_query`, "
            "`episode_title`, `youtube_description`, and `tags` in crisp English."
        )
    else:
        narration_rule = (
            "LANGUAGE MODE (en_audio_en_text): Write spoken narration and all "
            "on-screen text in crisp broadcast English."
        )

    stories_payload = [
        {
            "story_id": story.id,
            "title": story.title,
            "source_name": story.source_name,
            "category": story.category,
            "published_at": story.published_at.isoformat(),
            "summary_text": story.summary_text,
        }
        for story in stories
    ]

    serialized = json.dumps(stories_payload, ensure_ascii=False, indent=2)
    return (
        f"You are the senior news scriptwriter for '{channel.name}' "
        f"(badge: '{channel.brand_badge}', niche: '{channel.niche}').\n"
        f"{narration_rule}\n\n"
        "STRICT RULES:\n"
        "1. Fact-Grounding: Only state facts, numbers, dates, names, and quotes "
        "present in the JSON stories below. Never invent or extrapolate claims.\n"
        "2. Cover EVERY provided `story_id` once in order, using 2-4 concise "
        "beats per story (each beat ~3-6 seconds spoken, 12-22 words).\n"
        "3. Structure each story clearly: What happened -> Key stat/context -> "
        "Why it matters.\n"
        "4. Visual Pacing: Alternate `stock_photo`, `stat_card`, and "
        "`headline_card` beats; `visual_query` must describe generic, "
        "copyright-safe stock photography scenes (no news-site scraping, no "
        "celebrity/gossip mentions, and never write meta-exclusion phrases like "
        "'no celebrity news').\n"
        "5. On `stat_card` beats, provide both `stat_value` and `stat_label`.\n\n"
        f"VERIFIED STORIES INPUT:\n{serialized}"
    )


def _call_gemini_structured(
    prompt: str,
    cfg: AppConfig,
    client: Optional[genai.Client] = None,
) -> _LlmEpisodeDraft:
    """Invoke Gemini structured output with explicit timeout & single retry."""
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

    response = active_client.models.generate_content(
        model=cfg.channel.scripting.model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=_LlmEpisodeDraft,
        ),
    )
    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise ValueError("Gemini scriptwriter returned an empty response")
    return _LlmEpisodeDraft.model_validate_json(raw_text)


def assemble_episode_script(
    draft: _LlmEpisodeDraft,
    stories: list[StoryItem],
    run_date: date,
    cfg: AppConfig,
) -> EpisodeScript:
    """Convert an LLM draft into a validated, source-locked ``EpisodeScript``."""
    story_by_id = {story.id: story for story in stories}
    channel = cfg.channel.channel
    pron = cfg.pronunciation

    used_refs: list[StorySourceRef] = []
    seen_story_ids: set[str] = set()
    beats: list[ScriptBeat] = []

    def _next_beat_id() -> str:
        return f"beat_{len(beats):02d}"

    beats.append(
        ScriptBeat(
            beat_id=_next_beat_id(),
            section="intro",
            chapter_title=f"{channel.brand_badge} Daily Briefing",
            category=channel.niche.upper(),
            narration=draft.intro_narration.strip(),
            tts_text=normalize_pronunciation(draft.intro_narration, pron),
            on_screen_text=draft.intro_on_screen.strip(),
            visual_type="chapter_card",
            visual_query=f"{channel.brand_badge} News And Facts Only",
            on_screen_source=f"{channel.name} | Verified Sources",
            motion="static",
        )
    )

    for story_draft in draft.stories:
        story = story_by_id.get(story_draft.story_id)
        if story is None:
            raise ValueError(
                f"LLM draft referenced unknown story_id {story_draft.story_id!r}"
            )
        if story.id not in seen_story_ids:
            seen_story_ids.add(story.id)
            used_refs.append(
                StorySourceRef(
                    story_id=story.id,
                    title=story.title,
                    source_name=story.source_name,
                    url=story.url,
                )
            )

        for idx, beat_draft in enumerate(story_draft.beats):
            section = (
                "context"
                if beat_draft.section == "context" and idx > 0
                else "story"
            )
            beats.append(
                ScriptBeat(
                    beat_id=_next_beat_id(),
                    story_id=story.id,
                    section=section,
                    chapter_title=story_draft.chapter_title.strip(),
                    category=story_draft.category.strip(),
                    narration=beat_draft.narration.strip(),
                    tts_text=normalize_pronunciation(beat_draft.narration, pron),
                    on_screen_text=beat_draft.on_screen_text.strip(),
                    visual_type=beat_draft.visual_type,
                    visual_query=beat_draft.visual_query.strip(),
                    stat_value=(
                        beat_draft.stat_value.strip()
                        if beat_draft.stat_value
                        else None
                    ),
                    stat_label=(
                        beat_draft.stat_label.strip()
                        if beat_draft.stat_label
                        else None
                    ),
                    stat_note=(
                        beat_draft.stat_note.strip()
                        if beat_draft.stat_note
                        else None
                    ),
                    on_screen_source=f"Source: {story.source_name}",
                    source_url=story.url,
                    motion=beat_draft.motion,
                )
            )

    beats.append(
        ScriptBeat(
            beat_id=_next_beat_id(),
            section="outro",
            chapter_title="Outro & Sources",
            category=channel.brand_badge,
            narration=draft.outro_narration.strip(),
            tts_text=normalize_pronunciation(draft.outro_narration, pron),
            on_screen_text=draft.outro_on_screen.strip(),
            visual_type="chapter_card",
            visual_query=f"{channel.name} Verified Sources",
            on_screen_source="Verified Sources Listed in Description",
            motion="static",
        )
    )

    if not used_refs:
        raise ValueError("Generated script did not cover any verified stories")

    return EpisodeScript(
        run_date=run_date,
        approved=False,
        style_preset=cfg.channel.video.style_preset,
        language_mode=cfg.channel.audio.language_mode,
        voice=cfg.channel.audio.active_voice,
        episode_title=draft.episode_title.strip(),
        stories_used=used_refs,
        beats=beats,
    )


def build_episode_metadata(
    draft: _LlmEpisodeDraft,
    script: EpisodeScript,
    cfg: AppConfig,
) -> EpisodeMetadata:
    """Build YouTube ``metadata.json`` with source credits, chapters, and CTA."""
    channel = cfg.channel.channel
    date_label = script.run_date.strftime("%b %d, %Y")
    base_title = draft.episode_title.strip()
    if channel.brand_badge not in base_title:
        full_title = f"{channel.brand_badge}: {base_title} | {date_label}"
    else:
        full_title = f"{base_title} | {date_label}"
    if len(full_title) > 100:
        full_title = full_title[:97].rstrip() + "..."

    cta = (
        f"Subscribe to {channel.name} for daily verified briefings at "
        f"{channel.publish_time} IST."
    )

    chapters: list[dict[str, str]] = [{"time": "00:00:00", "title": "Intro"}]
    seen_chapters: set[str] = set()
    est_sec = 6
    for beat in script.beats:
        if beat.section in {"story", "context"} and beat.chapter_title:
            if beat.chapter_title not in seen_chapters:
                seen_chapters.add(beat.chapter_title)
                hh, rem = divmod(est_sec, 3600)
                mm, ss = divmod(rem, 60)
                chapters.append(
                    {
                        "time": f"{hh:02d}:{mm:02d}:{ss:02d}",
                        "title": beat.chapter_title,
                    }
                )
            est_sec += 5
    hh, rem = divmod(est_sec, 3600)
    mm, ss = divmod(rem, 60)
    chapters.append({"time": f"{hh:02d}:{mm:02d}:{ss:02d}", "title": "Outro & Sources"})

    hashtags = [
        f"#{channel.brand_badge}",
        "#NewsAndFactsOnly",
        "#DailyBriefing",
        "#VerifiedNews",
    ]
    tags = list(dict.fromkeys(t.strip() for t in draft.tags if t.strip()))

    chapters_block = "\n".join(f"{c['time']} {c['title']}" for c in chapters)
    sources_block = "\n".join(
        f"- {ref.title} (Source: {ref.source_name}): {ref.url}"
        for ref in script.stories_used
    )
    description = (
        f"{draft.youtube_description.strip()}\n\n"
        f"{cta}\n\n"
        f"Chapters:\n{chapters_block}\n\n"
        f"Verified Sources:\n{sources_block}\n\n"
        f"{' '.join(hashtags)}"
    )

    return EpisodeMetadata(
        title=full_title,
        description=description,
        chapters=chapters,
        tags=tags,
        hashtags=hashtags,
        cta=cta,
        language_mode=script.language_mode,
        privacy_status="private",
    )


def generate_script_and_metadata(
    stories_path: Path,
    cfg: AppConfig,
    output_dir: Optional[Path] = None,
    story_count: Optional[int] = None,
    client: Optional[genai.Client] = None,
    draft_generator: Optional[Callable[[str, AppConfig], _LlmEpisodeDraft]] = None,
) -> tuple[EpisodeScript, EpisodeMetadata, Path, Path]:
    """Generate and persist ``script.json`` and ``metadata.json`` from Stage 1."""
    if not stories_path.is_file():
        raise FileNotFoundError(f"Stage 1 stories file not found: {stories_path}")

    bundle = StoriesBundle.model_validate_json(
        stories_path.read_text(encoding="utf-8")
    )
    target_count = story_count or cfg.channel.channel.stories_per_episode
    selected = select_stories_for_episode(bundle, target_count)
    if not selected:
        raise ValueError(f"No stories available in {stories_path}")

    prompt = build_scriptwriter_prompt(selected, cfg)
    if draft_generator is not None:
        draft = draft_generator(prompt, cfg)
    else:
        draft = _call_gemini_structured(prompt, cfg, client=client)

    script = assemble_episode_script(draft, selected, bundle.run_date, cfg)
    metadata = build_episode_metadata(draft, script, cfg)

    target_dir = output_dir or stories_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    script_path = target_dir / "script.json"
    metadata_path = target_dir / "metadata.json"

    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    metadata_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    return script, metadata, script_path, metadata_path


def main() -> None:
    """CLI entrypoint for Stage 2 fact-grounded script & metadata generation."""
    parser = argparse.ArgumentParser(
        description="TubeProject Stage 2: Generate fact-grounded script & metadata"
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
    args = parser.parse_args()

    cfg = load_config()
    tz = resolve_timezone(cfg.channel.channel.timezone)
    run_date = (
        date.fromisoformat(args.date)
        if args.date
        else datetime.now(tz).date()
    )
    episode_dir = cfg.project_root / "output" / run_date.isoformat()
    stories_path = episode_dir / "stories.json"

    script, metadata, script_path, meta_path = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=episode_dir,
        story_count=args.stories,
    )
    print(
        f"Generated script ({len(script.beats)} beats, "
        f"{len(script.stories_used)} stories, approved={script.approved}) "
        f"-> {script_path}"
    )
    print(f"Generated metadata ({metadata.title!r}) -> {meta_path}")


if __name__ == "__main__":
    main()
