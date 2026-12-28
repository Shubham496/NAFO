# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 98] - 2026-12-28 (Bundle OFL Fonts & Remove Windows Font Fallbacks — Task 10.10)
- **Feature Added / Modified**:
  - Added OFL-licensed [`assets/fonts/JetBrainsMono-Bold.ttf`](assets/fonts/JetBrainsMono-Bold.ttf) (`JetBrains/JetBrainsMono` `v2.304`, `277,828` bytes) and [`assets/fonts/Merriweather-BoldItalic.ttf`](assets/fonts/Merriweather-BoldItalic.ttf) (`SorkinType/Merriweather` `master`, `272,088` bytes); verified both load cleanly in Pillow.
  - Updated [`config/theme.yaml`](config/theme.yaml) so all 5 active roles (`display`, `headline`, `body`, `emphasis_italic`, `mono`) and all 6 theme preset `font_overrides` resolve strictly from bundled OFL fonts under `assets/fonts/` — removed Windows-only fallbacks (`arialbd.ttf`, `arial.ttf`, `impact.ttf`, `bahnschrift.ttf`, `segoeuib.ttf`, `segoeui.ttf`, `georgiaz.ttf`, `georgiai.ttf`, `arialbi.ttf`, `consolab.ttf`, `consola.ttf`, `ARIALNB.TTF`, `trebucbd.ttf`, `georgiab.ttf`, `verdanab.ttf`). Kept `devanagari` entry intact for schema compatibility only (never rendered).
  - Updated `resolve_font_path()` in [`src/theme/models.py`](src/theme/models.py) so callers passing a temporary `project_root` (e.g., pytest `tmp_path`) resolve bundled repo fonts under `_default_project_root() / cand_path` before checking OS font dirs when `system_font_dirs is None`, preserving strict isolation when explicit `system_font_dirs` is passed.
  - Added `test_all_theme_presets_resolve_bundled_fonts_without_system_dirs` in [`tests/test_theme.py`](tests/test_theme.py) confirming all 6 presets resolve inside `assets/fonts/` with `system_font_dirs=[]` and from an empty `tmp_path` `project_root`.
  - Marked Task 10.10 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 83]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `assets/fonts/JetBrainsMono-Bold.ttf`, `assets/fonts/Merriweather-BoldItalic.ttf`, `config/theme.yaml`, `src/theme/models.py`, `tests/test_theme.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `resolve_font_path()` checks `_default_project_root() / cand_path` after `project_root / cand_path` when `system_font_dirs is None`.
- **Bugs Fixed**: Eliminated `FileNotFoundError` on Linux / font-minimal hosts and temp-`project_root` tests caused by missing `JetBrainsMono-Bold.ttf` / `Merriweather-BoldItalic.ttf` and Windows-only fallback font names.
- **Breaking Changes**: None.

---

## [Entry 97] - 2026-12-28 (Incremental Social `--story-ids` & Exact `metadata.json` Chapters — Tasks 10.4 & 10.5)
- **Feature Added / Modified**:
  - **Task 10.4**: Added `--story-ids` (comma-separated or repeatable CLI flag) and `story_ids: Optional[Iterable[str]]` parameter to `export_episode_social()` in [`src/social_export.py`](src/social_export.py) via `_parse_story_ids()` and `_merge_social_report()`. Validates unknown IDs loudly, preserves original 1-based episode folder indices (`02_<story_id>/`), and merges partial exports (respecting `--shorts-only`/`--posts-only`) into existing `social/social_export.json` in episode order.
  - **Task 10.5**: Added `_format_chapter_timestamp()`, `recompute_chapters_from_manifest()`, and `sync_metadata_chapters()` in [`src/assembler/captions.py`](src/assembler/captions.py) (re-exported in [`src/assembler/__init__.py`](src/assembler/__init__.py)), and wired `sync_metadata_chapters()` at the end of `assemble_episode()` so `metadata.json` `chapters` and the `Chapters:` block in `description` are rewritten from exact floored `manifest.json` `start_sec` timestamps after render (handles cold opens without intro beats by starting the first chapter at `00:00:00`, and no-ops cleanly when `metadata.json` is absent for Shorts).
  - Added regression tests `test_export_episode_social_story_ids_partial_and_merge` ([`tests/test_social_export.py`](tests/test_social_export.py)) and `test_sync_metadata_chapters_updates_timestamps_and_cold_open` ([`tests/test_assembler.py`](tests/test_assembler.py)); verified read-only against `output/2026-12-28` (`Outro & Sources` moved from pre-TTS `00:06:14` to exact `00:05:58`, cold-open Story 1 at `00:00:00`).
  - Marked Tasks 10.4 and 10.5 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 82]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_export.py`, `src/assembler/captions.py`, `src/assembler/__init__.py`, `tests/test_social_export.py`, `tests/test_assembler.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `export_episode_social()` adds optional `story_ids` kwarg (`--story-ids` CLI flag); `assemble_episode()` now syncs `metadata.json` chapter timestamps from `manifest.json` `start_sec` when `metadata.json` exists.
- **Bugs Fixed**: Eliminated pre-TTS chapter timestamp drift in `metadata.json` (and erroneous `Intro` / offset timestamps on cold-open episodes); avoided full-episode social rebuilds when patching 1–5 stories.
- **Breaking Changes**: None.

---

## [Entry 96] - 2026-12-28 (Trim Completed Phases 0–7 from `docs/ROADMAP.md`)
- **Feature Added / Modified**:
  - Removed completed **Phases 0–7** and **Structure Fixes (Phases A–G)** from [`docs/ROADMAP.md`](docs/ROADMAP.md) per owner request, adding a pointer to git history and [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md). Kept **Phases 8–10** intact.
  - Archived `[Entry 81]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation cleanup only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 95] - 2026-12-28 (Scripting Timeout/503 Model Fallback for Hinglish Rewrite — Task 10.6)
- **Feature Added / Modified**:
  - Reviewed and committed [`src/scriptwriter/generation.py`](src/scriptwriter/generation.py): extended `_is_transient_gemini_error()` to inspect exception class names and `TIMEOUT`/`TIMED OUT` messages (catching `httpx.ReadTimeout`), extracted `_scripting_model_chain()` for deduplicated primary + fallback model lists, and reused it in both `_call_gemini_structured()` and `_rewrite_hinglish_beat()`.
  - Added `test_hinglish_beat_rewrite_falls_back_on_503_and_timeout` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (`17 passed in 1.45s`, `flake8` & `black --check` clean).
  - Marked Task 10.6 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 80]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/generation.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (internal fallback helper & retry resilience only).
- **Bugs Fixed**: Single-beat Hinglish rewrite (`_rewrite_hinglish_beat`) previously called only the primary scripting model and crashed on transient `503`/`ReadTimeout` errors instead of falling back.
- **Breaking Changes**: None.

---

## [Entry 94] - 2026-12-28 (Semantic Event Clustering Inside `cluster_and_rank_stories` — Task 10.3)
- **Feature Added / Modified**:
  - Diagnosed `output/2026-12-28/stories.json` (`126` stories): pairwise `title_similarity()` scored only `0.250–0.549` across 8 Sheikh Hasina/Bangladesh return articles and `0.311–0.500` across 3 Cuba/Havana strike articles (none reached `0.62`), while `_match_trend_to_story` tagged unrelated live blogs/articles (`#CongressFoundationDay`, `#DonaldTrump`, `Bangladesh`) with `+6.0` boosts.
  - Empirically verified on all 126 stories that stopword/entity/number token rules both over-merged distinct stories (Appropriation Bill with Parliament tribal debate; Tamil Nadu fishermen with Mekedatu dam) and missed real duplicates (Hasina legal-entry/flight stories; Cuba lawmakers warning).
  - Updated [`src/gather.py`](src/gather.py): extracted `_merge_cluster_member()`, added `group_stories_by_event_gemini()` (single structured Gemini call over top 40 pre-clustered candidates with `scripting.model` + fallback chain capped at 3, returning `None` on API errors/missing credentials), and wired optional Pass 2 grouping inside `cluster_and_rank_stories()` (with `cfg=cfg` passed from `gather_news()`). Left `title_similarity()` untouched for cross-day dedup.
  - Saved slim real-headline fixture [`tests/fixtures/gather_2026_12_28_top40.json`](tests/fixtures/gather_2026_12_28_top40.json) (`34.8 KB`) and added `test_cluster_2026_12_28_fixture_groups_events_and_yields_10_distinct` and `test_event_grouping_retries_503_and_falls_back_on_api_error` in [`tests/test_gather.py`](tests/test_gather.py).
  - Marked Task 10.3 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 79]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py`, `tests/test_gather.py`, `tests/fixtures/gather_2026_12_28_top40.json`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `cluster_and_rank_stories()` adds optional `cfg`, `event_grouper`, and `gemini_client` keyword args; `gather_news()` passes `cfg=cfg`. `title_similarity()` is unchanged.
- **Bugs Fixed**: Prevented one breaking event (e.g., 8 Sheikh Hasina or 3 Cuba/Havana stories) from occupying multiple top-10 episode slots when alternate headlines score below `0.62`.
- **Breaking Changes**: None (falls back cleanly to Pass 1 `title_similarity` clusters without credentials or on Gemini errors).

---

## [Entry 93] - 2026-12-28 (Defer Social Exports Until After Human Gate #2 — Task 10.2)
- **Feature Added / Modified**:
  - Updated [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md) to run the main pipeline with `--qa` and **without** `--social` (`python -m src.pipeline all --qa --date YYYY-MM-DD`, including resume examples), and run `python -m src.social_export --date YYYY-MM-DD` only **after** AI visual review and Human Gate #2 sign-off.
  - Added §4 SLA Invariant #7 (**Post-Gate Social Exports**) in [`AGENTS.md`](AGENTS.md); kept `--social` opt-in support and `social` ∥ `qa` pairing intact in `src/pipeline/__init__.py` and `tests/test_pipeline.py`.
  - Marked Task 10.2 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 78]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `.agents/skills/daily-news-runbook/SKILL.md`, `AGENTS.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (runbook & governance update only; `--social` is already opt-in in `src/pipeline/__init__.py`).
- **Bugs Fixed**: None (prevents wasting ~2.5–3 min per pre-sign-off rework pass regenerating Reels/Shorts and carousels).
- **Breaking Changes**: None.

---

## [Entry 92] - 2026-12-28 (Fail-Closed Vision QA, VisionGate & QA Reporting — Task 10.1)
- **Feature Added / Modified**:
  - Updated [`src/visual_qa.py`](src/visual_qa.py) so Gemini Vision QA **fails closed** (`source="vision_unavailable"`, `approved=False`) on API errors instead of returning passing pixel heuristics; added optional `model` parameter to `check_visual_with_gemini()`, transient model fallback (`scripting.model` + `scripting.fallback_models`, deduplicated, max 3), and per-run `VisionGate` (5s min pacing, 3-failure / 30s cooldown circuit breaker, atomic `os.replace` cache in `logs/vision_qa_cache.json` keyed on model + image SHA-256 + normalized query + normalized `on_screen_text`, checked before breaker, `INFO` success logging, and `checked`/`cache_hits`/`unavailable_count` counters).
  - Updated `audit_stock_catalog()` to return explicit `"unavailable"` count (excluded from `checked`/`passed`) and never call `mark_rejected()` on unavailable verdicts; CLI prints `unavailable=...`.
  - Updated [`src/visuals/resolver.py`](src/visuals/resolver.py): `_passes_visual_qa()` returns `None` when unavailable (without banning or adding to `episode_used_ids`), short-circuiting Step 1, skipping Step 2 remote fetch and Step 3 local-pool re-check, and falling through directly to verified `same_story_assets` reuse or `local_card`; `resolve_visuals_for_episode()` instantiates a per-run `VisionGate` and persists its counters to `VisualsManifest`.
  - Added optional `vision_qa_checked`, `vision_qa_cache_hits`, and `vision_qa_unavailable_count` fields to `VisualsManifest` in [`src/schemas.py`](src/schemas.py); wired `check_source_citations()` in [`src/qa.py`](src/qa.py) to surface all 3 counters in `qa_report.json` with a warning when `vision_qa_unavailable_count > 0`.
  - Updated exact-dict assertion in [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py) (`"unavailable": 0`) and added [`tests/test_visual_qa_fail_closed.py`](tests/test_visual_qa_fail_closed.py) covering `503` model fallback, breaker trip after 3 failures, persistent headline-scoped cache preceding breaker, audit/resolver non-banning, single check per beat + zero remote fetch during outage, and QA warning reporting.
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 10.1 `[x]`) and [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md); archived `[Entry 77]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visual_qa.py`, `src/visuals/resolver.py`, `src/schemas.py`, `src/qa.py`, `tests/test_cards_and_qa.py`, `tests/test_visual_qa_fail_closed.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VisualQaVerdict.source` adds `"vision_unavailable"`; `VisualsManifest` adds optional `vision_qa_checked`, `vision_qa_cache_hits`, `vision_qa_unavailable_count`; `audit_stock_catalog()` dict adds `"unavailable"`; `_passes_visual_qa()` returns `Optional[bool]`; `logs/vision_qa_cache.json` persists Vision QA verdicts atomically.
- **Bugs Fixed**: Eliminated fail-open Vision QA bypass where transient Gemini errors (`429`/`503`/timeout) silently passed unverified stock photos via pixel heuristics; prevented outages from permanently banning healthy photos in `assets/stock/catalog.db` or triggering redundant remote fetches.
- **Breaking Changes**: Callers asserting exact keys from `audit_stock_catalog()` must include `"unavailable"`; `_passes_visual_qa()` callers must distinguish `None` (unavailable) from `False` (rejected).

---

## [Entry 91] - 2026-12-28 (Refine Phase 10 Roadmap: Tasks 10.1–10.3 & Add 10.10–10.11)
- **Feature Added / Modified**:
  - Updated **Tasks 10.1–10.3** and appended **Tasks 10.10** (portable OFL fonts) and **10.11** (cross-beat Stage 4 prefetch after 10.1) in [`docs/ROADMAP.md`](docs/ROADMAP.md), integrating verified details from the external Phase 10 review draft (`VisionGate`, `source="vision_unavailable"`, exact-dict assertion in `tests/test_cards_and_qa.py`, `--social` already opt-in, preserving `title_similarity()` for cross-day dedup).
  - Adjusted **Task 10.3** target to **10 distinct events** (aligning with the new 10-story episode cap) and clarified **Task 10.11** as *across-beat* prefetch complementing Task 9.4's per-beat concurrency.
  - Archived `[Entry 76]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (roadmap documentation update only).
- **Bugs Fixed**: Corrected Task 10.2 description (`--social` is already opt-in in `src/pipeline/__init__.py`).
- **Breaking Changes**: None.

---

## [Entry 90] - 2026-12-28 (Enforce 10-Story Episode Cap in Config, Schema & QA)
- **Feature Added / Modified**:
  - Updated [`config/channel.yaml`](config/channel.yaml) `channel.stories_per_episode` from `12` to `10`.
  - Tightened `stories_per_episode` and `test_stories_per_episode` upper bound from `le=20` to `le=10` in [`src/config_loader.py`](src/config_loader.py) (`ChannelMetaConfig`).
  - Added optional `max_stories: Optional[int] = None` to `check_source_citations` in [`src/qa.py`](src/qa.py) and wired `run_pre_publish_qa` to pass `cfg.channel.channel.stories_per_episode`, failing QA if `len(script.stories_used) > max_stories`.
  - Updated [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (`stories_per_episode == 10`) and added regression tests in [`tests/test_config_loader.py`](tests/test_config_loader.py) and [`tests/test_qa.py`](tests/test_qa.py).
  - Updated [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 10.7), and archived `[Entry 75]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/qa.py`, `tests/test_scriptwriter.py`, `tests/test_config_loader.py`, `tests/test_qa.py`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `ChannelMetaConfig.stories_per_episode` and `test_stories_per_episode` now enforce `le=10`; `check_source_citations` accepts `max_stories` and `run_pre_publish_qa` enforces it.
- **Bugs Fixed**: Eliminated config/QA drift from the 10-story episode cap rule (`config/channel.yaml` previously defaulted to `12` and QA did not reject overrides `> 10`).
- **Breaking Changes**: Configs setting `stories_per_episode > 10` or episodes exceeding `stories_per_episode` now fail validation/QA.

---

## [Entry 89] - 2026-12-28 (Update Docs: 10-Story Publishing Cap & `dev` Branch Push Policy)
- **Feature Added / Modified**:
  - Documented the owner's rule to publish **10 stories** per daily production episode across [`AGENTS.md`](AGENTS.md) (§4 SLA Invariants), [`GUIDE.md`](GUIDE.md), [`README.md`](README.md), [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md), [`docs/copyright_and_policy.md`](docs/copyright_and_policy.md), [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 10.7 notes that `config/channel.yaml` `stories_per_episode` is still `12` pending a follow-up config/test slice).
  - Updated git push policy across [`AGENTS.md`](AGENTS.md) (TL;DR, §2, §3), [`.agents/skills/slice-workflow/SKILL.md`](.agents/skills/slice-workflow/SKILL.md), [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and [`docs/tasks/TASK_structure_and_hinglish_fixes.md`](docs/tasks/TASK_structure_and_hinglish_fixes.md) so AI agents may push/publish the `dev` branch (`git push origin dev`) while `main` remains protected (no direct push or force-push unless explicitly instructed).
  - Archived `[Entry 74]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `AGENTS.md`, `GUIDE.md`, `README.md`, `.agents/skills/daily-news-runbook/SKILL.md`, `.agents/skills/slice-workflow/SKILL.md`, `docs/copyright_and_policy.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `docs/tasks/TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Documentation policy update only (`config/channel.yaml` and `tests/test_scriptwriter.py` untouched in this docs-only request).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 88] - 2026-12-28 (Hinglish Karaoke Word-Timestamp Alignment — Task T-D1)
- **Feature Added / Modified**:
  - Added [`src/caption_timing.py`](src/caption_timing.py) providing `WhisperWord`, `WordTiming`, `KaraokeChunk`, `normalize_caption_token`, `proportional_word_timings`, `align_whisper_words`, `chunk_karaoke_words`, optional lazy-imported `transcribe_words_faster_whisper`, and `compute_beat_karaoke_timings`.
  - Uses optional `faster-whisper` word timestamps (language `hi`) aligned monotonically via `SequenceMatcher` + fuzzy token matching inside `replace` spans; interpolates unmatched tokens and falls back deterministically to length-weighted proportional timing across measured RMS `speech_windows` (chunked into balanced 2–4 word chunks avoiding 1-word tails).
  - Wired `build_episode_karaoke_timings` into [`src/assembler/captions.py`](src/assembler/captions.py) and re-exported it from [`src/assembler/__init__.py`](src/assembler/__init__.py) (existing `export_srt_captions` behavior preserved unchanged).
  - Added 8 unit tests in [`tests/test_caption_timing.py`](tests/test_caption_timing.py) covering the committed `tests/fixtures/beat_01.wav` fallback, fake Whisper exact/fuzzy alignment + interpolation, 2–4 word chunking, graceful missing-Whisper fallback, and episode slot offsetting.
  - Updated [`GUIDE.md`](GUIDE.md), marked **T-D1** `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 73]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/caption_timing.py`, `src/assembler/captions.py`, `src/assembler/__init__.py`, `tests/test_caption_timing.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New standalone `src/caption_timing.py` module and `build_episode_karaoke_timings` helper (`faster-whisper` remains strictly optional).
- **Bugs Fixed**: None (new capability completing the final pending item in `docs/ROADMAP.md`).
- **Breaking Changes**: None.

---

## [Entry 87] - 2026-12-28 (Raise `max_beats_per_story` to `8` — Task 9.5)
- **Feature Added / Modified**:
  - Per owner decision (**Task 9.5**), raised `scripting.max_beats_per_story` from `7` to `8` in [`config/channel.yaml`](config/channel.yaml) so `12`-story episodes with `10–18 word` beats (`beat_max_sec: 5.5s`) can reach `~7.5–9.1 min` toward `target_duration_minutes: 9.0`.
  - Updated production prompt assertions in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (`max_beats_per_story == 8`, `"6-8 beats per story"`).
  - Marked **Task 9.5** `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 72]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `config/channel.yaml` `scripting.max_beats_per_story: 7 -> 8`.
- **Bugs Fixed**: None (pacing config adjustment).
- **Breaking Changes**: None.

---

## [Entry 86] - 2026-12-28 (Split Remaining `>1,000`-Line Modules into Focused Packages — Task 9.3)
- **Feature Added / Modified**:
  - Completed `AGENTS.md` Rule 23 touch-to-split across the remaining 5 monoliths with backwards-compatible `__init__.py` re-exports and `__main__.py` entrypoints (zero behavior changes):
    - `src/run_log.py` -> [`src/run_log/`](src/run_log/) (`schema.py`, `media.py`, `stories.py`, `db.py`, `cli.py`, `__init__.py`, `__main__.py`) — commit `561e8eb`.
    - `src/theme.py` -> [`src/theme/`](src/theme/) (`models.py`, `brand.py`, `preview_card.py`, `samples.py`, `__init__.py`, `__main__.py`; fixed `_default_project_root()` parent depth for package location) — commit `7924f80`.
    - `src/scriptwriter.py` -> [`src/scriptwriter/`](src/scriptwriter/) (`models.py`, `prompts.py`, `validation.py`, `generation.py`, `review.py`, `__init__.py`, `__main__.py`) — commit `4163f0f`.
    - `src/tts.py` -> [`src/tts/`](src/tts/) (`models.py`, `synthesis.py`, `splitting.py`, `cache.py`, `__init__.py`, `__main__.py`) — commit `f715d59`.
    - `src/pipeline.py` -> [`src/pipeline/`](src/pipeline/) (`stages.py`, `cli.py`, `__init__.py`, `__main__.py`; preserves `monkeypatch.setattr("src.pipeline.load_config", ...)` compatibility).
  - Updated [`GUIDE.md`](GUIDE.md), [`docs/ROADMAP.md`](docs/ROADMAP.md) (`Task 9.3` marked `[x]`), and archived `[Entry 71]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/run_log/*`, `src/theme/*`, `src/scriptwriter/*`, `src/tts/*`, `src/pipeline/*` (deleted original single-file monoliths), `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (all `from src.<mod> import ...` and `python -m src.<mod>` interfaces preserved).
- **Bugs Fixed**: None (structural refactor removing all remaining `>1,000`-line Python modules).
- **Breaking Changes**: None.

---

## [Entry 85] - 2026-12-28 (Beat `start_sec`, Committed Fixtures, Output Cleanup & `social`/`qa` Concurrency — Tasks 8.6, T-E2, T-F3, 9.6)
- **Feature Added / Modified**:
  - **Task 8.6**: Added optional `start_sec: Optional[float] = Field(default=None, ge=0.0)` to `BeatTiming` ([`src/schemas.py`](src/schemas.py)) and populated gap-aware `start_sec` per beat in `assemble_episode` / preserved it in `merge_stage_manifests` ([`src/assembler/__init__.py`](src/assembler/__init__.py)).
  - **T-F3**: Added `cleanup_output_dirs` (`keep_days=14`, dry-run by default, protects `samples/` and `design_kit/` and non-date dirs) in [`src/run_state.py`](src/run_state.py) and wired `python -m src.pipeline cleanup --keep-days N [--yes]` in [`src/pipeline.py`](src/pipeline.py).
  - **T-E2**: Added committed `tests/fixtures/` (`57.2 KB` total: `stories.json`, `script.json`, `beat_01.wav`, `photo_a.png`, `photo_b.png`), added `!tests/fixtures/*.wav` exception in [`.gitignore`](.gitignore), and added fixture tests in `tests/test_assembler.py`, `tests/test_qa.py`, and `tests/test_pipeline.py`.
  - **Task 9.6**: Generalized `_run_stage_pair_concurrent` in [`src/pipeline.py`](src/pipeline.py) to overlap `social` and `qa` concurrently with main-thread-only `RunLogDB` logging and deterministic ordering; added `DEFAULT_SOCIAL_EXPORT_WORKERS = 2` (`--workers` CLI flag) in [`src/social_export.py`](src/social_export.py) using `ThreadPoolExecutor` + `pool.map`.
  - Fixed `_make_disk_writing_runners` in `tests/test_pipeline.py` to write `{"assets": []}` (instead of `[]`) to `visuals/visuals.json` so `RunLogDB.register_episode_media` parses cleanly.
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 70]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/schemas.py`, `src/assembler/__init__.py`, `src/run_state.py`, `src/pipeline.py`, `src/social_export.py`, `.gitignore`, `tests/fixtures/*`, `tests/test_assembler.py`, `tests/test_qa.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `BeatTiming` gains optional `start_sec` (`manifest.json` stays backwards compatible); `src/pipeline.py` adds `cleanup --keep-days N [--yes]`; `export_episode_social` adds `max_workers: int = 2` (`--workers`).
- **Bugs Fixed**: Eliminated `manifest.json` contact-sheet timestamp drift by persisting exact gap-aware `start_sec`; fixed fake `visuals.json` shape (`[]` -> `{"assets": []}`) in `tests/test_pipeline.py`.
- **Breaking Changes**: None.

---

## [Entry 84] - 2026-12-27 (Prefer Photo-Backed Beats & Same-Story Verified Photo Reuse — Task 8.4)
- **Feature Added / Modified**:
  - Updated `resolve_visuals_for_episode` in [`src/visuals/resolver.py`](src/visuals/resolver.py) so all non-`stat_card` beats in `story`/`context` sections attempt photo resolution (keeping full-screen graphics strictly for hero `stat_card` callouts and `intro`/`outro` chapter cards).
  - Added Step 3.5 same-story verified photo reuse (`same_story_assets` parameter on `resolve_stock_image_for_beat`, tracked via `story_verified_by_id` in `resolve_visuals_for_episode`): when fresh/cross-story matches fail for a beat, it reuses an already-approved photo from the **same story** (alternating when `>=2` exist) before falling back to a plain text-only `local_card`, while unrelated stories with zero verified photos still fail closed to `local_card`.
  - Fixed `effective_query` forwarding in `_passes_visual_qa` (`query_override`), `catalog.target_path`, and `catalog.register_asset` inside [`src/visuals/resolver.py`](src/visuals/resolver.py) so non-`stock_photo` beats (`headline_card`/`quote_card`) never pass empty queries to Vision QA or slug generation.
  - Updated Rule 4 in `build_scriptwriter_prompt` ([`src/scriptwriter.py`](src/scriptwriter.py)) to prefer `stock_photo` for context beats and reserve full-screen cards for numeric `stat_card` callouts (preserving non-numeric `stat_card` -> `headline_card` downgrade).
  - Added regression test `test_prefers_same_story_verified_photo_over_text_cards_keeps_stat_and_outro` in [`tests/test_visuals.py`](tests/test_visuals.py) (`45 passed, 6 warnings in 5.31s`, `flake8` & `black --check` clean).
  - Marked Task 8.4 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 69]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/resolver.py`, `src/scriptwriter.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `resolve_stock_image_for_beat` accepts optional `same_story_assets: Optional[list[VisualAsset]] = None`; `_passes_visual_qa` accepts optional `query_override: Optional[str] = None`.
- **Bugs Fixed**: Prevented empty-query slugs/Vision QA inputs when resolving photos for `headline_card`/`quote_card` beats, and avoided unnecessary plain text-only card fallbacks inside photo-backed stories.
- **Breaking Changes**: None.

---

---











