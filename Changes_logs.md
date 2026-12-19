# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 37] - 2026-12-19 (Per-Stage Manifests for Parallel Stages 3 & 4 and Stage 3 Contract Docs — T-C1 & T-A3)
- **Feature Added / Modified**:
  - Added `VisualsManifest` (`visuals/visuals.json`) in [`src/schemas.py`](src/schemas.py) and isolated Stages 3 and 4 so [`src/tts.py`](src/tts.py) (`generate_tts_for_episode` -> `(timings_report, timings_path)`) writes only `audio/timings.json` and [`src/visuals.py`](src/visuals.py) (`resolve_visuals_for_episode` -> `(assets, visuals_manifest, visuals_path)`) writes only `visuals/visuals.json`, with neither stage touching `manifest.json` or the other's artifact (**T-C1**).
  - Added `merge_stage_manifests` in [`src/assembler.py`](src/assembler.py) (called by `assemble_episode`) to merge `audio/timings.json` + `visuals/visuals.json` into `output/YYYY-MM-DD/manifest.json` regardless of Stage 3/4 execution order, with legacy read-compat fallback for pre-T-C1 `manifest.json`-only directories, and updated [`src/pipeline.py`](src/pipeline.py) (`_run_tts`, `_run_visuals`, `_run_render`) and [`GUIDE.md`](GUIDE.md).
  - Documented the Stage 3 batched/per-story synthesis, `O(K * M)` DP silence-split tolerances (`hop_ms=20`, `min_segment_sec=0.5`, segment count mismatch fallbacks), `trim_pcm_silence`, `audio/narration_full.wav`, `audio/timings.json`, and `visuals/visuals.json` schemas in [`docs/architecture.md`](docs/architecture.md) (**T-A3**).
  - Updated [`tests/test_tts.py`](tests/test_tts.py), [`tests/test_visuals.py`](tests/test_visuals.py), and [`tests/test_pipeline.py`](tests/test_pipeline.py) and added `test_stage3_and_stage4_order_independent_and_isolated` in [`tests/test_assembler.py`](tests/test_assembler.py) (`77` total tests passing; `flake8` and `black --check` on modified files clean).
  - Checked off **T-C1** and **T-A3** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`TASK_structure_and_hinglish_fixes.md`](TASK_structure_and_hinglish_fixes.md), and archived `[Entry 22]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/schemas.py`, `src/tts.py`, `src/visuals.py`, `src/assembler.py`, `src/pipeline.py`, `docs/architecture.md`, `GUIDE.md`, `tests/test_tts.py`, `tests/test_visuals.py`, `tests/test_pipeline.py`, `tests/test_assembler.py`, `docs/ROADMAP.md`, `TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 3 writes `audio/timings.json`, Stage 4 writes `visuals/visuals.json`, and Stage 5 merges both into `manifest.json` (while preserving legacy `manifest.json` read compatibility).
- **Bugs Fixed**: Eliminated Stage 3/Stage 4 race condition on shared `manifest.json`.
- **Breaking Changes**: `generate_tts_for_episode` now returns `(TtsTimingsReport, Path)` and `resolve_visuals_for_episode` returns `(list[VisualAsset], VisualsManifest, Path)`.

---

## [Entry 36] - 2026-12-19 (Stage 2 Scriptwriter Roman-Script Hinglish Prompt, Validator & Caption Sync — T-B2)
- **Feature Added / Modified**:
  - Updated [`src/scriptwriter.py`](src/scriptwriter.py) (`build_scriptwriter_prompt`, `_LlmBeatDraft`, `_LlmEpisodeDraft`, `_INTRO_PREVIEW_RE`, `_sanitize_intro_welcome`, `_apply_beat_edit`) so `hinglish_audio_en_text` generates natural Roman-script Hinglish narration (`10-18 words`, ~3–6s per beat) with 3 few-shot Hinglish examples while keeping numbers, names, organizations, technical terms, and all on-screen fields (`on_screen_text`, `chapter_title`, `category`, `stat_value`, `stat_label`, `visual_query`, `on_screen_source`) in crisp English and setting `caption_text` to the Hinglish narration (including during interactive review edits).
  - Added `check_hinglish_narration` and `validate_hinglish_narration` in [`src/scriptwriter.py`](src/scriptwriter.py) and enforced them in `assemble_episode_script` when `language_mode == "hinglish_audio_en_text"`, rejecting Devanagari characters (`[\u0900-\u097F]`), empty narration, or purely English narration lacking common Hindi function words (`hai`, `ke`, `ki`, `ka`, `ne`, `par`, `aur`, `se`, `mein`, etc.), while still allowing English narration under explicit `en_audio_en_text`.
  - Updated existing mock drafts/assertions in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) to Hinglish and added `test_validate_hinglish_narration_rejects_devanagari_and_pure_english` and `test_assemble_episode_script_enforces_hinglish_and_allows_explicit_english` (`76` total tests passing; `flake8` and `black --check` on modified files clean).
  - Checked off **T-B2** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`TASK_structure_and_hinglish_fixes.md`](TASK_structure_and_hinglish_fixes.md), and archived `[Entry 21]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 2 `assemble_episode_script` rejects Devanagari or purely English narration when `language_mode == "hinglish_audio_en_text"`.
- **Bugs Fixed**: Synced `caption_text` with edited `narration` inside `_apply_beat_edit` and added Hinglish topic-preview phrases to `_INTRO_PREVIEW_RE`.
- **Breaking Changes**: None.

---

## [Entry 35] - 2026-12-19 (Schema v2: Discriminated Visual Spec, Caption/Headline Split & Context-Window Rule — T-C2 & T-C3)
- **Feature Added / Modified**:
  - Split polymorphic `visual_query` into explicit `stock_query` and `card` (`CardSpec`) validated by `BeatVisualSpec` (`StockPhotoVisual | BrandedCardVisual`, Pydantic discriminated union on `visual_type`) in [`src/schemas.py`](src/schemas.py) (`ScriptBeat`) with backward-compatible `_upgrade_legacy_beat` loader and `visual_query` / `on_screen_text` accessors (**T-C2**).
  - Added `caption_text`, `on_screen_headline`, `schema_version=2` across [`src/schemas.py`](src/schemas.py) (`StoriesBundle`, `EpisodeScript`, `EpisodeManifest`), [`src/scriptwriter.py`](src/scriptwriter.py) (`EpisodeMetadata`, `assemble_episode_script`), and [`src/tts.py`](src/tts.py) (`TtsTimingsReport`), added `voice_style_prompt`, and documented `metadata.json` + clarified `voice_id` vs `voice_style_prompt` in [`docs/architecture.md`](docs/architecture.md) (**T-C3**).
  - Added the proactive 60–70% context-window alert rule to [`AGENTS.md`](AGENTS.md) (`TL;DR #8` & `Golden Rule #20`).
  - Added `test_v2_discriminated_visuals_schema_version_and_legacy_loader` in [`tests/test_config_and_schemas.py`](tests/test_config_and_schemas.py) (74 total tests passing; `flake8` and `black` clean).
  - Checked off **T-C2** and **T-C3** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`TASK_structure_and_hinglish_fixes.md`](TASK_structure_and_hinglish_fixes.md), and archived `[Entry 20]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `AGENTS.md`, `src/schemas.py`, `src/scriptwriter.py`, `src/tts.py`, `docs/architecture.md`, `tests/test_config_and_schemas.py`, `docs/ROADMAP.md`, `TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Episode JSON contracts default to `schema_version=2` with explicit `stock_query`/`card`, `caption_text`, `on_screen_headline`, and `voice_style_prompt` while remaining legacy-compatible with v1 JSONs.
- **Bugs Fixed**: None.
- **Breaking Changes**: None (legacy v1 shapes upgrade via `ScriptBeat._upgrade_legacy_beat`).

---

## [Entry 34] - 2026-12-19 (Hinglish Language Mode Default, Legacy Alias & Pronunciation Map — T-B1 & T-B3)
- **Feature Added / Modified**:
  - Implemented `NormalizedLanguageMode` (`normalize_language_mode`) in [`src/schemas.py`](src/schemas.py) making `hinglish_audio_en_text` the default across [`config/channel.yaml`](config/channel.yaml), [`src/config_loader.py`](src/config_loader.py), [`src/schemas.py`](src/schemas.py), [`src/tts.py`](src/tts.py), [`src/scriptwriter.py`](src/scriptwriter.py), [`src/assembler.py`](src/assembler.py), [`src/qa.py`](src/qa.py), [`src/uploader.py`](src/uploader.py), and [`AGENTS.md`](AGENTS.md), while keeping `hi_audio_en_text` as a deprecated alias that maps to `hinglish_audio_en_text` with a logged + `DeprecationWarning` alert (**T-B1**).
  - Extended [`config/pronunciation.json`](config/pronunciation.json) (`exact_replacements`) with Hinglish-friendly expansions for acronyms (`ISRO`, `IPO`, `GST`, `EV`, `EVs`, `IT`, `US`, `UK`, `EU`, `UN`, `NDA`, `MLA`, `MLAs`, `CEO`, `CFO`, `GPU`, `LLM`, `5G`, `6G`), units/currency (`GW`, `MW`, `kW`, `km`, `Rs`, `INR`), and tech names (`OpenAI`, `GitHub`) while keeping lowercase Hindi words untouched (**T-B3**).
  - Added tests across [`tests/test_config_loader.py`](tests/test_config_loader.py), [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py), [`tests/test_config_and_schemas.py`](tests/test_config_and_schemas.py), and [`tests/test_tts.py`](tests/test_tts.py) (73 total tests passing; `flake8` and `black --check` clean).
  - Checked off **T-B1** and **T-B3** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`TASK_structure_and_hinglish_fixes.md`](TASK_structure_and_hinglish_fixes.md), and archived `[Entry 19]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `AGENTS.md`, `config/channel.yaml`, `config/pronunciation.json`, `src/schemas.py`, `src/config_loader.py`, `src/tts.py`, `src/scriptwriter.py`, `src/qa.py`, `src/assembler.py`, `src/uploader.py`, `tests/test_config_and_schemas.py`, `tests/test_config_loader.py`, `tests/test_scriptwriter.py`, `tests/test_tts.py`, `docs/ROADMAP.md`, `TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Default `language_mode` is now `hinglish_audio_en_text` (`hi_audio_en_text` remains accepted as a deprecated alias).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 33] - 2026-12-19 (Per-Story Reels/Shorts & 4:5 Instagram Carousel Exporter — Tasks 7.3 & 7.4, Phase 7 Complete)
- **Feature Added / Modified**:
  - Implemented [`src/social_export.py`](src/social_export.py) (`export_episode_social`, `export_story_short`, `export_story_carousel`, `extract_story_groups`, `StoryShortExport`, `StoryPostExport`, `SocialExportReport`, and `python -m src.social_export` CLI) reusing existing `audio/beat_*.wav` (`0` extra Gemini TTS calls) and resolved `manifest.json` visuals.
  - **Per-story Reels / YouTube Shorts (`Task 7.3`)**: exports `output/YYYY-MM-DD/social/shorts/<idx>_<story_id>/final.mp4` (`1080x1920`, `mews_9x16`, capped `<= 59s` for the 60s Shorts limit), re-rendering `local_card` beats natively at `1080x1920` and writing `captions.srt` + `caption.txt`.
  - **Per-story Instagram Carousel Posts (`Task 7.4`)**: exports `output/YYYY-MM-DD/social/posts/<idx>_<story_id>/slide_*.png` (`1080x1350` 4:5 cover headline slide + beat/stat slides + branded verified-source slide + `caption.txt`) and writes `social/social_export.json`.
  - Wired `"social"` stage and `--social` hook into [`src/pipeline.py`](src/pipeline.py) (`_run_social`, `PipelineStageRunners.social_fn`).
  - Added tests across [`tests/test_social_export.py`](tests/test_social_export.py) and [`tests/test_pipeline.py`](tests/test_pipeline.py) (72 total tests passing; `flake8` and `black --check` clean).
  - Checked off **Tasks 7.3 & 7.4** (completing Phase 7) in [`docs/ROADMAP.md`](docs/ROADMAP.md), synced [`GUIDE.md`](GUIDE.md), and archived `[Entry 18]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/social_export.py`, `src/pipeline.py`, `tests/test_social_export.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 6 adds `social` stage / `--social` writing `output/YYYY-MM-DD/social/social_export.json`, `shorts/`, and `posts/`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 32] - 2026-12-19 (Trending India Twitter/X & Google Trends Priority Gathering — Task 7.2)
- **Feature Added / Modified**:
  - Added `TrendSource` and `TrendsConfig` to [`src/config_loader.py`](src/config_loader.py) (`SourcesConfig.trends`, `enabled_trend_sources`) and configured `Twitter/X Trends - India` (`trends24.in/india/`) and `Google Trends - India` (`trends.google.com/trending/rss?geo=IN`) plus expanded celebrity/gossip `blocked_keywords` in [`config/sources.yaml`](config/sources.yaml).
  - Added optional `trending_topic`, `trending_region`, and `trend_rank` fields to `StoryItem` in [`src/schemas.py`](src/schemas.py).
  - Implemented `TrendingTopic`, `fetch_trending_topics`, `_parse_trends24_html`, `_parse_google_trends_rss`, `_match_trend_to_story`, and `_fetch_trend_news_items` in [`src/gather.py`](src/gather.py) to fetch public Indian trends, silently drop celebrity/gossip topics, cross-match curated RSS stories, resolve fact-grounded 24h news articles for uncovered clean Indian trends, and apply an Indian priority boost (`+6.0` for `IN` vs `+3.0` global) in `cluster_and_rank_stories`.
  - Added unit test `test_gather_news_prioritizes_clean_indian_trends_and_drops_gossip` in [`tests/test_gather.py`](tests/test_gather.py) (69 total tests passing; `flake8` and `black --check` clean).
  - Checked off **Task 7.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 17]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/schemas.py`, `src/config_loader.py`, `config/sources.yaml`, `src/gather.py`, `tests/test_gather.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `StoryItem` adds optional `trending_topic`, `trending_region`, and `trend_rank` fields; `SourcesConfig` adds optional `trends` configuration.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 31] - 2026-12-19 (Per-Beat TTS Audio Cache & Script Reuse on Video Regeneration — Task 7.1)
- **Feature Added / Modified**:
  - Added Phase 7 (**Tasks 7.1–7.4**) to [`docs/ROADMAP.md`](docs/ROADMAP.md) covering TTS audio reuse, trending India topic gathering, per-story Reels/Shorts export, and per-story Instagram carousel generation.
  - Added per-beat SHA-256 TTS fingerprint caching (`audio/tts_cache.json` via `_beat_tts_fingerprint`, `_load_tts_cache`, `_save_tts_cache`, `_try_reuse_cached_beat`) and `force: bool = False` (`--force` CLI flag) in [`src/tts.py`](src/tts.py) (`generate_tts_for_episode`), saving cache progress after every batch so unchanged beats reuse existing `Puck` WAVs (`0` extra TTS calls) and only edited or missing beats are synthesized.
  - Added `reuse_script` (`--reuse-script`) and `force_tts` (`--force-tts`) options to [`src/pipeline.py`](src/pipeline.py) (`run_pipeline`, `_run_tts`) so video-only regenerations skip `gather`/`script` when `script.json` exists, honor the human approval gate, and reuse cached TTS audio.
  - Added unit tests `test_generate_tts_reuses_cached_beats_and_resynthesizes_only_edits` in [`tests/test_tts.py`](tests/test_tts.py) and `test_pipeline_reuse_script_skips_gather_and_forwards_force_tts` in [`tests/test_pipeline.py`](tests/test_pipeline.py) (68 total tests passing; `flake8` and `black --check` clean).
  - Checked off **Task 7.1** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 16]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/tts.py`, `src/pipeline.py`, `tests/test_tts.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 3 writes `output/YYYY-MM-DD/audio/tts_cache.json` alongside `timings.json`; `pipeline.py` supports `--reuse-script` and `--force-tts`.
- **Bugs Fixed**: Prevented redundant Gemini TTS (`Puck`) quota consumption when regenerating visuals/video for an unchanged script or retrying after partial batch synthesis.
- **Breaking Changes**: None.

---

## [Entry 30] - 2026-12-19 (Documentation Consistency & Invariant Consolidation — T-A1 & T-A2)
- **Feature Added / Modified**:
  - Reconciled project status across documentation (**T-A1**): verified real repository state (`15` modules + `__init__.py` in `src/`, `14` test files in `tests/`, `66` passing `pytest` tests, Phases 0–6 checked `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md)), made [`docs/ROADMAP.md`](docs/ROADMAP.md) the single canonical phase/task status source, replaced stale status claims in [`GUIDE.md`](GUIDE.md) and [`README.md`](README.md) with pointers to `docs/ROADMAP.md`, and removed stale `"to be implemented"` comments in [`GUIDE.md`](GUIDE.md).
  - Consolidated system invariants and renamed operating guide (**T-A2**): renamed `agent.md` -> [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) via `git mv` (keeping commands, verified technical patterns, and session-start protocol), kept the full language-mode and system invariants strictly in [`AGENTS.md`](AGENTS.md) while linking to it from [`GUIDE.md`](GUIDE.md), [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), [`docs/architecture.md`](docs/architecture.md), [`README.md`](README.md), [`docs/README.md`](docs/README.md), and workspace skills, and added the `T-A1..T-G1` migration checklist to [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Archived `[Entry 15]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) to preserve the 15-entry rolling window.
- **Files Affected**: `AGENTS.md`, `GUIDE.md`, `README.md`, `docs/CURRENT_STATE.md` (renamed from `agent.md`), `docs/architecture.md`, `docs/README.md`, `docs/ROADMAP.md`, `.agents/skills/daily-news-runbook/SKILL.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation-only slice).
- **Bugs Fixed**: Eliminated conflicting Phase 1 vs. Phase 6 status claims and dead/duplicated invariant copies across docs.
- **Breaking Changes**: `agent.md` moved to `docs/CURRENT_STATE.md`.

---

## [Entry 29] - 2026-12-18 (Scriptwriter Transient 503/429 Model Fallback & `2026-12-18` Production Episode Render)
- **Feature Added / Modified**:
  - Added `_DEFAULT_SCRIPT_FALLBACK_MODELS` and `_is_transient_gemini_error` in [`src/scriptwriter.py`](src/scriptwriter.py) (`_call_gemini_structured`) so transient `429`/`503` high-demand errors automatically fall back across `("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite")`.
  - Added unit test `test_call_gemini_structured_falls_back_on_503_unavailable` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (66 total tests passing; `flake8` clean), and archived `[Entry 14]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
  - Produced the `2026-12-18` production episode under `output/2026-12-18/`: gathered `144` stories (`stories.json`), generated `35` beats across `10` stories (`script.json`, `hi_audio_en_text`, `Puck`, `0` grounding errors), rendered `final.mp4` (`236.60s`, `1920x1080`, `h264_amf`, `76.30 MB`), `captions.srt` (`36` cues), and `thumbnail.png` (`1280x720`), and passed automated pre-publish QA (`qa_report.json`: `-15.2 LUFS`, `-0.7 dBFS`, pending `approved=True` human sign-off).
- **Files Affected**: `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Prevented `gemini-3.5-flash-lite` `503 UNAVAILABLE` high-demand spikes from aborting Stage 2 script generation.
- **Breaking Changes**: None.

---

## [Entry 28] - 2026-12-18 (8–10 Min Production vs 1.2–1.5 Min Test Profiles, Story Image Switching & Relevant Reuse)
- **Feature Added / Modified**:
  - Updated [`config/channel.yaml`](config/channel.yaml) and [`src/config_loader.py`](src/config_loader.py) (`ChannelMetaConfig`, `ScriptingConfig`, `VisualsConfig`) with dedicated duration profiles: **production** default (`stories_per_episode: 10`, `4–6` beats/story, `target_duration_minutes: 9.0` for ~8–10 min runs) and **test** (`test_stories_per_episode: 4`, `2–4` beats/story, `test_target_duration_minutes: 1.35` for ~1.2–1.5 min test runs), plus `reuse_cooldown_days: 0` and `min_local_pool_size: 3` so relevant local photos can be reused across episodes.
  - Updated [`src/scriptwriter.py`](src/scriptwriter.py) (`build_scriptwriter_prompt`, `generate_script_and_metadata`, `_call_gemini_structured` 60s timeout, and `--mode production|test` CLI) and [`src/pipeline.py`](src/pipeline.py) (`--mode production|test`, defaulting CLI `gather` to `--full-text` in production) to enforce distinct per-beat `visual_query` angles inside longer stories.
  - Updated [`src/visuals.py`](src/visuals.py) (`resolve_stock_image_for_beat`, `resolve_visuals_for_episode`) with per-story `story_used_ids` tracking so longer stories always switch to a different photo across beats while allowing relevant local stock reuse across different stories/episodes when remote or episode-unique pools run dry.
  - Added regression tests in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py), [`tests/test_visuals.py`](tests/test_visuals.py), and [`tests/test_pipeline.py`](tests/test_pipeline.py) (65 total tests passing; `flake8` clean), and archived `[Entry 13]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/scriptwriter.py`, `src/visuals.py`, `src/pipeline.py`, `tests/test_scriptwriter.py`, `tests/test_visuals.py`, `tests/test_pipeline.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Default episode sizing is now `production` (`8–10 min`, 10 stories × 4–6 beats); pass `--mode test` for `1.2–1.5 min` test episodes.
- **Bugs Fixed**: Prevented intra-story image repeats on longer stories and removed 7-day cooldown blocks on relevant local stock reuse.
- **Breaking Changes**: None.

---

## [Entry 27] - 2026-12-18 (Stage 6 YouTube Data API v3 Private/Scheduled Uploader — Task 6.3, Phase 6 Complete)
- **Feature Added / Modified**:
  - Added `google-api-python-client>=2.140.0` and `google-auth-oauthlib>=1.2.0` to [`requirements.txt`](requirements.txt) and installed them in `.venv/`.
  - Implemented [`src/uploader.py`](src/uploader.py) (`upload_episode_to_youtube`, `load_youtube_credentials`, `build_youtube_service`, `resolve_publish_at`, `build_video_insert_body`, `UploadResult`, and `python -m src.uploader` CLI) supporting OAuth 2.0 Desktop flow (`YOUTUBE_CLIENT_SECRETS_PATH=client_secrets.json`, caching tokens to `token_youtube.json`), resumable MP4 upload (`videos.insert`), thumbnail upload (`thumbnails.set`), strict `privacyStatus: "private"` enforcement, optional `publishAt` (`19:00` IST from [`config/channel.yaml`](config/channel.yaml)), `require_approved_script` + `run_prepublish_qa` pre-upload gates, `--auth-only`, and `--dry-run` (writing `output/YYYY-MM-DD/upload_result.json`).
  - Wired `"upload"` stage (`--schedule-upload`, `--publish-at`, `--dry-run`) into [`src/pipeline.py`](src/pipeline.py) (`_run_upload`, `PipelineStageRunners.upload_fn`).
  - Added 4 unit tests across [`tests/test_uploader.py`](tests/test_uploader.py) and [`tests/test_pipeline.py`](tests/test_pipeline.py) (62 total tests passing; `flake8` clean), and verified live dry-run via `python -m src.uploader --date 2026-12-18 --dry-run --allow-unapproved`.
  - Checked off **Task 6.3** (completing Phase 6) in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 12]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `requirements.txt`, `src/uploader.py`, `src/pipeline.py`, `tests/test_uploader.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 6 adds `upload` stage writing `output/YYYY-MM-DD/upload_result.json` (`UploadResult`).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 26] - 2026-12-18 (Stage 6 Automated Pre-Publish QA Checks — Task 6.2)
- **Feature Added / Modified**:
  - Implemented [`src/qa.py`](src/qa.py) (`run_prepublish_qa`, `check_stream_integrity`, `check_loudness_range`, `check_duration_sanity`, `check_source_citations`, `probe_video_streams`, `measure_audio_loudness`, `PrePublishQaReport`, and `python -m src.qa` CLI) verifying MP4 video/audio streams & null-mux decode integrity, `ffmpeg` `ebur128` integrated LUFS / LRA / true-peak bounds, `1280x720` `thumbnail.png`, `captions.srt` cues, `metadata.json` `privacy_status: "private"`, manifest-vs-stream duration parity, mandatory `hi_audio_en_text` Hindi audio, `script.approved` gating, per-beat citations, and YouTube description source URLs, writing `output/YYYY-MM-DD/qa_report.json`.
  - Wired `"qa"` stage and `--qa` post-render hook into [`src/pipeline.py`](src/pipeline.py) (`_run_qa`, `PipelineStageRunners.qa_fn`).
  - Added 4 unit and real-`ffmpeg` integration tests across [`tests/test_qa.py`](tests/test_qa.py) and [`tests/test_pipeline.py`](tests/test_pipeline.py) (58 total tests passing; `flake8` clean), and verified live execution on `output/2026-12-18` (`--allow-unapproved` passes with `approved=False` warning; strict mode exits `1`).
  - Checked off **Task 6.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 11]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/qa.py`, `src/pipeline.py`, `tests/test_qa.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 6 QA writes `output/YYYY-MM-DD/qa_report.json` (`PrePublishQaReport`) and supports `python -m src.pipeline qa` or `--qa`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 25] - 2026-12-18 (Wildlife Visual QA Guard, TTS Boundary Silence Trim & Stat Unit Context)
- **Feature Added / Modified**:
  - Added `trim_pcm_silence` in [`src/tts.py`](src/tts.py) (trimming excess multi-second boundary silence after `split_pcm_by_dp_silences` down to `60ms` lead / `100ms` tail) so beats within a story flow seamlessly without dead-air gaps (`2026-12-18` `beat_05` trimmed `9.94s -> 7.49s`, `beat_06` `7.86s -> 7.19s`, total `79.36s -> 68.21s`).
  - Added `format_stat_value_with_context` in [`src/cards.py`](src/cards.py) and wired it into [`src/cards.py`](src/cards.py) and [`src/assembler.py`](src/assembler.py) (with auto-fit font sizing) so bare numeric `stat_value` values always show context (`"17"` -> `"17 YEARS"`, `"23"` -> `"AGE 23"`), paired with stricter prompt guidance in [`src/scriptwriter.py`](src/scriptwriter.py).
  - Hardened wildlife/rural/forest visual matching across [`src/scriptwriter.py`](src/scriptwriter.py), [`src/visuals.py`](src/visuals.py) (`_SUBTYPE_CONFLICT_RULES` + `story_context` forwarding in `_filter_local_records` & `evaluate_candidate_relevance`), and [`src/visual_qa.py`](src/visual_qa.py) to reject generic glass skyscrapers (`aKij95Mmus8` rejected in `catalog.db`) when stories cover wildlife, forests, rural courts, or street vendors.
  - Regenerated & verified `output/2026-12-18/final.mp4` (`21.67 MB`, `68.21s`, `1920x1080`, `h264_amf`) + `thumbnail.png`.
  - Added regression assertions in [`tests/test_tts.py`](tests/test_tts.py), [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py), and [`tests/test_visuals.py`](tests/test_visuals.py) (54 total tests passing; `flake8` clean), and archived `[Entry 10]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/tts.py`, `src/cards.py`, `src/assembler.py`, `src/scriptwriter.py`, `src/visuals.py`, `src/visual_qa.py`, `tests/test_tts.py`, `tests/test_cards_and_qa.py`, `tests/test_visuals.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Prevented modern glass office towers on wildlife/rural stories, eliminated 3.1s dead-air gap inside the Kolkata vendor story, and eliminated bare context-free yellow stat numbers (`"17"` -> `"17 YEARS"`).
- **Breaking Changes**: None.

---

## [Entry 24] - 2026-12-18 (50/50 Split-Frame 16:9 Layout, Green-Code Rejection & Official PD/CC Govt Visual Sourcing)
- **Feature Added / Modified**:
  - Integrated the approved **50/50 split-frame YouTube (`briefing_16x9`) layout** into [`src/assembler.py`](src/assembler.py) (`_render_split_left_overlay`, generalized `_build_motion_filter` `zone_w`/`pad_x`, and `render_chapter_segment`): `intro` (`00:00:00` logo welcome) and `outro` remain full-frame while all `story`/`context` beats with visual photos display the dark/maroon text panel on the left half (`0..half_w`) and Ken Burns animated photo on the right half (`half_w..width`), separated by a gold vertical divider and bottom gradient bar.
  - Updated [`src/visuals.py`](src/visuals.py) (`resolve_visuals_for_episode`, `should_try_public_domain`, `_is_safe_commons_license`, `_search_wikimedia_commons`, `_DISALLOWED_VISUAL_TERMS`) to resolve right-half photos across all `16:9` story/context beats, expand commercial-safe Wikimedia Commons license support to government/report licenses (`OGL`, `GODL`, `PD-`, `CC0`, `CC-BY`, `CC-BY-SA` with boundary-safe `_UNSAFE_LICENSE_RE`), enable named region/institution PD lookups (`Japan`, `Jharkhand`, `Kolkata`, `Ministry`, `Court`, `Parliament`), and block generic green/matrix/computer code screens.
  - Rejected `gcgves5h_ac` and `MPKQiDpMyqU` (`visual_ok=0`) in `assets/stock/catalog.db` and regenerated `output/2026-12-18/final.mp4` (`25.33 MB`, `79.36s`, `1920x1080`, `h264_amf`) + `thumbnail.png` (`1280x720` 4-panel collage) using clean server-room (`beat_03`) and security-dashboard (`beat_04`) visuals.
  - Updated [`tests/test_assembler.py`](tests/test_assembler.py) and [`tests/test_visuals.py`](tests/test_visuals.py) (54 total tests passing; `flake8` clean), and archived `[Entry 9]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/assembler.py`, `src/visuals.py`, `tests/test_assembler.py`, `tests/test_visuals.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 4 resolves photos for all `briefing_16x9` story/context beats; Stage 5 renders `16:9` story/context beats in 50/50 split-frame.
- **Bugs Fixed**: Fixed substring collision in `_UNSAFE_LICENSE_MARKERS` where `"nc"`/`"nd"` falsely blocked `"Open Government Licence"` and `"GODL-India"`.
- **Breaking Changes**: None.

---

## [Entry 23] - 2026-12-18 (YouTube 16:9 Primary Default, Clean Studio Backdrops, Photo-First Story Openings & 16:9 Stock Resolution Fix)
- **Feature Added / Modified**:
  - Switched default [`config/channel.yaml`](config/channel.yaml) `video.style_preset` to `"briefing_16x9"` (`1920x1080` YouTube landscape) and added `--preset` / `--output-dir` support to [`src/pipeline.py`](src/pipeline.py) so separate Instagram/Shorts renders (`--preset mews_9x16`) automatically write to `output/YYYY-MM-DD/instagram/` without overwriting YouTube outputs.
  - Replaced `_draw_grid_backdrop` in [`src/cards.py`](src/cards.py) with a clean dark studio backdrop (removing check/square grid lines and fixing the non-composited `draw.ellipse` bug that produced opaque yellow/maroon blobs on RGB export).
  - Updated [`src/scriptwriter.py`](src/scriptwriter.py) (`build_scriptwriter_prompt` and `assemble_episode_script`) so the opening beat of every story starts directly on `stock_photo` instead of `headline_card`/`chapter_card` intro cards.
  - Upgraded `briefing_16x9` lower-third overlays in [`src/assembler.py`](src/assembler.py) to match the `2026-12-15` reference video with crisp white highlight-strip headlines and category+chapter kickers.
  - Fixed `16:9` stock resolution matching in [`src/visuals.py`](src/visuals.py) (`target_visual_specs` `min_height=600` matching `1080x720` catalog assets, Unsplash `raw` `&w=1600` HD URLs, `_broaden_stock_query` 2–3 word retries, and per-episode `rate_limited_providers` skipping after Pixabay `429`/rate-limit responses).
  - Regenerated & verified the `2026-12-18` YouTube `16:9` episode (`output/2026-12-18/final.mp4`, `79.36s`, `1920x1080`, `h264_amf`, `18.72 MB`, `thumbnail.png` 4-panel collage, `captions.srt`).
  - Updated unit tests across [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py), [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py), and [`tests/test_pipeline.py`](tests/test_pipeline.py) (54 total tests passing; `flake8` clean), and archived `[Entry 8]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `src/cards.py`, `src/scriptwriter.py`, `src/assembler.py`, `src/visuals.py`, `src/pipeline.py`, `tests/test_cards_and_qa.py`, `tests/test_scriptwriter.py`, `tests/test_pipeline.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Default `video.style_preset` is now `"briefing_16x9"`; Instagram `--preset mews_9x16` renders isolate into `output/YYYY-MM-DD/instagram/`.
- **Bugs Fixed**: Removed check-grid square lines and opaque ellipse blobs in Pillow cards; fixed Pixabay `429` loop & Unsplash `1080x720` rejection on `16:9` stock lookups.
- **Breaking Changes**: None.

---

## Historical Changelog Archive Reference

For entries older than the latest 15 implementations, see:
- [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (or root pointer [`Changes_logs_old.md`](Changes_logs_old.md))
