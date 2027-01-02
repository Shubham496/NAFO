# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 151] - 2027-01-02 (`IG-2`: Separate Reels vs. Posts Export & Queue Scheduling)
- **Feature Added / Modified**:
  - **`src/social_export/cli.py`**: added `short_story_ids` / `post_story_ids` parameters and `--reel-story-ids` / `--post-story-ids` CLI flags to `export_episode_social()` / `main()`, enforcing disjoint story sets (raises `ValueError` on overlap or combining with legacy `story_ids`), exporting only requested formats per story, and merging cleanly into `social_export.json`.
  - **`src/meta_uploader/queue.py`**: added `DEFAULT_STEP_MINUTES = 120` (replacing `60`m default), added `media_filter: Literal["all", "reel", "carousel"] = "all"` to `build_social_queue()`, and replaced strict `(reel[i], carousel[i])` interleaving with a greedy alternating picker that avoids placing the same `story_id` in adjacent slots whenever another distinct story is available (while keeping 1-story legacy test fixtures working).
  - **`src/meta_uploader/cli.py`**: defaulted `--step-minutes` to `DEFAULT_STEP_MINUTES` (`120`), added `--reels-only` / `--posts-only` flags (mutually exclusive), and emitted `[WARN]` notices when `step_minutes < 120` or when legacy exports overlap `story_id`s across Reels and Posts.
  - Added regression tests `test_export_episode_social_separate_reel_and_post_ids` ([`tests/test_social_export.py`](tests/test_social_export.py)) and `test_build_social_queue_avoids_adjacent_same_story_and_filters` ([`tests/test_meta_uploader.py`](tests/test_meta_uploader.py)).
  - Checked off **`IG-2`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (no pending `P0` or `P1` items remain) and archived `[Entry 136]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_export/cli.py`, `src/meta_uploader/queue.py`, `src/meta_uploader/cli.py`, `tests/test_social_export.py`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Additive optional CLI flags (`--reel-story-ids`, `--post-story-ids`, `--reels-only`, `--posts-only`) and `build_social_queue()` default `step_minutes` raised from `60` to `120`; no JSON manifest or `SocialQueue` schema change.
- **Bugs Fixed**:
  - `build_social_queue()` previously placed Reel and Carousel for the same `story_id` back-to-back in the feed grid at 60-minute spacing; adjacent repeats are now avoided automatically for multi-story exports and Reels/Posts can be exported and scheduled completely separately.
- **Breaking Changes**: None (default `step_minutes` changed from `60` to `120`; callers passing explicit `step_minutes` are unaffected).

---

## [Entry 150] - 2027-01-02 (Instagram Live Audit Doc & `IG-1`: Clean Narrative IG Captions)
- **Feature Added / Modified**:
  - Added [`docs/research/instagram_live_audit_and_plan_2027-01-02.md`](docs/research/instagram_live_audit_and_plan_2027-01-02.md) documenting the live `2027-01-02` comparison of `@news_and_facts_only` vs. `@mewsinsta` and `@brut.india`, recording the two new owner directives (**separate Reels vs. Posts production** and **prioritise viral-ready verified stories**), and breaking work into prioritized roadmap tasks `IG-1`–`IG-6`.
  - Linked the audit doc in [`docs/README.md`](docs/README.md) and added `IG-1`–`IG-6` to [`docs/ROADMAP.md`](docs/ROADMAP.md) (checking off **`IG-1`**).
  - Implemented **`IG-1` (`P1`)**: rewrote `_write_story_caption()` (with `_ensure_sentence()` and `_build_story_hashtags()`) in [`src/social_export/models.py`](src/social_export/models.py) and updated [`src/social_export/shorts.py`](src/social_export/shorts.py) (`format_label="reels"`) and [`src/social_export/carousel.py`](src/social_export/carousel.py) (`format_label="carousel"`):
    - Drops raw unclickable URLs (writes `Source: <source_name>`), `•` bullet prefixes, and `#Shorts` / `#InstagramPost` / `#NewsCarousel` tags (even if legacy callers pass `"Shorts #Reels"`).
    - Builds a concise narrative paragraph (up to 3 unique sentences, preferring `english_text` over `on_screen_text`, skipping exact title duplicates) plus up to 5 deterministic lowercase topic hashtags with `#nafo` prioritized before `#indianews`.
  - Added regression test `test_write_story_caption_clean_instagram_format` in [`tests/test_social_export.py`](tests/test_social_export.py).
  - Archived `[Entry 135]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/research/instagram_live_audit_and_plan_2027-01-02.md` (new), `docs/README.md`, `docs/ROADMAP.md`, `src/social_export/models.py`, `src/social_export/shorts.py`, `src/social_export/carousel.py`, `tests/test_social_export.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`caption.txt` content format updated; `SocialExportReport`, `StoryShortExport`, `StoryPostExport`, and `social_export.json` schemas unchanged).
- **Bugs Fixed**:
  - Instagram captions emitted raw unclickable URLs, robotic 4-bullet lists, and YouTube-only `#Shorts` tags; `_write_story_caption()` now strips URLs and `#Shorts` and emits concise topic-tagged narrative copy.
- **Breaking Changes**: None.

---

## [Entry 149] - 2027-01-02 (Docs: Add `2027-01-02` Log-Audit Bottlenecks to `docs/ROADMAP.md`)
- **Feature Added / Modified**:
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) with the 3 selected findings from the `2027-01-02` production log audit:
    - Promoted **`11.18`** (*tighten Devanagari single-beat retry / per-story fallback*) from `P3` → **`P2`** with `2027-01-02` timing evidence (`118.2s` wasted across 2 failed runs: `fc062ff3cf5a` beat 2 `85.2s`, `73ec543002eb` beat 4 `33.0s`).
    - Added **`14.6` (`P2`)**: populate `api_calls`, `tokens_in`, and `tokens_out` in `logs/run_logs.db` `activity_logs` across Gemini stages (`2027-01-02` recorded `NULL` for all three).
    - Added **`14.7` (`P3`)**: audit the 6 `2027-01-02` `stat_card` number-mismatch warnings (`beat_09`, `beat_13`, `beat_15`, `beat_16`, `beat_40`, `beat_46`) and tighten `check_source_citations()` normalization or prompt guidance.
  - Archived `[Entry 134]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (roadmap and changelog update only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 148] - 2027-01-02 (Visuals: Wikipedia `pageimages`, Commons Busy Retry & Legal/Size Guards)
- **Feature Added / Modified**:
  - Added [`src/visuals/wikimedia.py`](src/visuals/wikimedia.py) (keeping `src/visuals/providers.py` under soft cap per Rule #23) implementing:
    - `search_public_domain_wikimedia()`: queries top `2` English Wikipedia articles via `prop=pageimages`, verifies every `File:` strictly on `commons.wikimedia.org` (never accepting local non-free `en.wikipedia.org` uploads), and falls back to Commons `gsrsearch` with `filetype:bitmap` when `<2` hits survive.
    - `_wikimedia_get_json()`: detects HTTP-200 `cirrussearch-too-busy-error` (and other API errors), retries with backoff (`max_busy_retries=2`), and logs warnings instead of silently returning `0` results.
    - `_effective_commons_dims()` & `_parse_commons_page()`: validates native `width`/`height` (blocking Wikimedia `iiurlwidth=1920` upscales of tiny originals and short downscaled panoramas), rejects `NonFree=true` and `Restrictions` (`trademarked`, `insignia`), warns on `personality`, and formats `AttributionRequired` `Artist`/`Credit` bylines onto `license_name`.
  - Updated [`src/visuals/providers.py`](src/visuals/providers.py) (re-exporting Wikimedia helpers and calling `search_public_domain_wikimedia()` in `fetch_remote_candidates()`) and [`src/visuals/__init__.py`](src/visuals/__init__.py).
  - Fixed `should_try_public_domain()` in [`src/visuals/relevance.py`](src/visuals/relevance.py) to run `_PROPER_NOUN_RE` per field (preferring `visual_query`), deduplicate tokens, and cap queries at `4` words.
  - Added [`tests/test_visuals_wikimedia.py`](tests/test_visuals_wikimedia.py) covering all 4 fixes; updated [`GUIDE.md`](GUIDE.md) (`29` → `30` test files + `wikimedia.py`), recorded durable gotchas in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 133]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/wikimedia.py` (new), `src/visuals/providers.py`, `src/visuals/__init__.py`, `src/visuals/relevance.py`, `tests/test_visuals_wikimedia.py` (new), `GUIDE.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: No manifest/config schema change (`StockCandidate.license_name` now appends `— by <artist/credit>` for attribution-required Commons files, matching Openverse format). `src/visuals/providers.py` continues re-exporting `WIKIMEDIA_USER_AGENT` and `_search_wikimedia_commons`.
- **Bugs Fixed**:
  - Wikimedia Commons HTTP-200 `cirrussearch-too-busy-error` was silently swallowed as `0` hits.
  - `should_try_public_domain()` concatenated adjacent Title-Cased fields (`chapter_title + on_screen_headline + visual_query`) into unmatchable queries returning PDF/DjVu scans.
  - `_search_wikimedia_commons()` checked upscaled `thumbwidth`/`thumbheight` instead of native `width`/`height`, allowing sub-`800×600` images (e.g., `344×206`, `848×450`) past the size filter.
  - Missing `extmetadata` checks for `NonFree`, `Restrictions` (`trademarked`/`insignia`/`personality`), and `Artist`/`Credit` attribution.
- **Breaking Changes**: None.

---

## [Entry 147] - 2027-01-02 (Docs: Codify Efficiency-by-Design Rules for Future Code)
- **Feature Added / Modified**:
  - Added TL;DR #11, Golden Rule #24 (**Efficiency-by-Design for New Code**), and a Step 3 lifecycle reminder in [`AGENTS.md`](AGENTS.md) requiring future features, stages, and CLIs to adopt the Phase 14 efficiency patterns (offloaded CLI digests/ops, compact `[SUMMARY]` output via `src/cli_summary.py`, atomic caching & incremental reruns, batched multimodal/LLM calls with fail-closed isolation, and offline validation before paid API spend).
  - Added a concise **Efficiency & Agent-Offloading Patterns** subsection to [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) mapping each rule directly to the reusable helper modules (`src/cli_summary.py`, `src/episode_ops.py`, `src/patch_helper.py`, `src/review_pack.py`, `src/doctor.py`, `src/script_check.py`, `src/assembler/chapter_cache.py`, `src/visual_qa.py`, `src/visual_qa_batch.py`) and linking [`docs/AGENT_EFFICIENCY_PLAN.md`](docs/AGENT_EFFICIENCY_PLAN.md).
  - Added an efficiency check bullet under Step 3 (**Edit Surgically**) in [`.agents/skills/slice-workflow/SKILL.md`](.agents/skills/slice-workflow/SKILL.md).
  - Archived `[Entry 132]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `AGENTS.md`, `docs/CURRENT_STATE.md`, `.agents/skills/slice-workflow/SKILL.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation and agent directive updates only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 146] - 2027-01-02 (F38 & F39: Non-Interactive Hinglish Approval Guard & `script.json` Overwrite Protection)
- **Feature Added / Modified**:
  - **`F38` (`P1`)** ([`src/scriptwriter/review.py`](src/scriptwriter/review.py)): extracted `_check_script_hinglish()` and enforced it in the non-interactive `approve_script(..., approve=True)` (`--review --approve`) path (raising `ValueError` without mutating `script.json`), while reusing the helper in the interactive `[a]pprove` loop. Explicit `en_audio_en_text` mode remains exempt.
  - **`F39` (`P2`)** ([`src/scriptwriter/generation.py`](src/scriptwriter/generation.py), [`src/scriptwriter/__init__.py`](src/scriptwriter/__init__.py)): added `_script_sha_path()` (`script.json.sha256` sidecar), `_guard_existing_script()`, and `force: bool = False` on `generate_script_and_metadata()` (plus `--force` CLI flag). Refuses to overwrite an approved, edited, unparseable, or pre-existing (no sidecar) `script.json` *before* calling Gemini, while still allowing unapproved, unedited drafts to regenerate cleanly.
  - Added regression tests in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py): `test_f38_non_interactive_approve_rejects_non_hinglish`, `test_f39_generate_script_guards_approved_and_edited_unless_force`, and `test_f39_cli_passes_force_flag`.
  - Checked off **`F38`** and **`F39`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (no pending `P0` or `P1` tasks remain) and archived `[Entry 131]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/review.py`, `src/scriptwriter/generation.py`, `src/scriptwriter/__init__.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `generate_script_and_metadata()` adds optional `force: bool = False`; Stage 2 CLI adds `--force` and writes `output/YYYY-MM-DD/script.json.sha256` sidecar alongside `script.json` (no `EpisodeScript` JSON schema change).
- **Bugs Fixed**:
  - `F38`: `approve_script(..., approve=True)` bypassed `check_hinglish_narration()`, allowing Devanagari or pure-English narration to be approved non-interactively.
  - `F39`: Re-running Stage 2 silently overwrote approved or human-edited `script.json` files without confirmation or `--force`.
- **Breaking Changes**: None (regenerating an approved, edited, or legacy `script.json` without a `.sha256` sidecar now requires `--force`).

---

## [Entry 145] - 2027-01-02 (Docs: Redesign `docs/ROADMAP.md` to Group Tasks by Priority Only)
- **Feature Added / Modified**:
  - Redesigned [`docs/ROADMAP.md`](docs/ROADMAP.md) to remove all phase headings and labels, grouping every pending and completed task/subtask strictly under **`P0`**, **`P1`**, **`P2`**, and **`P3`** (with `### Pending` first and `### Completed` underneath each priority tier).
  - Normalized missing checkboxes (`F32`, `F33`, `F34`, `F21`, `F22`, `F23`), placed mixed-priority subtasks under their exact tier (surfacing `F38` as the sole pending `P1` task and moving `F42` completed under `P2`), and preserved all finding IDs, benchmark notes, and unscoped ideas.
  - Updated 1-line `ROADMAP.md` descriptions in [`GUIDE.md`](GUIDE.md), [`README.md`](README.md), [`docs/README.md`](docs/README.md), and [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) from "phased" to "priority-grouped" / "prioritized", and archived `[Entry 130]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `GUIDE.md`, `README.md`, `docs/README.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation reorganization only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 144] - 2027-01-01 (Phase 14 Task 14.5: Compact `[SUMMARY]` Blocks Across All 7 Stage CLIs)
- **Feature Added / Modified**:
  - Added [`src/cli_summary.py`](src/cli_summary.py) with `format_stage_summary()` and `print_stage_summary()` emitting a uniform 5–6 line `[SUMMARY]` stdout block (`stage`, `status`, `duration`, `date`, `counts`, `warnings`, `artifact`, `next`).
  - Wired `print_stage_summary()` into all 7 stage CLI `main()` entrypoints (preserving existing single-line prints): [`src/gather/cli.py`](src/gather/cli.py), [`src/scriptwriter/__init__.py`](src/scriptwriter/__init__.py), [`src/tts/__init__.py`](src/tts/__init__.py), [`src/visuals/__init__.py`](src/visuals/__init__.py), [`src/assembler/__init__.py`](src/assembler/__init__.py), [`src/qa/cli.py`](src/qa/cli.py), and [`src/social_export/cli.py`](src/social_export/cli.py).
  - Added [`tests/test_cli_summary.py`](tests/test_cli_summary.py) verifying line count/format and `gather`/`qa` CLI emission.
  - Checked off **Task 14.5** (completing **Phase 14**) in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) (`28` → `29` test files + `cli_summary.py`), and archived `[Entry 129]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/cli_summary.py` (new), `src/gather/cli.py`, `src/scriptwriter/__init__.py`, `src/tts/__init__.py`, `src/visuals/__init__.py`, `src/assembler/__init__.py`, `src/qa/cli.py`, `src/social_export/cli.py`, `tests/test_cli_summary.py` (new), `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (additive stdout summary block on stage CLIs only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 143] - 2027-01-01 (Phase 14 Task 14.4: Lean Production Runbook & `CURRENT_STATE.md` Slimming)
- **Feature Added / Modified**:
  - Updated [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md) to separate **Production Chat Mode (Lean Coordinator)** from Development Slice Mode, adding a copy-paste **Runbook Quick Card** (`pipeline doctor`, `patch_helper script check`, `patch_helper episode digest`, `review_pack`, `patch_helper audio anomalies`, `patch_helper visual swap`, `--only-chapters` / `--reuse-chapters`) and a **Subagent Delegation Pattern** table (Fact-Check Reviewer, Visual QA Inspector, Audio Spot-Checker, Failure Debugger) with the strict mutation serialization rule.
  - Split [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) line 73 (`2,945` chars) into 5 focused per-concern sub-bullets (local FTS5 relevance, stock API priority/rate limits, Wikimedia PD & reuse cap, Openverse, and Vision QA fail-closed + `src/visual_qa_batch.py` batching), preserving every gotcha verbatim.
  - Checked off **Task 14.4** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 128]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `.agents/skills/daily-news-runbook/SKILL.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation and runbook workflow update only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 142] - 2027-01-01 (Phase 14 Task 14.3 Complete: Batched 2x2 Grid Vision QA)
- **Feature Added / Modified**:
  - Added [`src/visual_qa_batch.py`](src/visual_qa_batch.py) (`384` lines; kept `src/visual_qa.py` untouched per Rule 23) implementing `BatchCandidate`, `build_vision_grid()` (1024×1024 JPEG with separate 32px header strips so `TL`/`TR`/`BL`/`BR` labels never cover corner watermarks), `check_visuals_batch_with_gemini()`, and `evaluate_batch_with_gate()` (heuristics → two-tier cache lookup → dedup by `(sha256, norm_query)` → single-image delegation for 1 item or 2–4 item batched Gemini calls sharing `VisionGate` pacing, breaker, model fallback chain, and atomic two-tier cache persistence).
  - Strictly fail-closed per slot: missing or duplicate slots return `source="vision_unavailable"`, never get cached in either tier, and never ban assets in `catalog.db`, while valid sibling slots are still preserved and cached.
  - Wired batched evaluation into [`src/visuals/resolver.py`](src/visuals/resolver.py) via `_apply_visual_qa_verdict()` and `_select_verified_local_record()` across local pool lookup (Step 1), remote download batches (Step 2), and cross-story fallback (Step 3) whenever `isinstance(vision_checker, VisionGate)`; custom test/mock callables keep the exact single-item path untouched.
  - Added [`tests/test_visual_qa_batch.py`](tests/test_visual_qa_batch.py) (`6/6` passed) verifying grid bounds, 4-to-1 batch call + two-tier cache reuse, missing/duplicate slot fail-closed isolation, outage + intrinsic watermark short-circuiting, single-item delegation, and resolver batching.
  - Checked off **Task 14.3** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) (`27` → `28` test files + new modules), and archived `[Entry 127]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visual_qa_batch.py` (new), `src/visuals/resolver.py`, `tests/test_visual_qa_batch.py` (new), `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (uses existing `logs/vision_qa_cache.json` two-tier format and `VisualsManifest` counters; `vision_qa_checked` continues counting unique images verified).
- **Bugs Fixed**: None (performance optimization cutting `visuals` Gemini Vision calls and 5s pacing delays up to ~75% while preserving fail-closed semantics).
- **Breaking Changes**: None.

---

## [Entry 141] - 2027-01-01 (Phase 14 Task 14.3 Partial: `pipeline doctor` & `patch_helper script check`)
- **Feature Added / Modified**:
  - Added [`src/doctor.py`](src/doctor.py) (`436` lines) and wired `python -m src.pipeline doctor [--date YYYY-MM-DD] [--offline] [--json]` into [`src/pipeline/stages.py`](src/pipeline/stages.py) (`VALID_TARGETS`) and [`src/pipeline/cli.py`](src/pipeline/cli.py): read-only preflight check covering API keys (without printing secrets), optional HTTP reachability probes (`unsplash`, `pixabay`, `pexels` when not in `low_priority_providers`, `meta_ig` quota with token redaction), stale `logs/run_logs.db` `running` rows (`>120` min), `output/` disk usage (`warn >= 2048 MB`), and `run.json` / `script.json` resume state. Exits `0` when no `error`, `1` otherwise.
  - Added [`src/script_check.py`](src/script_check.py) (`238` lines) and wired `python -m src.patch_helper script check [--date YYYY-MM-DD] [--output-dir ...] [--max-hook-words 10] [--json]` into [`src/patch_helper.py`](src/patch_helper.py) (`477` lines): reuses `verify_script_grounding()`, `check_hinglish_narration()`, `_DEVANAGARI_RE`, and `check_reel_hook_words()`, and pairs numeric/currency/unit claims from beats against `StoryItem.title` + `summary_text` (comma-tolerant) with short source snippets and explicit `unverified_numbers` warnings.
  - Added unit tests [`tests/test_doctor.py`](tests/test_doctor.py) and [`tests/test_script_check.py`](tests/test_script_check.py); verified live against `output/2027-01-01/` (`doctor --offline` surfaced `4620.5 MB` in `output/`; `script check` matched `34/34` claims with `0` errors).
  - Checked off the `doctor` and `script check` subtasks under **Task 14.3** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (batched `2×2` grid Vision QA remains pending), updated [`GUIDE.md`](GUIDE.md) (`25` → `27` test files + new modules), and archived `[Entry 126]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/doctor.py` (new), `src/script_check.py` (new), `src/pipeline/stages.py`, `src/pipeline/cli.py`, `src/patch_helper.py`, `tests/test_doctor.py` (new), `tests/test_script_check.py` (new), `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Adds `doctor` target (`--offline`, `--json`) to `python -m src.pipeline` and `script check` subcommand to `python -m src.patch_helper`.
- **Bugs Fixed**: Caught during testing that `StoryItem` stores article body text in `summary_text` (not `summary`/`full_text`); updated `_story_corpus()` in `src/script_check.py` to match the real schema.
- **Breaking Changes**: None.

---

## [Entry 140] - 2027-01-01 (Phase 14 Task 14.2: Incremental Chapter Cache & Two-Tier Vision QA Cache)
- **Feature Added / Modified**:
  - **Task 14.2a (`P1` — Content-Hashed Chapter Cache)**:
    - Added [`src/assembler/chapter_cache.py`](src/assembler/chapter_cache.py) (keeping `src/assembler/render.py` untouched per Rule 23) with `parse_only_chapters()`, `compute_chapter_hash()` (SHA-256 over video/encoder/theme/template, slot duration, visual asset file bytes, and visual beat fields excluding audio/SRT-only `narration`/`tts_text`/`caption_text`), atomic `render/chapter_hashes.json` persistence, and `render_chapters_with_cache()`.
    - Wired `--reuse-chapters` and `--only-chapters ch_00,ch_03` into [`src/assembler/__init__.py`](src/assembler/__init__.py) (`assemble_episode()`, `main()`) and [`src/pipeline/`](src/pipeline/__init__.py) (`cli.py`, `stages.py`, `__init__.py`), forwarding kwargs only when set so fake test runners remain compatible. Always saves `chapter_hashes.json` on full renders, reuses unchanged MP4s on `--reuse-chapters`, and preserves untouched segments (rendering only missing ones) on `--only-chapters`.
  - **Task 14.2b (`P1` — Two-Tier Vision QA Cache)**:
    - Upgraded `VisionGate` in [`src/visual_qa.py`](src/visual_qa.py) to store two tiers in atomic `logs/vision_qa_cache.json`: *intrinsic* (`intrinsic|{model}|{sha256}`) recording `has_watermark`, `is_mockup_or_cartoon`, and factual `description` (short-circuits watermark/cartoon rejections across *all* queries), and *topic* (`topic|{model}|{sha256}|{norm_query}`, dropping `on_screen_text`) so reused stock photos hit cache regardless of headline wording. Preserves fail-closed contract: `vision_unavailable` is never cached and never triggers `mark_rejected()`.
  - Added [`tests/test_chapter_cache.py`](tests/test_chapter_cache.py) and updated [`tests/test_visual_qa_fail_closed.py`](tests/test_visual_qa_fail_closed.py) (`test_two_tier_cache_ignores_headline_and_precedes_breaker`, `test_intrinsic_defect_short_circuits_across_queries`).
  - Checked off **Task 14.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) (`24` → `25` test files + `chapter_cache.py`), updated [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) Vision QA cache note, and archived `[Entry 125]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/assembler/chapter_cache.py` (new), `src/assembler/__init__.py`, `src/pipeline/stages.py`, `src/pipeline/__init__.py`, `src/pipeline/cli.py`, `src/visual_qa.py`, `tests/test_chapter_cache.py` (new), `tests/test_visual_qa_fail_closed.py`, `GUIDE.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New `output/YYYY-MM-DD/render/chapter_hashes.json` manifest; new `--reuse-chapters` and `--only-chapters` flags on `python -m src.assembler` and `python -m src.pipeline`. `logs/vision_qa_cache.json` now uses `intrinsic|` and `topic|` keys (dropping `on_screen_text`).
- **Bugs Fixed**: Caught during testing that `ScriptBeat` auto-populates `tts_text` and `caption_text` from `narration`; excluded all three audio/SRT-only fields from `compute_chapter_hash()` so narration wording edits without duration changes do not falsely invalidate rendered chapter pixels.
- **Breaking Changes**: None (legacy flat `logs/vision_qa_cache.json` keys simply miss once and repopulate into the two-tier format).

---

## [Entry 139] - 2027-01-01 (Phase 14 Task 14.1: `src/review_pack.py` & `patch_helper` Episode Ops)
- **Feature Added / Modified**:
  - Added [`src/review_pack.py`](src/review_pack.py) (`python -m src.review_pack --date YYYY-MM-DD [--only-chapters ch_00,ch_03]`) automating `AGENTS.md` Rule #22: extracts 1 mid-beat frame per beat plus card/photo boundary cut frames (`CUT prev_beat>beat`) via fast `ffmpeg` input seeking, draws color-coded borders (green=photo/entity, yellow=fallback card, red=hold `>5.5s`, cyan=cut) and compact tile labels, stitches paginated PNG contact sheets, and writes compact `review/review_digest.md` (or `patch_digest.md`).
  - Added [`src/episode_ops.py`](src/episode_ops.py) and wired thin CLI subcommands into [`src/patch_helper.py`](src/patch_helper.py) (keeping all modules `<460` lines):
    - `episode digest --date ... [--stage gather|script|visuals|qa|all]`: compact Markdown summary (~35 lines, ~2.5 KB vs ~546 KB raw JSON on `2027-01-01`).
    - `visual swap --date ... --beat ... --replace-with card|<provider_key> [--ban-current --reason ...]`: atomically updates `visuals/visuals.json`, optionally marks old asset rejected in `catalog.db`, re-renders card PNG when `card`, checks zero-AI image gaps, and prints the owning `chapter_id`.
    - `audio anomalies --date ... [--long-hold-sec 5.5]`: flags CPS outliers (`0.66–1.65×` median CPS) and long visual holds.
  - Added unit tests [`tests/test_review_pack.py`](tests/test_review_pack.py) and [`tests/test_episode_ops.py`](tests/test_episode_ops.py); verified live against `output/2027-01-01/`.
  - Checked off **Task 14.1** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) (`22` → `24` test files + new modules), and archived `[Entry 124]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/review_pack.py` (new), `src/episode_ops.py` (new), `src/patch_helper.py`, `tests/test_review_pack.py` (new), `tests/test_episode_ops.py` (new), `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: No manifest/config schema changes; adds `python -m src.review_pack` and new `patch_helper` subcommands (`episode digest`, `visual swap`, `audio anomalies`).
- **Bugs Fixed**: None (new operator automation eliminating ad-hoc `ffmpeg` contact sheets and raw `408 KB` JSON reads).
- **Breaking Changes**: None.

---

## [Entry 138] - 2027-01-01 (Docs: Agent Efficiency Plan, Phase 14 Roadmap & `GUIDE.md` Test Count Sync)
- **Feature Added / Modified**:
  - Added [`docs/AGENT_EFFICIENCY_PLAN.md`](docs/AGENT_EFFICIENCY_PLAN.md) documenting data-backed findings from the repo (`src/`: `81` files / `23,342` lines; `tests/`: `22` files / `14,089` lines; `stories.json`: `407.7 KB`; `docs/CURRENT_STATE.md` line 73: `2,945` chars) and `logs/run_logs.db` (`visuals` avg `437.2s` / max `1,092.8s`, `render` `3×` on `2027-01-01`, `script` `7/15` failed, `29 min` pre-render gap), plus prioritized improvements across operator scripts (`review_pack`, `patch_helper` extensions, `--only-chapters` render, `pipeline doctor`), subagent delegation, context slimming, and Vision QA caching/batching.
  - Linked `AGENT_EFFICIENCY_PLAN.md` in [`docs/README.md`](docs/README.md) and added **Phase 14 (`Tasks 14.1–14.5`, `P1`–`P3`)** to [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Synced [`GUIDE.md`](GUIDE.md) test-file count (`21` → `22`, adding `test_visual_entities.py` from `0493b3e`).
  - Archived `[Entry 123]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/AGENT_EFFICIENCY_PLAN.md` (new), `docs/README.md`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation & roadmap planning slice only; zero code changes).
- **Bugs Fixed**: Synced stale `GUIDE.md` test count (`21` → `22`).
- **Breaking Changes**: None.

---

## [Entry 137] - 2027-01-01 (Phase 12 Task 12.7: `F41` Bidirectional Photo Reuse & `F43`/`F42` Zero-AI Image-Gap Gate)
- **Feature Added / Modified**:
  - **`F41`** ([`src/visuals/resolver.py`](src/visuals/resolver.py)): added `_asset_reuse_key()` and `_backfill_same_story_cards()` second pass in `resolve_visuals_for_episode()` so early photo-eligible `local_card` beats borrow verified photos from *any* beat in the same story while enforcing `MAX_SAME_STORY_ASSET_USES = 2` and avoiding back-to-back repeats whenever another eligible asset exists; intentional `stat_card`/`intro`/`outro` remain untouched. Deferred fallback `render_beat_card()` until after backfill to avoid wasted renders.
  - **`F43` & `F42`**:
    - Added configurable thresholds to `VisualsConfig` ([`src/config_loader.py`](src/config_loader.py)) and [`config/channel.yaml`](config/channel.yaml): `max_opening_card_sec: 5.0` (zero exemptions), `max_consecutive_card_sec: 6.0`, and `max_non_photo_share_pct: 10.0` (intentional `stat_card` and `intro`/`outro` exempt from consecutive/share limits).
    - Added [`src/qa/image_gaps.py`](src/qa/image_gaps.py) (`estimate_beat_durations()`, `evaluate_image_gaps()`, `check_image_gaps()`), re-exported from [`src/qa/__init__.py`](src/qa/__init__.py), wired into `run_prepublish_qa()` ([`src/qa/cli.py`](src/qa/cli.py)), and removed the narrow `stock_photo`-only warning from [`src/qa/content.py`](src/qa/content.py) (all photo-eligible fallbacks now populate `details["fallback_beat_ids"]` and warnings).
    - Wired fail-closed post-`visuals` validation into `_run_visuals()` ([`src/pipeline/stages.py`](src/pipeline/stages.py), passing fresh `assets=assets` so a stale `manifest.json` from a prior render is never read) and `python -m src.visuals` CLI ([`src/visuals/__init__.py`](src/visuals/__init__.py)).
  - Added regression tests in [`tests/test_visuals.py`](tests/test_visuals.py) (`test_f41_second_pass_backfills_early_cards_with_cap_and_no_adjacent`), [`tests/test_qa.py`](tests/test_qa.py) (opening limit, consecutive limit + `F42` `headline_card` warning, share limit + `stat_card`/`outro` exemption, post-`visuals` hard-fail with estimated durations; updated `run_prepublish_qa` check list), [`tests/test_config_loader.py`](tests/test_config_loader.py), and updated `_make_disk_writing_runners()` in [`tests/test_pipeline.py`](tests/test_pipeline.py) to emit a schema-valid `VisualsManifest`.
  - Checked off **Task 12.7** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 122]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/visuals/resolver.py`, `src/visuals/__init__.py`, `src/qa/image_gaps.py` (new), `src/qa/content.py`, `src/qa/cli.py`, `src/qa/__init__.py`, `src/pipeline/stages.py`, `tests/test_visuals.py`, `tests/test_qa.py`, `tests/test_config_loader.py`, `tests/test_pipeline.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VisualsConfig` adds `max_opening_card_sec` (`5.0`), `max_consecutive_card_sec` (`6.0`), and `max_non_photo_share_pct` (`10.0`). `run_prepublish_qa()` now returns 5 checks (adds `"image_gaps"`). `_run_visuals()` and `python -m src.visuals` now fail closed on image-gap violations before rendering.
- **Bugs Fixed**:
  - `F41`: Forward-only same-story reuse left early story beats as text cards even when later beats found verified photos.
  - `F42`: Fallback warnings covered `stock_photo` beats only, missing `headline_card`/`quote_card`/`chapter_card` story fallbacks.
  - `F43`: Episodes lacked a deterministic zero-AI gate on opening/consecutive/total non-photo durations; caught and fixed during testing that `_run_visuals()` must pass `assets=assets` to avoid reading a stale `manifest.json` on re-runs.
- **Breaking Changes**: None (new QA check hard-fails episodes exceeding configured opening/consecutive/non-photo thresholds).

---




































