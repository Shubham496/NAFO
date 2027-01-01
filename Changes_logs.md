# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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

## [Entry 136] - 2027-01-01 (Docs: Validate `F1`–`F43` Code Review Findings Against `dev` & Update Roadmap)
- **Feature Added / Modified**:
  - Audited all 43 findings (`F1`–`F43`) in `NAFO code review findings – Findings.md` directly against `dev` @ `4b9ab90` (accounting for the `src/gather/`, `src/qa/`, `src/social_export/`, and `src/meta_uploader/` package splits).
  - Confirmed **fixed on `dev`**: `F1`–`F15`, `F24`–`F29`, and `F35`–`F37` (including `F2` retry/halt, `F3` tombstones, `F4` R2 ETag merge, `F7` non-zero exit, `F8` container poll retry, `F9` review gate across YT/IG/social, `F10` `--max-per-run 2`, `F24` word-boundary blocking, `F25` feed error logging & overwrite guard, `F26` IST/future timestamp checks, `F27`–`F28` batch metadata & single-story retry, `F29` blank-field fallbacks, and `F35`–`F37` review edit safety).
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md):
    - Added **Task 11.19 (`P1` — `F38`, `F39`, `F40`)**: non-interactive `--approve` Hinglish check (`P1`), overwrite guard/`--force` (`P2`), and `--stories` `1..10` validation (`P3`).
    - Added **Task 12.7 (`P1` — `F41`, `F42`, `F43`)**: two-pass same-story photo reuse (`P1`), expanded fallback QA (`P2`), and deterministic no-AI image-gap gate (`P1`), plus unscoped owner ideas.
    - Added minor `F25` empty-new-file edge case (`P3`) under **Task 11.18**, updated stale module paths (`src/qa.py` → `src/qa/content.py`, `src/gather.py` → `src/gather/cli.py`), converted Task 11.8/11.9/11.18 bullets to checkboxes, and refreshed drifted line counts in Task 12.6 (`resolver.py` `842`, `relevance.py` `710`, `providers.py` `648` moved to `12.6b`).
  - Archived `[Entry 121]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation/roadmap validation only; zero code changes).
- **Bugs Fixed**: None (cataloged validated open findings; confirmed zero pending `P0` blockers).
- **Breaking Changes**: None.

---

## [Entry 135] - 2027-01-01 (Phase 11 Task 11.15 `F29`: Deterministic Fallbacks for Blank `outro_on_screen` & `visual_query`)
- **Feature Added / Modified**:
  - Updated `assemble_episode_script()` in [`src/scriptwriter/validation.py`](src/scriptwriter/validation.py) with module logger warnings and deterministic fallbacks so blank Gemini fields no longer abort the entire script run:
    - Blank `visual_query` on a `stock_photo` beat now falls back to `story_draft.chapter_title.strip() or story.title.strip()`.
    - Blank `outro_on_screen` now falls back to `f"Subscribe to {channel.name}"`.
  - Added regression test `test_assemble_f29_fallbacks_for_blank_outro_and_visual_query()` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) covering blank `outro_on_screen`, blank `visual_query` with chapter title fallback, and blank `visual_query` + blank `chapter_title` falling back to `story.title`.
  - Checked off **`F29`** under **Task 11.15** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (`F30` P2 and `F31` P3 remain pending) and archived `[Entry 120]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/validation.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (manifest/schema unchanged; `assemble_episode_script()` now emits warning logs when applying `F29` fallbacks).
- **Bugs Fixed**:
  - `F29`: Blank/whitespace `outro_on_screen` or `stock_photo` `visual_query` emitted by Gemini previously failed Pydantic validation (`card.headline` / `stock_query` non-blank constraints) and aborted the full script generation run.
- **Breaking Changes**: None.

---

## [Entry 134] - 2027-01-01 (Phase 12 Task 12.6a: Split `src/qa.py` into `src/qa/` Package)
- **Feature Added / Modified**:
  - Split [`src/qa.py`](src/qa/) (`1,007` lines — last remaining `src/` file ≥1,000 lines) into a cohesive sibling package following `AGENTS.md` Rule 23 (all submodules `<420` lines), completing **Task 12.6a**:
    - `src/qa/models.py` (`67` lines): `StreamProbeInfo`, `LoudnessMetrics`, `QaCheckResult`, `PrePublishQaReport`, and callback aliases.
    - `src/qa/media.py` (`385` lines): `ffmpeg` stream/FPS/decode probing (`_FPS_RE`), `ebur128` loudness measurement, companion artifact checks, `check_stream_integrity()`, and `check_loudness_range()`.
    - `src/qa/content.py` (`416` lines): word/digit number parsing, `_check_stat_card_numbers()`, `check_duration_sanity()`, and `check_source_citations()`.
    - `src/qa/cli.py` (`165` lines): `run_prepublish_qa()`, `format_qa_report()`, `build_arg_parser()`, and CLI `main()`.
    - `src/qa/__init__.py` (`90` lines) & `src/qa/__main__.py` (`8` lines): full backwards-compatible facade re-exports (`__all__`) and `python -m src.qa` entrypoint.
  - Checked off `src/qa.py` and **Task 12.6a** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) Resource Map, and archived `[Entry 119]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/qa.py` (deleted), `src/qa/{__init__,__main__,models,media,content,cli}.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Pure structural refactor; all existing imports (`from src.qa import ...`) and `python -m src.qa` CLI usage remain unchanged.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 133] - 2027-01-01 (Phase 12 Task 12.6a: Split `src/social_export.py` into `src/social_export/` Package)
- **Feature Added / Modified**:
  - Split [`src/social_export.py`](src/social_export/) (`1,028` lines — largest remaining `src/` file) into a cohesive sibling package following `AGENTS.md` Rule 23 (all submodules `<360` lines):
    - `src/social_export/models.py` (`164` lines): export schemas, constants, `extract_story_groups()`, `_write_story_caption()`, `_parse_story_ids()`, and `_merge_social_report()`.
    - `src/social_export/shorts.py` (`339` lines): `_select_beats_for_shorts_cap()`, WAV silence helpers, `_build_shorts_outro_beat()`, and `export_story_short()`.
    - `src/social_export/carousel.py` (`356` lines): slide footer, photo/stat/source carousel renderers, and `export_story_carousel()`.
    - `src/social_export/cli.py` (`215` lines): `export_episode_social()` concurrent orchestrator and CLI `main()`.
    - `src/social_export/__init__.py` (`69` lines) & `src/social_export/__main__.py` (`8` lines): full backwards-compatible facade re-exports (`__all__`) and `python -m src.social_export` entrypoint.
  - Checked off `src/social_export.py` under **Task 12.6a** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) Resource Map, and archived `[Entry 118]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_export.py` (deleted), `src/social_export/{__init__,__main__,models,shorts,carousel,cli}.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Pure structural refactor; all existing imports (`from src.social_export import ...`) and `python -m src.social_export` CLI usage remain unchanged.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 132] - 2027-01-01 (Cleanup: Output Caches, Obsolete Docs & Doc Index Sync)
- **Feature Added / Modified**:
  - **Code audit**: Verified `flake8 src tests` clean (0 issues), all 13 top-level `src/` modules actively referenced, and `pytest` baseline **188/188 passed**.
  - **Output cleanup (`1,806.13 MB` freed; `6,426.64 MB` → `4,620.51 MB`)**: Deleted git-ignored benchmark/test directories (`output/2026-12-31-pd-test`, `output/2026-12-31-pd-test-2`, `output/india-image-benchmark`) and intermediate `render/` folders across `output/2026-12-26` through `output/2027-01-01` while preserving all `final.mp4`, `audio/`, `social/`, `visuals/`, manifests, and `design_kit/`.
  - **Docs cleanup**: Removed completed/superseded docs (`docs/CRITICAL_REVIEW.md`, `docs/NAFO redesign.html`, `docs/tasks/NAFO Video Review 26 December 2026.txt`, `docs/tasks/TASK_structure_and_hinglish_fixes.md`) and updated broken/stale references in [`docs/DESIGN_GUIDE.md`](docs/DESIGN_GUIDE.md), [`docs/README.md`](docs/README.md), and [`GUIDE.md`](GUIDE.md) (`19` → `21` test files, adding `test_video_review.py` and `test_visual_qa_fail_closed.py`). Kept `docs/visuals_workflow.md` (committed with its `docs/README.md` link), `docs/archive/`, `docs/tasks/TASK_efficiency.md`, and `docs/tasks/nafo_reels_improvement_tasks.md`.
  - Archived `[Entry 117]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `GUIDE.md`, `docs/README.md`, `docs/DESIGN_GUIDE.md`, `docs/visuals_workflow.md`, `docs/CRITICAL_REVIEW.md` (deleted), `docs/NAFO redesign.html` (deleted), `docs/tasks/NAFO Video Review 26 December 2026.txt` (deleted), `docs/tasks/TASK_structure_and_hinglish_fixes.md` (deleted), `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (cleanup & documentation sync only).
- **Bugs Fixed**: Removed dead links to deleted docs and synced `GUIDE.md` test-file count (`19` → `21`).
- **Breaking Changes**: None.

---

## [Entry 131] - 2027-01-01 (Close Phase 13 Task 13.1 `P0`: Verified Account Recovery & Cleared `P0` Gate)
- **Feature Added / Modified**:
  - Closed **Task 13.1 (`P0`)** in [`docs/ROADMAP.md`](docs/ROADMAP.md) after confirming the `2026-12-31` outage was a temporary Meta account pause (no `META_PAGE_ACCESS_TOKEN` regeneration required).
  - Read-only live verification passed (`GET /content_publishing_limit` HTTP `200`, `quota_usage=20/100`, `IG_ME` HTTP `200`, R2 media HTTP `200`, `2027-01-01` publishing resumed cleanly through `17:00 UTC`). Per owner decision, left all 13 failed `2026-12-31` items untouched on R2 to age out under automatic retention (`7d` media / `30d` record).
  - Archived `[Entry 116]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved). Zero pending `P0` tasks remain in `docs/ROADMAP.md`.
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (docs/roadmap closure only).
- **Bugs Fixed**: None (live recovery confirmed; code fix shipped in `[Entry 130]`).
- **Breaking Changes**: None (note: `main` still awaits explicit owner approval to merge `dev` → `main` so GitHub Actions picks up `[Entry 128]` and `[Entry 130]`).

---

## [Entry 130] - 2027-01-01 (Phase 13 Task 13.1 Code Fix: Log Redacted Meta Graph API Error Bodies)
- **Feature Added / Modified**:
  - Added `_MAX_ERROR_BODY_CHARS = 1000` and `_format_error_detail(exc, secret="")` in [`src/meta_uploader/models.py`](src/meta_uploader/models.py) to redact secrets and append collapsed HTTP response bodies (`| response=...`) for `httpx.HTTPStatusError` without duplicating when already attached.
  - Added `_raise_for_graph_status(resp, secret="")` in [`src/meta_uploader/graph.py`](src/meta_uploader/graph.py) (replacing all 10 raw `resp.raise_for_status()` calls across Facebook and Instagram API calls) using `from None` so tracebacks never expose unredacted token URLs while preserving `httpx.HTTPStatusError`, `.request`, and `.response`.
  - Switched the Graph API / scheduling / publishing `except` handlers in [`src/meta_uploader/queue.py`](src/meta_uploader/queue.py) from `_redact_secret(str(exc), ...)` to `_format_error_detail(exc, ...)` so even raw `HTTPStatusError` exceptions from outside `graph.py` surface redacted response bodies in logs and `social_queue.json`.
  - Added regression tests `test_graph_api_http_error_includes_redacted_response_body` and `test_format_error_detail_appends_body_for_raw_http_status_error` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Checked off the code-fix sub-item of **Task 13.1 (`P0`)** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (owner `META_PAGE_ACCESS_TOKEN` regeneration and R2 recovery remain `[ ]`), noted the gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 115]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/models.py`, `src/meta_uploader/graph.py`, `src/meta_uploader/queue.py`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Internal helpers `_format_error_detail()` (`models.py`) and `_raise_for_graph_status()` (`graph.py`); `models.py` now imports `httpx` (already part of minimal CI deps in `.github/workflows/social_publish.yml`).
- **Bugs Fixed**:
  - Generic `httpx.HTTPStatusError` messages (e.g., `400 Bad Request`) previously hid Meta Graph API JSON error payloads (`error.type`, `error.code`, `error.message`, `fbtrace_id`) during CI failures like `OAuthException` code `190`.
- **Breaking Changes**: None (note: `dev` → `main` remains blocked until Task 13.1's owner token refresh and R2 recovery sub-items are completed).




---
































