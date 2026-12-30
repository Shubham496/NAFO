"""Unit tests for Stage 2 scriptwriter, pronunciation pass, and metadata."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import HttpUrl

from src.config_loader import (
    AppConfig,
    ChannelConfig,
    EnvSettings,
    PronunciationConfig,
    SourcesConfig,
    default_project_root,
    load_channel_config,
)
from src.schemas import EpisodeScript, StoriesBundle, StoryItem
from src.scriptwriter import (
    EpisodeMetadata,
    _LlmBeatDraft,
    _LlmEpisodeDraft,
    _LlmStoryScriptDraft,
    _draft_word_count,
    _needs_production_expansion,
    approve_script,
    assemble_episode_script,
    build_scriptwriter_prompt,
    check_hinglish_narration,
    check_reel_hook_words,
    format_script_review_summary,
    generate_script_and_metadata,
    normalize_pronunciation,
    require_approved_script,
    select_stories_for_episode,
    validate_hinglish_narration,
    verify_script_grounding,
)


def _make_app_config(tmp_path: Path) -> AppConfig:
    root = default_project_root()
    channel_cfg: ChannelConfig = load_channel_config(root / "config" / "channel.yaml")
    sources_cfg = SourcesConfig.model_validate(
        {
            "sources": [
                {
                    "name": "The Hindu",
                    "url": "https://www.thehindu.com/news/national/feeder/default.rss",
                    "category": "india",
                    "trust_tier": 1,
                    "enabled": True,
                }
            ],
            "filtering": {
                "max_age_hours": 24,
                "dedup_similarity_threshold": 0.75,
                "blocked_keywords": ["celebrity"],
            },
        }
    )
    pron_cfg = PronunciationConfig.model_validate(
        {
            "exact_replacements": {
                "RBI": "R B I",
                "AI": "A I",
                "Cr": "crore",
                "GDP": "G D P",
            }
        }
    )
    return AppConfig(
        project_root=tmp_path,
        env=EnvSettings(GEMINI_API_KEY="test-key", _env_file=None),
        channel=channel_cfg,
        sources=sources_cfg,
        pronunciation=pron_cfg,
    )


def _sample_stories() -> list[StoryItem]:
    now = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
    return [
        StoryItem(
            id="st_india_01",
            title="India-EU FTA signed at Brussels summit",
            source_name="The Hindu",
            url="https://example.com/india-eu-fta",
            published_at=now,
            category="india",
            trust_tier=1,
            summary_text=(
                "The trade pact covers 2 billion people and 25% of global GDP."
            ),
        ),
        StoryItem(
            id="st_india_02",
            title="RBI updates UPI settlement limits",
            source_name="Livemint",
            url="https://example.com/rbi-upi",
            published_at=now,
            category="india",
            trust_tier=1,
            summary_text="RBI announced Rs 500 Cr liquidity framework.",
        ),
        StoryItem(
            id="st_tech_01",
            title="US states sue AI labs over safety",
            source_name="BBC Technology",
            url="https://example.com/ai-lawsuit",
            published_at=now,
            category="tech",
            trust_tier=1,
            summary_text="Lawsuit targets AI safety disclosures.",
        ),
    ]


def _sample_llm_draft(story_ids: list[str]) -> _LlmEpisodeDraft:
    return _LlmEpisodeDraft(
        episode_title="India-EU Trade Deal & AI Safety Briefing",
        intro_narration="Namaskar, NAFO mein aapka swagat hai.",
        intro_on_screen="News & Facts Only | Daily Briefing",
        stories=[
            _LlmStoryScriptDraft(
                story_id=story_ids[0],
                chapter_title="India-EU FTA Signed",
                category="INDIA · TRADE",
                beats=[
                    _LlmBeatDraft(
                        section="story",
                        narration=(
                            "India aur European Union ne Brussels mein FTA par "
                            "sign kiya hai."
                        ),
                        on_screen_text="India and EU sign landmark FTA",
                        visual_type="stock_photo",
                        visual_query="cargo shipping port containers",
                        motion="zoom_in",
                    ),
                    _LlmBeatDraft(
                        section="context",
                        narration=("Yeh deal duniya ki 25% GDP ko cover karti hai."),
                        on_screen_text="Covers 25% of global GDP",
                        visual_type="stat_card",
                        visual_query="global trade map",
                        stat_value="25% GDP",
                        stat_label="Global Share Covered",
                        motion="static",
                    ),
                ],
            ),
            _LlmStoryScriptDraft(
                story_id=story_ids[1],
                chapter_title="US States Sue AI Labs",
                category="TECH · POLICY",
                beats=[
                    _LlmBeatDraft(
                        section="story",
                        narration=(
                            "US states ne AI safety ko lekar labs par case "
                            "file kiya hai."
                        ),
                        on_screen_text="US states sue over AI safety",
                        visual_type="headline_card",
                        visual_query="courthouse legal desk",
                        motion="pan_left",
                    ),
                    _LlmBeatDraft(
                        section="context",
                        narration=(
                            "Companies se AI models ke nuksan ki accountability "
                            "maangi gayi hai."
                        ),
                        on_screen_text="Liability sought for AI harms",
                        visual_type="stock_photo",
                        visual_query="server room data center",
                        motion="zoom_out",
                    ),
                ],
            ),
        ],
        outro_narration="Aaj ke liye itna hi. Verified news ke liye NAFO se judein.",
        outro_on_screen="Subscribe to NAFO - NewsAndFactsOnly",
        youtube_description=(
            "Verified daily briefing covering the India-EU FTA and US AI lawsuit."
        ),
        tags=["NAFO", "India EU FTA", "AI Safety", "Daily Briefing"],
    )


def test_normalize_pronunciation_respects_boundaries() -> None:
    """Acronyms expand cleanly without corrupting substrings in other words."""
    pron = PronunciationConfig.model_validate(
        {
            "exact_replacements": {
                "RBI": "R B I",
                "AI": "A I",
                "Cr": "crore",
            }
        }
    )
    text = "RBI and AI rules save 500 Cr while AIR and CRICKET remain unchanged."
    result = normalize_pronunciation(text, pron)
    assert result == (
        "R B I and A I rules save 500 crore while AIR and CRICKET remain unchanged."
    )


def test_hinglish_pronunciation_config_maps_acronyms_units_and_keeps_hindi_words() -> (
    None
):
    """Repo pronunciation.json expands Hinglish acronyms/units safely."""
    pron_path = default_project_root() / "config" / "pronunciation.json"
    pron = PronunciationConfig.model_validate_json(
        pron_path.read_text(encoding="utf-8")
    )
    sentence = (
        "ISRO aur RBI ne Rs 500 Cr ke AI aur EV project par US ke saath "
        "deal sign ki, aur us waqt 28 GW capacity add hui."
    )
    spoken = normalize_pronunciation(sentence, pron)
    assert spoken == (
        "Isro aur R B I ne rupees 500 crore ke A I aur E V project par U S "
        "ke saath deal sign ki, aur us waqt 28 gigawatt capacity add hui."
    )


def test_select_stories_balances_categories_and_prompt_enforces_hindi(
    tmp_path: Path,
) -> None:
    """Story selection diversifies categories; prompt enforces Hindi + facts."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=stories,
    )
    chosen = select_stories_for_episode(bundle, count=2)
    assert [s.id for s in chosen] == ["st_india_01", "st_tech_01"]

    prompt = build_scriptwriter_prompt(chosen, cfg)
    assert "NAFO - NewsAndFactsOnly" in prompt
    assert "hinglish_audio_en_text" in prompt
    assert "ROMAN (Latin) script" in prompt
    assert "FEW-SHOT HINGLISH EXAMPLES" in prompt
    assert "10-18 words (~3-5.5s spoken)" in prompt
    assert "Welcome-Only Intro" in prompt
    assert "st_india_01" in prompt
    assert "st_tech_01" in prompt


def test_generate_script_and_metadata_with_mock_client(tmp_path: Path) -> None:
    """Stage 2 writes unapproved Hindi script.json and source-credited metadata.json."""
    cfg = _make_app_config(tmp_path)
    cfg.channel.video.skip_intro_card = False
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    mock_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text=draft.model_dump_json()
            )
        )
    )

    script, metadata, script_path, meta_path = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        client=mock_client,  # type: ignore[arg-type]
    )

    assert script_path.is_file()
    assert meta_path.is_file()

    loaded_script = EpisodeScript.model_validate_json(
        script_path.read_text(encoding="utf-8")
    )
    loaded_meta = EpisodeMetadata.model_validate(
        json.loads(meta_path.read_text(encoding="utf-8"))
    )

    assert loaded_script.approved is False
    assert loaded_script.language_mode == "hinglish_audio_en_text"
    assert loaded_script.voice == "Puck"
    assert len(loaded_script.stories_used) == 2
    assert len(loaded_script.beats) == 6
    assert loaded_script.beats[0].section == "intro"
    assert loaded_script.beats[0].narration == "Namaskar, NAFO mein aapka swagat hai."
    assert (
        loaded_script.beats[0].caption_text == "Namaskar, NAFO mein aapka swagat hai."
    )
    assert loaded_script.beats[1].caption_text == loaded_script.beats[1].narration
    assert loaded_script.beats[1].on_screen_headline == "India and EU sign landmark FTA"
    assert loaded_script.beats[1].visual_type == "stock_photo"
    assert loaded_script.beats[3].visual_type == "stock_photo"
    assert loaded_script.beats[2].tts_text == (
        "Yeh deal duniya ki 25% G D P ko cover karti hai."
    )
    assert loaded_script.beats[3].tts_text == (
        "US states ne A I safety ko lekar labs par case file kiya hai."
    )
    assert str(loaded_script.beats[1].source_url) == "https://example.com/india-eu-fta"
    assert str(loaded_script.beats[3].source_url) == "https://example.com/ai-lawsuit"

    assert loaded_meta.privacy_status == "private"
    assert loaded_meta.language_mode == "hinglish_audio_en_text"
    assert "NAFO:" in loaded_meta.title
    assert "https://example.com/india-eu-fta" in loaded_meta.description
    assert "https://example.com/ai-lawsuit" in loaded_meta.description
    assert "#NAFO" in loaded_meta.hashtags
    assert len(loaded_meta.chapters) == 4
    assert loaded_meta.chapters[0] == {"time": "00:00:00", "title": "Intro"}

    # Verify topic-preview intro narration is stripped back to welcome-only.
    preview_draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    preview_draft.intro_narration = (
        "Namaskar, aaj ki mukhya khabrein mein hum baat karenge India deal ki."
    )
    sanitized = assemble_episode_script(
        preview_draft, [stories[0], stories[2]], date(2026, 12, 17), cfg
    )
    assert sanitized.beats[0].narration == "Namaskar, NAFO mein aapka swagat hai."


def test_assemble_rejects_unknown_story_id_and_missing_file(tmp_path: Path) -> None:
    """Unknown story_id in LLM output and missing stories.json fail loudly."""
    cfg = _make_app_config(tmp_path)
    stories = [_sample_stories()[0]]
    bad_draft = _sample_llm_draft(["hallucinated_id", "st_india_01"])

    with pytest.raises(ValueError, match="unknown story_id"):
        assemble_episode_script(bad_draft, stories, date(2026, 12, 17), cfg)

    with pytest.raises(FileNotFoundError):
        generate_script_and_metadata(tmp_path / "missing_stories.json", cfg)


def test_approve_script_gate_and_require_approved(tmp_path: Path) -> None:
    """require_approved_script blocks until approve_script sets approved=True."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    _, _, script_path, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
    )

    with pytest.raises(PermissionError, match="not approved yet"):
        require_approved_script(script_path)

    approved = approve_script(script_path, approve=True)
    assert approved.approved is True
    verified = require_approved_script(script_path)
    assert verified.approved is True

    rejected = approve_script(script_path, approve=False)
    assert rejected.approved is False
    with pytest.raises(PermissionError):
        require_approved_script(script_path)


def test_interactive_review_edits_beat_and_renormalizes_tts(tmp_path: Path) -> None:
    """Interactive review supports editing a beat and re-running pronunciation."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    script, _, script_path, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
    )
    summary = format_script_review_summary(script)
    assert "India-EU Trade Deal & AI Safety Briefing" in summary
    assert "[beat_01]" in summary

    inputs = iter(
        [
            "e beat_01",
            "RBI aur GDP par naya deal sign hua hai.",
            "India-EU FTA Covers RBI Talks",
            "",
            "",
            "",
            "a",
        ]
    )
    printed: list[str] = []
    reviewed = approve_script(
        script_path,
        approve=None,
        pronunciation=cfg.pronunciation,
        input_fn=lambda _prompt: next(inputs),
        output_fn=printed.append,
    )
    assert reviewed.approved is True
    assert reviewed.beats[1].narration == "RBI aur GDP par naya deal sign hua hai."
    assert reviewed.beats[1].caption_text == "RBI aur GDP par naya deal sign hua hai."
    assert reviewed.beats[1].tts_text == "R B I aur G D P par naya deal sign hua hai."
    assert reviewed.beats[1].on_screen_text == "India-EU FTA Covers RBI Talks"


def test_verify_script_grounding_flags_meta_exclusion_and_tampered_url(
    tmp_path: Path,
) -> None:
    """Grounding check catches forbidden meta-exclusion copy and URL mismatches."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    script, _, script_path, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
    )

    script.beats[0].on_screen_text = "Verified updates with no celebrity news"
    script.stories_used[0].url = HttpUrl("https://tampered.example.com/fake")
    errors = verify_script_grounding(script, stories_path=stories_path)
    assert len(errors) >= 2

    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="fact-grounding check"):
        approve_script(script_path, approve=True, stories_path=stories_path)


def test_scriptwriter_prompt_supports_production_and_test_duration_modes(
    tmp_path: Path,
) -> None:
    """Production mode targets 8-10 min (4-6 beats); test mode targets 1.2-1.5 min."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()

    prod_prompt = build_scriptwriter_prompt(stories, cfg, mode="production")
    assert "6-8 beats per story" in prod_prompt
    assert "8-10 min target" in prod_prompt
    assert "switch to a different, distinct `visual_query`" in prod_prompt

    test_prompt = build_scriptwriter_prompt(stories, cfg, mode="test")
    assert "2-4 beats per story" in test_prompt
    assert "1.2-1.5 min" in test_prompt


def test_call_gemini_structured_falls_back_on_503_unavailable(
    tmp_path: Path,
) -> None:
    """Transient 503 UNAVAILABLE errors fall back to secondary Gemini models."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "out_fallback"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    seen_models: list[str] = []

    def _fake_generate_content(**kwargs: object) -> object:
        model = str(kwargs["model"])
        seen_models.append(model)
        if len(seen_models) == 1:
            raise RuntimeError("503 UNAVAILABLE: experiencing high demand")
        return SimpleNamespace(text=draft.model_dump_json())

    mock_client = SimpleNamespace(
        models=SimpleNamespace(generate_content=_fake_generate_content)
    )
    script, _, _, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        mode="test",
        client=mock_client,  # type: ignore[arg-type]
    )
    assert len(seen_models) == 2
    assert seen_models[0] == cfg.channel.scripting.model
    assert seen_models[1] != seen_models[0]
    assert len(script.stories_used) == 2


def test_validate_hinglish_narration_rejects_devanagari_and_pure_english() -> None:
    """Hinglish validator accepts Roman Hinglish and rejects Devanagari or English."""
    assert (
        check_hinglish_narration(
            "Aaj RBI ne repo rate ko 6.5 percent par unchanged rakha hai."
        )
        is None
    )
    validate_hinglish_narration(
        "ISRO aur NASA ke beech naye mission par deal sign hui hai.",
        label="beat_01",
    )

    with pytest.raises(ValueError, match="Devanagari"):
        validate_hinglish_narration(
            "आज RBI ने repo rate को स्थिर रखा है।",
            label="beat_02",
        )

    with pytest.raises(ValueError, match="purely English"):
        validate_hinglish_narration(
            "The central bank kept the policy rate unchanged today.",
            label="beat_03",
        )

    with pytest.raises(ValueError, match="empty"):
        validate_hinglish_narration("   ", label="beat_04")


def test_assemble_episode_script_enforces_hinglish_and_allows_explicit_english(
    tmp_path: Path,
) -> None:
    """Stage 2 assembly rejects Devanagari/English beats in Hinglish mode."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    selected = [stories[0], stories[2]]

    devanagari_draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    devanagari_draft.stories[0].beats[0].narration = "भारत ने नया समझौता किया।"
    with pytest.raises(ValueError, match="Devanagari"):
        assemble_episode_script(devanagari_draft, selected, date(2026, 12, 17), cfg)

    english_draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    english_draft.stories[1].beats[
        0
    ].narration = (
        "US states filed a lawsuit over artificial intelligence safety disclosures."
    )
    with pytest.raises(ValueError, match="purely English"):
        assemble_episode_script(english_draft, selected, date(2026, 12, 17), cfg)

    # Explicit en_audio_en_text mode allows English narration.
    cfg_en = cfg.model_copy(deep=True)
    cfg_en.channel.audio.language_mode = "en_audio_en_text"
    english_draft.intro_narration = "Welcome to NAFO."
    english_draft.stories[0].beats[
        0
    ].narration = "India and the European Union signed a trade deal in Brussels."
    english_draft.stories[0].beats[
        1
    ].narration = "The agreement covers 25% of global GDP."
    english_draft.stories[1].beats[
        1
    ].narration = "The lawsuit seeks accountability for AI model harms."
    english_draft.outro_narration = "Thanks for watching NAFO."
    en_script = assemble_episode_script(
        english_draft, selected, date(2026, 12, 17), cfg_en
    )
    assert en_script.language_mode == "en_audio_en_text"
    assert en_script.beats[1].caption_text == en_script.beats[1].narration


def test_production_duration_target_and_expansion_check(tmp_path: Path) -> None:
    """Production defaults target 8-10 min across 10 stories per episode."""
    cfg = _make_app_config(tmp_path)
    assert cfg.channel.channel.stories_per_episode == 10
    assert cfg.channel.scripting.min_beats_per_story == 6
    assert cfg.channel.scripting.max_beats_per_story == 8

    prompt = build_scriptwriter_prompt(_sample_stories(), cfg, mode="production")
    assert "6-8 beats per story" in prompt
    assert "10-18 words (~3-5.5s spoken)" in prompt
    assert "18-26 words" not in prompt

    short_draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    assert _draft_word_count(short_draft) < 200
    assert _needs_production_expansion(short_draft, cfg) is True


def test_reel_hook_and_standalone_arc_rules_in_prompt(tmp_path: Path) -> None:
    """Prompt enforces <=10-word consequence-first hook and 5-part Reel arc."""
    cfg = _make_app_config(tmp_path)
    prompt = build_scriptwriter_prompt(_sample_stories(), cfg, mode="production")

    assert "consequence or question, at most 10 words" in prompt
    assert "What happened -> Why it matters -> Takeaway -> Source" in prompt
    assert "25-40s" in prompt
    assert "vary transitions" in prompt

    assert check_reel_hook_words("RBI keeps repo rate steady at 6.5%") is None
    assert check_reel_hook_words("") is not None
    assert (
        check_reel_hook_words(
            "This opening headline is way too long for a crisp mobile reel hook"
        )
        is not None
    )


def test_cold_open_non_numeric_stat_downgrade_and_batching(tmp_path: Path) -> None:
    """Cold open omits intro, vague stats downgrade, and prod scripts batch cleanly."""
    from src.scriptwriter import (
        _generate_batched_production_draft,
        is_numeric_stat_value,
    )

    assert is_numeric_stat_value("22 GW") is True
    assert is_numeric_stat_value("$105 Billion") is True
    assert is_numeric_stat_value("High Endurance") is False
    assert is_numeric_stat_value(None) is False

    cfg = _make_app_config(tmp_path)
    assert cfg.channel.video.skip_intro_card is True

    stories = _sample_stories()
    selected = [stories[0], stories[2]]
    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    draft.stories[0].beats[1].visual_type = "stat_card"
    draft.stories[0].beats[1].stat_value = "High Endurance"
    draft.stories[0].beats[1].stat_label = "Key Capability"

    script = assemble_episode_script(draft, selected, date(2026, 12, 26), cfg)
    assert script.beats[0].section == "story"
    assert all(b.section != "intro" for b in script.beats)
    assert script.beats[-1].section == "outro"
    assert script.beats[1].visual_type == "headline_card"
    assert script.beats[1].stat_value is None

    # Verify batching calls Gemini in chunks of 3 stories and merges results.
    now = datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc)
    six_stories = [
        StoryItem(
            id=f"story_{i:02d}",
            title=f"Story {i}",
            source_name="The Hindu",
            url=HttpUrl(f"https://example.com/s{i}"),
            published_at=now,
            category="india",
            trust_tier=1,
            summary_text=f"Verified facts for story {i}.",
        )
        for i in range(6)
    ]
    call_count = 0

    def _batch_client(**kwargs: object) -> object:
        nonlocal call_count
        prompt = str(kwargs["contents"])
        start = call_count * 3
        call_count += 1
        ids = [f"story_{i:02d}" for i in range(start, start + 3)]
        assert all(sid in prompt for sid in ids)
        batch_draft = _sample_llm_draft(ids[:2])
        batch_draft.stories.append(
            batch_draft.stories[0].model_copy(update={"story_id": ids[2]})
        )
        return SimpleNamespace(text=batch_draft.model_dump_json())

    mock_client = SimpleNamespace(
        models=SimpleNamespace(generate_content=_batch_client)
    )
    merged = _generate_batched_production_draft(
        six_stories, cfg, client=mock_client  # type: ignore[arg-type]
    )
    assert call_count == 2
    assert [s.story_id for s in merged.stories] == [f"story_{i:02d}" for i in range(6)]


def test_english_text_and_bounded_single_beat_hinglish_retry(
    tmp_path: Path,
) -> None:
    """english_text passes through and a single bad beat retries once cleanly."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    selected = [stories[0], stories[2]]
    stories_path = tmp_path / "stories.json"
    stories_path.write_text(
        StoriesBundle(
            run_date=date(2026, 12, 27),
            cutoff_utc=datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc),
            stories=selected,
        ).model_dump_json(),
        encoding="utf-8",
    )

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    draft.stories[0].beats[0].narration = "This opening hook is purely English."
    draft.stories[0].beats[0].english_text = "India expands port capacity by 25%."
    draft.stories[0].beats[1].narration = "आज बंदरगाह क्षमता में वृद्धि हुई।"
    draft.stories[0].beats[1].english_text = "Cargo throughput rises across ports."

    retry_calls: list[str] = []

    def _rewriter(bad_text: str, _err: str, _ctx: str, _cfg: AppConfig) -> str:
        retry_calls.append(bad_text)
        return "Aaj India ne port capacity 25 percent badha di hai."

    script, _meta, _sp, _mp = generate_script_and_metadata(
        stories_path,
        cfg,
        output_dir=tmp_path,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
        beat_rewriter=_rewriter,
    )
    assert len(retry_calls) == 2
    assert script.beats[0].english_text == "India expands port capacity by 25%."
    assert script.beats[1].english_text == "Cargo throughput rises across ports."
    assert "badha di hai" in script.beats[0].narration

    # If the single bounded retry still returns invalid English, fail loudly.
    with pytest.raises(ValueError, match="purely English"):
        generate_script_and_metadata(
            stories_path,
            cfg,
            output_dir=tmp_path,
            story_count=2,
            draft_generator=lambda _p, _c: draft,
            beat_rewriter=lambda _t, _e, _x, _c: "Still purely English output.",
        )


def test_hinglish_beat_rewrite_falls_back_on_503_and_timeout(tmp_path: Path) -> None:
    """Single-beat Hinglish rewrite falls back across models on 503/timeout."""
    import httpx

    from src.scriptwriter.generation import (
        _is_transient_gemini_error,
        _rewrite_hinglish_beat,
    )

    assert _is_transient_gemini_error(httpx.ReadTimeout("timed out")) is True
    cfg = _make_app_config(tmp_path)
    cfg.channel.scripting.fallback_models = ["gemini-fallback-test"]
    called_models: list[str] = []

    def _flaky_generate(**kwargs: object) -> object:
        model = str(kwargs["model"])
        called_models.append(model)
        if len(called_models) == 1:
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return SimpleNamespace(
            text='{"narration": "Aaj sarkar ne naya faisla liya hai."}'
        )

    fake_client = SimpleNamespace(
        models=SimpleNamespace(generate_content=_flaky_generate)
    )
    out = _rewrite_hinglish_beat(
        "Government announced a new policy today.",
        "purely English",
        "Policy story",
        cfg,
        client=fake_client,  # type: ignore[arg-type]
    )
    assert called_models == [cfg.channel.scripting.model, "gemini-fallback-test"]
    assert "faisla liya hai" in out


def test_interactive_review_f35_clears_stale_english_and_updates_stats(
    tmp_path: Path,
) -> None:
    """Editing narration clears stale english_text and updates mirrored stat fields."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    draft.stories[0].beats[1].english_text = "Covers 25% of global GDP."
    draft.stories[0].beats[1].stat_note = "Old estimate"
    draft.stories[0].beats[0].english_text = "Old English summary."
    _, _, script_path, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
    )

    # First edit: stat_card beat (beat_01 on cold open) narration changed;
    # Enter clears stale english_text; stat_value/stat_label updated on beat & card;
    # '-' clears stat_note.
    # Second edit: stock_photo beat (beat_00) narration & english_text both updated.
    inputs = iter(
        [
            "e beat_01",
            "Yeh deal duniya ki 30% GDP ko cover karti hai.",
            "",
            "",
            "30% GDP",
            "Updated Global Share",
            "-",
            "e beat_00",
            "India aur EU ne Brussels mein naya pact sign kiya hai.",
            "",
            "India and EU sign updated pact in Brussels.",
            "a",
        ]
    )
    printed: list[str] = []
    reviewed = approve_script(
        script_path,
        approve=None,
        pronunciation=cfg.pronunciation,
        input_fn=lambda _prompt: next(inputs),
        output_fn=printed.append,
    )
    stat_beat = next(b for b in reviewed.beats if b.beat_id == "beat_01")
    assert stat_beat.english_text is None
    assert stat_beat.stat_value == "30% GDP"
    assert stat_beat.stat_label == "Updated Global Share"
    assert stat_beat.stat_note is None
    assert stat_beat.card is not None
    assert stat_beat.card.stat_value == "30% GDP"
    assert stat_beat.card.stat_label == "Updated Global Share"
    assert stat_beat.card.stat_note is None
    assert any("Cleared stale english_text" in line for line in printed)

    first_beat = next(b for b in reviewed.beats if b.beat_id == "beat_00")
    assert first_beat.english_text == "India and EU sign updated pact in Brussels."


def test_interactive_review_f36_and_f37_hinglish_and_unsaved_quit(
    tmp_path: Path,
) -> None:
    """Reject Devanagari/English inline edits and confirm before quitting unsaved."""
    cfg = _make_app_config(tmp_path)
    stories = _sample_stories()
    bundle = StoriesBundle(
        run_date=date(2026, 12, 17),
        cutoff_utc=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
        stories=[stories[0], stories[2]],
    )
    ep_dir = tmp_path / "output" / "2026-12-17"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    draft = _sample_llm_draft(["st_india_01", "st_tech_01"])
    _, _, script_path, _ = generate_script_and_metadata(
        stories_path=stories_path,
        cfg=cfg,
        output_dir=ep_dir,
        story_count=2,
        draft_generator=lambda _p, _c: draft,
    )

    inputs = iter(
        [
            "e beat_00",
            "भारत और EU ने नई डील साइन की है।",  # Devanagari -> re-prompted
            "India signed a trade pact today.",  # pure English -> re-prompted
            "India aur EU ne trade pact par baat ki hai.",  # valid Hinglish
            "",
            "q",  # prompts because unsaved edits exist
            "n",  # cancel quit
            "q",  # prompt again
            "y",  # confirm discard & quit
        ]
    )
    printed: list[str] = []
    reviewed = approve_script(
        script_path,
        approve=None,
        pronunciation=cfg.pronunciation,
        input_fn=lambda _prompt: next(inputs),
        output_fn=printed.append,
    )
    assert any("Devanagari" in line for line in printed)
    assert any("purely English" in line for line in printed)
    assert any("Quit cancelled" in line for line in printed)
    assert reviewed.approved is False
    # Disk file stays unchanged because edits were discarded on quit.
    disk_script = EpisodeScript.model_validate_json(
        script_path.read_text(encoding="utf-8")
    )
    assert disk_script.approved is False
    assert disk_script.beats[0].narration != (
        "India aur EU ne trade pact par baat ki hai."
    )
