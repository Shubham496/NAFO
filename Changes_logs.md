# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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

## [Entry 83] - 2026-12-27 (Parse Spelled-Out English Numbers in `stat_card` QA Check)
- **Feature Added / Modified**:
  - Added `_WORD_UNITS`, `_WORD_TENS`, and `_extract_word_numbers` in [`src/qa.py`](src/qa.py) called by `_extract_normalized_numbers` so spelled-out English numbers (compounds like `twenty-five`/`seventy-three`, `hundred` forms, `'point'` decimals like `forty point five` -> `40.5`, and `round-the-clock` -> `24`) match numeric `stat_card` values without masking genuine mismatches.
  - Added regression test `test_stat_card_word_numbers_reduce_false_positives_and_catch_decimal_mismatch` in [`tests/test_qa.py`](tests/test_qa.py).
  - Verified read-only against `output/2026-12-27/script.json`: false-positive `stat_card` warnings dropped from `12` to `5` genuine catches (`beat_07` `44.5` vs `40.5`, `beat_11` `5.43` vs `5`, `beat_27` `213.14`, `beat_31` `312`, `beat_44` `5`).
  - Archived `[Entry 68]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/qa.py`, `tests/test_qa.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Eliminated 7 spelled-out-number false positives in `check_source_citations`'s `stat_card` numeric consistency check discovered during real-episode comparison against `main`.
- **Breaking Changes**: None.

---

## [Entry 82] - 2026-12-27 (Bounded HTTP Concurrency for Stock Searches & Downloads in `src/visuals/` — Task 9.4)
- **Feature Added / Modified**:
  - Added `DEFAULT_STOCK_FETCH_WORKERS = 4`, `_run_provider_search`, and `_execute_search_batch` in [`src/visuals/providers.py`](src/visuals/providers.py) so `fetch_remote_candidates` runs enabled Wikimedia Commons / Pixabay / Unsplash / Pexels searches (and `broad_query` / `tail_query` fallback batches when `<6` results) concurrently via bounded `ThreadPoolExecutor(max_workers=min(workers, len(tasks)))` + `pool.map`, preserving priority order and mutating `skip_providers` strictly on the main thread.
  - Added `_download_candidate_bytes` and `_prefetch_candidates` in [`src/visuals/resolver.py`](src/visuals/resolver.py) and plumbed optional `max_workers` through `resolve_visuals_for_episode` -> `resolve_stock_image_for_beat` -> `fetch_remote_candidates` so top candidate payloads (`<= 5`) download concurrently while all `catalog.db` SQLite reads/writes, filesystem saves, and Vision QA stay strictly on the main thread in score order.
  - Re-exported `DEFAULT_STOCK_FETCH_WORKERS` in [`src/visuals/__init__.py`](src/visuals/__init__.py).
  - Added barrier-verified regression test `test_stock_search_and_download_run_concurrently_and_keep_sqlite_main_thread` in [`tests/test_visuals.py`](tests/test_visuals.py) (`28 passed, 6 warnings in 4.47s`, `flake8` & `black --check` clean).
  - Marked Task 9.4 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 67]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/providers.py`, `src/visuals/resolver.py`, `src/visuals/__init__.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `fetch_remote_candidates`, `resolve_stock_image_for_beat`, and `resolve_visuals_for_episode` accept optional `max_workers: int = 4`.
- **Bugs Fixed**: None (eliminates sequential per-provider search and per-candidate download waits in Stage 4 while keeping SQLite main-thread-only).
- **Breaking Changes**: None.

---

## [Entry 81] - 2026-12-27 (Split `src/visuals.py` into `src/visuals/` Package — Task 9.3 & T-G1)
- **Feature Added / Modified**:
  - Split the `1,514`-line `src/visuals.py` monolith under `AGENTS.md` Rule 23 into the focused [`src/visuals/`](src/visuals/) package with zero behavior or import-path changes:
    - `relevance.py` (`562` lines): anti-noise & subtype conflict tables, `RelevanceResult`, `_tokenize`, `evaluate_candidate_relevance`, `infer_stock_category`, `should_try_public_domain`, `_is_safe_commons_license`
    - `providers.py` (`453` lines): `StockCandidate`, `target_visual_specs`, `_matches_orientation_and_size`, Wikimedia Commons / Pixabay / Unsplash / Pexels searchers, `fetch_remote_candidates`, `_verify_and_save_image`
    - `resolver.py` (`469` lines): `_filter_local_records`, `_passes_visual_qa`, `resolve_stock_image_for_beat`, `resolve_visuals_for_episode`
    - `__init__.py` (`105` lines) + `__main__.py` (`6` lines): backwards-compatible `__all__` re-exports (including test-imported helpers) and `python -m src.visuals` CLI entrypoint
  - Updated [`GUIDE.md`](GUIDE.md), [`docs/ROADMAP.md`](docs/ROADMAP.md) (`T-G1` marked `[x]`; `Task 9.3` records `src/visuals.py` done and lists remaining targets), and [`docs/tasks/TASK_structure_and_hinglish_fixes.md`](docs/tasks/TASK_structure_and_hinglish_fixes.md); archived `[Entry 66]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
  - Verified with `pytest tests/test_visuals.py tests/test_cards_and_qa.py tests/test_pipeline.py -q` (`27 passed, 6 warnings in 4.52s`), `flake8 src\visuals`, `black --check src\visuals` (`5 files would be left unchanged`), and `python -m src.visuals --help`.
- **Files Affected**: `src/visuals/__init__.py`, `src/visuals/__main__.py`, `src/visuals/relevance.py`, `src/visuals/providers.py`, `src/visuals/resolver.py`, deleted `src/visuals.py`, `GUIDE.md`, `docs/ROADMAP.md`, `docs/tasks/TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`cards.py`, `visual_qa.py`, and `stock_catalog.py` remain standalone).
- **Bugs Fixed**: None (structural refactor unblocking Task 9.4 HTTP concurrency in `providers.py` and Task 8.4 photo-backed beat preference in `resolver.py`).
- **Breaking Changes**: None.

---

## [Entry 80] - 2026-12-27 (Parallelize RSS, Full-Text & Trend HTTP Fetches in `src/gather.py` — Task 9.2)
- **Feature Added / Modified**:
  - Added `DEFAULT_FETCH_WORKERS = 5`, `_fetch_url_text`, and optional `max_workers` parameter on `fetch_trending_topics` and `gather_news` in [`src/gather.py`](src/gather.py).
  - Parallelized RSS feed fetches, deduplicated full-text article body fetches (`len(summary) < 400`), trend source fetches, and trend news search fetches via bounded `ThreadPoolExecutor(max_workers=min(workers, len(...)))` using `pool.map` so raw results return to the main thread in deterministic input order with identical timeouts, source attribution, 24-hour cutoff, and ranking.
  - Added barrier-verified regression test `test_gather_news_parallel_fetches_and_deterministic_ranking` in [`tests/test_gather.py`](tests/test_gather.py) comparing `max_workers=4` vs `max_workers=1` (`9 passed in 0.62s`, `flake8` & `black --check` clean).
  - Marked Task 9.2 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 65]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py`, `tests/test_gather.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `gather_news` and `fetch_trending_topics` accept optional `max_workers: int = 5`.
- **Bugs Fixed**: None (eliminates sequential HTTP bottleneck in Stage 1 gathering; expected wall-clock `35s` -> `~5–8s`).
- **Breaking Changes**: None.

---

## [Entry 79] - 2026-12-27 (Auto `english_text`, Single-Beat Hinglish Retry & `stat_card` QA Check — Tasks 8.3 & 8.5)
- **Feature Added / Modified**:
  - **Task 8.3**: Added optional `english_text` field to `_LlmBeatDraft`, updated `build_scriptwriter_prompt` (`hinglish_audio_en_text` mode) to emit complete-sentence `english_text` directly per beat, and wired it through `assemble_episode_script` in [`src/scriptwriter.py`](src/scriptwriter.py). Added `_LlmBeatRewrite`, `_rewrite_hinglish_beat`, and `_repair_hinglish_draft` (plus injectable `beat_rewriter` parameter on `generate_script_and_metadata`) to perform 1 bounded single-beat Roman-Hinglish rewrite retry before `assemble_episode_script`'s fail-closed `validate_hinglish_narration` check.
  - **Task 8.5**: Added `_extract_normalized_numbers` and `_check_stat_card_numbers` inside `check_source_citations` ([`src/qa.py`](src/qa.py)), preserving the 4 existing QA check names while emitting a warning and recording `details["stat_card_mismatches"]` whenever any comma/zero-normalized number in a `stat_card` value is absent from its beat's `narration`/`english_text`.
  - Added regression tests `test_english_text_and_bounded_single_beat_hinglish_retry` ([`tests/test_scriptwriter.py`](tests/test_scriptwriter.py)) and `test_stat_card_numeric_consistency_warns_only_on_mismatch` ([`tests/test_qa.py`](tests/test_qa.py)) (`21 passed, 6 warnings`, `flake8` & `black --check` clean).
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md); archived `[Entry 64]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter.py`, `src/qa.py`, `tests/test_scriptwriter.py`, `tests/test_qa.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `_LlmBeatDraft` adds optional `english_text`; `generate_script_and_metadata` adds optional `beat_rewriter`; `source_citations` check details add `stat_card_mismatches`.
- **Bugs Fixed**: Eliminates manual post-hoc `english_text` backfill, recovers from single-beat English-hook/Devanagari slips with 1 bounded retry while keeping fail-closed enforcement, and catches mismatched `stat_card` figures during pre-publish QA.
- **Breaking Changes**: None.

---

## [Entry 78] - 2026-12-27 (Persist `run.json` Stage State, Quota Failure Policy & `--resume-from` — T-F1 & T-F2)
- **Feature Added / Modified**:
  - **T-F2**: Added focused [`src/run_state.py`](src/run_state.py) (`StageState`, `EpisodeRunState`, `compute_config_hash`, `snapshot_stage_inputs`, atomic `save_run_state`, `load_run_state`, `mark_stage_done`, `mark_stage_failed`, `is_stage_reusable`, `collect_reused_artifacts`) to persist `output/YYYY-MM-DD/run.json` with `pending|done|failed` status, start/end timestamps, artifact paths, primary input SHA-256 hashes, `language_mode`, and non-secret `config_hash`.
  - **T-F1**: Wired `run.json` persistence, `classify_failure_kind` (`429`/`RESOURCE_EXHAUSTED`/`QUOTA`/`RATE_LIMIT` -> `quota_exhausted`), `format_failure_next_step`, and `--resume-from <auto|stage>` into [`src/pipeline.py`](src/pipeline.py); documented quota-exhaustion recovery and resume commands in [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md). Preserves concurrent `tts`/`visuals` tracking (so a `tts` quota failure keeps a completed `visuals` stage reusable), enforces Stage 2 approval gate on resume, and rejects `--resume-from` when `target != "all"`.
  - Added 3 regression tests in [`tests/test_pipeline.py`](tests/test_pipeline.py) (`14 passed in 2.31s`, `flake8` & `black --check` clean).
  - Updated [`GUIDE.md`](GUIDE.md), [`docs/ROADMAP.md`](docs/ROADMAP.md), [`docs/tasks/TASK_structure_and_hinglish_fixes.md`](docs/tasks/TASK_structure_and_hinglish_fixes.md), and marked Finding #5 fixed in [`docs/CRITICAL_REVIEW.md`](docs/CRITICAL_REVIEW.md); archived `[Entry 63]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/run_state.py`, `src/pipeline.py`, `tests/test_pipeline.py`, `.agents/skills/daily-news-runbook/SKILL.md`, `GUIDE.md`, `docs/ROADMAP.md`, `docs/tasks/TASK_structure_and_hinglish_fixes.md`, `docs/CRITICAL_REVIEW.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Every pipeline run writes `output/YYYY-MM-DD/run.json`; `src/pipeline.py` adds `--resume-from {auto,gather,script,tts,visuals,render,social,qa}` and `PipelineRunResult.skipped_stages`.
- **Bugs Fixed**: Resolved Critical Review Finding #5 (missing durable checkpoint state and safe resume on TTS quota exhaustion/failures; zero silent English audio fallback).
- **Breaking Changes**: None.

---

## [Entry 77] - 2026-12-27 (Overlap `tts` and `visuals` Stages Concurrently in `src/pipeline.py`)
- **Feature Added / Modified**:
  - Added `_run_tts_and_visuals_concurrent` in [`src/pipeline.py`](src/pipeline.py) using `ThreadPoolExecutor(max_workers=2)` when both `tts` and `visuals` run back-to-back (after the Stage 2 human approval gate).
  - Kept all SQLite `RunLogDB` writes strictly on the main thread (workers return timed results/errors; main thread logs both `activity_logs` rows with `concurrent_with` metadata, updates `executed_stages`/`artifacts` in deterministic `("tts", "visuals")` order, waits for both threads to finish before re-raising any failure).
  - Updated ordering assertions in [`tests/test_pipeline.py`](tests/test_pipeline.py) and added two new tests: `test_pipeline_runs_tts_and_visuals_concurrently_and_logs_on_main_thread` (barrier-verified overlap) and `test_pipeline_concurrent_tts_visuals_propagates_error_and_logs_both`.
  - Archived `[Entry 62]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/pipeline.py`, `tests/test_pipeline.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `activity_logs` rows for overlapped `tts`/`visuals` runs include `"concurrent_with"` in `details_json`. Single-stage runs remain sequential.
- **Bugs Fixed**: None (measured avg wall-clock savings ~`93s`, up to `230s`, on full daily runs where `tts` and `visuals` previously ran serially despite touching disjoint outputs and DBs).
- **Breaking Changes**: None.

---

## [Entry 76] - 2026-12-27 (Add 500-Line Soft Cap, Two-Branch Workflow & Split `src/assembler/` Package)
- **Feature Added / Modified**:
  - Added Rule 23 (`~500`-line module soft cap & touch-to-split) and Git Guardrail #2 (two-branch workflow: `main` stable anchor + `dev` leading branch + optional 3rd branch for pure testing) in [`AGENTS.md`](AGENTS.md); created leading branch `dev` from `main`.
  - Split the `1,762`-line `src/assembler.py` monolith into the modular [`src/assembler/`](src/assembler/) package with backwards-compatible `__init__.py` re-exports and `__main__.py` (`python -m src.assembler`):
    - `captions.py` (`274` lines): `BeatSlot`, `build_beat_slots`, `group_slots_into_chapters`, SRT export & English line chunking
    - `audio.py` (`108` lines): `find_background_music`, `mix_episode_audio`
    - `overlays.py` (`567` lines): Pillow RGBA lower-thirds, split panels, English strips & stat accent bar
    - `render.py` (`551` lines): encoder selection, motion filters, `render_chapter_segment`, `concat_chapters`
    - `__init__.py` (`365` lines) + `__main__.py` (`6` lines): `merge_stage_manifests`, `assemble_episode`, `main` & `__all__` re-exports
  - Updated [`GUIDE.md`](GUIDE.md) Resource Map and archived `[Entry 61]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
  - Verified with `pytest tests/test_assembler.py tests/test_social_export.py tests/test_pipeline.py` (`17 passed, 4 warnings`), `flake8 src\assembler`, `black --check src\assembler`, `python -m src.assembler --help`, and a read-only/temp-dir smoke test against `output/2026-12-27/` audio (`70` beats, `13` chapters, `455.06s`, SRT + real-WAV `mix_episode_audio` OK).
- **Files Affected**: `AGENTS.md`, `GUIDE.md`, `src/assembler/__init__.py`, `src/assembler/__main__.py`, `src/assembler/captions.py`, `src/assembler/audio.py`, `src/assembler/overlays.py`, `src/assembler/render.py`, deleted `src/assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (zero behavior or import-path changes).
- **Bugs Fixed**: None (structural refactor reducing largest file from `1,762` lines to `<= 567` lines per submodule).
- **Breaking Changes**: None.

---

## [Entry 75] - 2026-12-27 (Fix Critical Review Bugs #1–#4: Dedup Eligibility, Upload CLI, TTS Cache, Beat Pacing)
- **Feature Added / Modified**:
  - **#1 Cross-day dedup eligibility & same-URL updates** ([`src/gather.py`](src/gather.py)): Filtered `load_recent_published_stories` to `AND status = 'published'` so unuploaded `selected`/`approved` rows (all 24 existing rows in `logs/run_logs.db`) never suppress coverage; updated `apply_cross_day_dedup` so same-URL articles whose title gains a new update marker (e.g., `verdict`, `arrested`) survive with `is_update=True` even without a new numeric figure.
  - **#2 Explicit upload CLI guard** ([`src/pipeline.py`](src/pipeline.py)): `run_pipeline` now raises `ValueError` before creating dirs or run rows if `--schedule-upload`, `--publish-at`, or `--dry-run` are supplied when `target != "upload"`, preventing silent no-ops.
  - **#3 Versioned TTS cache identity** ([`src/tts.py`](src/tts.py)): Added `_TTS_CACHE_VERSION = 2` and included `style_prompt`, `is_custom_voice_id`, and `model_chain` in `_beat_tts_fingerprint` so style/model changes invalidate stale WAVs cleanly instead of mixing styles in one episode.
  - **#4 Single source of truth for beat pacing** ([`src/scriptwriter.py`](src/scriptwriter.py), [`src/qa.py`](src/qa.py)): Added `_beat_pacing_guide(cfg)` deriving word guidance (`10-18 words (~3-5.5s spoken)` at measured `~3.25 wps` / `195-198 wpm`) from `config/channel.yaml` (`beat_min_sec`/`beat_max_sec`), replacing hardcoded `18-26 words` in prompt, batch prompt, expansion prompt, and schema description; updated `check_duration_sanity` to warn above `cfg.channel.video.beat_max_sec` instead of `15.0s`.
  - Updated stale `"maroon context cards"` wording to `"cobalt branded headline & context cards"` in [`README.md`](README.md) and marked Findings #1–#4 fixed in [`docs/CRITICAL_REVIEW.md`](docs/CRITICAL_REVIEW.md).
  - Added/updated regression tests in [`tests/test_gather.py`](tests/test_gather.py), [`tests/test_pipeline.py`](tests/test_pipeline.py), [`tests/test_tts.py`](tests/test_tts.py), [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py), and [`tests/test_qa.py`](tests/test_qa.py) (`42 passed, 10 warnings`, `flake8` & `black --check` clean).
  - Archived `[Entry 60]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py`, `src/pipeline.py`, `src/tts.py`, `src/scriptwriter.py`, `src/qa.py`, `tests/test_gather.py`, `tests/test_pipeline.py`, `tests/test_tts.py`, `tests/test_scriptwriter.py`, `tests/test_qa.py`, `README.md`, `docs/CRITICAL_REVIEW.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `audio/tts_cache.json` entries now carry `cache_version: 2` and hash synthesis settings (invalidating legacy v1 entries on next TTS run); `run_pipeline` rejects upload-only options unless `target == "upload"`; `qa.py` warns when beats exceed `video.beat_max_sec`.
- **Bugs Fixed**: Prevented unuploaded `selected`/`approved` DB rows from suppressing future episodes; fixed dropped same-URL status updates without new numbers; eliminated silent no-op upload CLI flags; prevented mixed-style TTS audio from stale cache reuse; aligned production beat pacing (`2026-12-27` had 48/70 beats > `5.5s` with 0 QA warnings).
- **Breaking Changes**: CLI invocations passing `--schedule-upload`, `--publish-at`, or `--dry-run` with stages other than `upload` now raise `ValueError`.

---

## [Entry 74] - 2026-12-27 (Document Critical Production Review Findings)
- **Feature Added / Modified**:
  - Added [`docs/CRITICAL_REVIEW.md`](docs/CRITICAL_REVIEW.md) with prioritized findings and acceptance criteria for cross-day deduplication, upload CLI semantics, TTS cache invalidation, beat pacing, recovery state, and measured efficiency work.
  - Added the review document to the [`docs/README.md`](docs/README.md) index.
- **Files Affected**: `docs/CRITICAL_REVIEW.md`, `docs/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None; this entry records review findings for future implementation.
- **Breaking Changes**: None.

---

## [Entry 73] - 2026-12-27 (Cross-Day Story Dedup & Tightened Trends Filtering — Tasks 8.1 & 8.2)
- **Feature Added / Modified**:
  - **Task 8.1**: Added `StoryItem.is_update: bool = False` in [`src/schemas.py`](src/schemas.py), `cross_day_dedup_enabled: true` / `cross_day_dedup_days: 5` in [`config/sources.yaml`](config/sources.yaml) and `SourceFiltering` ([`src/config_loader.py`](src/config_loader.py)), plus `load_recent_published_stories` and `apply_cross_day_dedup` in [`src/gather.py`](src/gather.py) to skip unchanged repeats from `logs/run_logs.db` `published_stories` (`episode_date < target_date`, avoiding self-dedup on same-day reruns) while keeping follow-ups with new numbers/status markers flagged `is_update=True`.
  - Updated [`src/uploader.py`](src/uploader.py) to mark `published_stories` rows `status='published'` with `youtube_video_id` after a successful (non-dry-run) upload (wrapped in a safe warning fallback so local SQLite errors never hide an uploaded video). Guarded `ON CONFLICT` in [`src/run_log.py`](src/run_log.py) so later default re-registration cannot downgrade `status='published'` back to `'approved'`.
  - **Task 8.2**: Added `require_latin_script: true`, trend-specific `blocked_keywords` (`dream11`, `fantasy cricket`, `playing xi`, `match prediction`, `happybirthday`, `happy birthday`, etc.), and `blocked_domains` (`panchjanya.com`, `organiser.org`, `khelnow.com`, `dream11.com`, etc.) in [`config/sources.yaml`](config/sources.yaml) / `TrendsConfig` ([`src/config_loader.py`](src/config_loader.py)). Added `_is_mostly_non_latin` and `_is_blocked_domain` (checking both URL host and Google News `source_name` for `news.google.com` redirect links) in [`src/gather.py`](src/gather.py).
  - Added regression tests in [`tests/test_gather.py`](tests/test_gather.py), [`tests/test_uploader.py`](tests/test_uploader.py), and [`tests/test_run_log.py`](tests/test_run_log.py) (`31 passed`, `flake8` & `black --check` clean); smoke-tested against `output/2026-12-27/stories.raw.json` + `logs/run_logs.db`.
  - Archived `[Entry 58]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/sources.yaml`, `src/config_loader.py`, `src/schemas.py`, `src/gather.py`, `src/uploader.py`, `src/run_log.py`, `tests/test_gather.py`, `tests/test_uploader.py`, `tests/test_run_log.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `StoryItem` adds optional `is_update: bool = False`; `SourceFiltering` adds `cross_day_dedup_enabled` / `cross_day_dedup_days`; `TrendsConfig` adds `require_latin_script`, `blocked_keywords`, and `blocked_domains`.
- **Bugs Fixed**: Blocked Devanagari trend/opinion items (`Panchjanya`), `news.google.com` fantasy-sports predictions (`Khel Now` / `Dream11`), and celebrity birthday hashtag false-positive matches (`#HappyBirthdaySalmanKhan` splitting onto `"happy"` + `"birthday"` inside unrelated business stories); prevented `register_episode_stories` from downgrading `published` rows back to `approved`.
- **Breaking Changes**: None.

---

## [Entry 72] - 2026-12-27 (Add `published_stories` Table in `run_logs.db`, CLI & Future Backlog Tasks)
- **Feature Added / Modified**:
  - Added `published_stories` table (+ indexes on `episode_date`, `url`, `status`) in [`src/run_log.py`](src/run_log.py) (`logs/run_logs.db`) to store per-episode published news metadata (`url`, `title`, `source_name`, `category`, `published_at`, `summary_hash`, `key_numbers_json`, `status`, `is_update`, `youtube_video_id`).
  - Added `upsert_published_story`, `register_episode_stories` (auto-called from `register_episode_media` when `script.json` exists), `list_published_stories`, and CLI subcommand `python -m src.run_log stories [--date YYYY-MM-DD] [--days N]`.
  - Added regression test `test_published_stories_recording_and_cli` in [`tests/test_run_log.py`](tests/test_run_log.py) (`5 passed`, `flake8` & `black --check` clean).
  - Backfilled existing episode workspaces (`2026-12-26`, `2026-12-27`) into `published_stories`, marked 9 mislabeled rows `visual_ok=0` in `assets/stock/catalog.db`, and queued **Phase 8** follow-up engineering tasks in [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Archived `[Entry 57]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved; changelog entries track code/schema/structure changes only, never episode news content).
- **Files Affected**: `src/run_log.py`, `tests/test_run_log.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `GUIDE.md`, `AGENTS.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `logs/run_logs.db` adds `published_stories` table (4 normalized tables total); `src/run_log.py` CLI adds `stories` subcommand.
- **Bugs Fixed**: None (data-hygiene/tracking capability added; pipeline-level trends filtering, auto-`english_text`, Hinglish retry, cross-day dedup filtering, and stat-vs-narration QA checks logged in Phase 8 of `docs/ROADMAP.md`).
- **Breaking Changes**: None.











