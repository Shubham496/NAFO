# Archived Development History (docs/Changes_logs_old.md)

This archive holds implementation records transferred from [`Changes_logs.md`](../Changes_logs.md) once the rolling log exceeds 15 entries.
Do **not** ingest this file by default; consult it only when historical context is needed.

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

## [Entry 129] - 2026-12-31 (Roadmap: Add Phase 13 Task 13.1 `P0` for Meta Token `OAuthException` 190 & Error Logging)
- **Feature Added / Modified**:
  - Added **Phase 13 / Task 13.1 (`P0`)** to [`docs/ROADMAP.md`](docs/ROADMAP.md) tracking the active `Instagram Scheduled Publisher` outage (`OAuthException` code `190` on `META_PAGE_ACCESS_TOKEN`), redacted Graph API error-body logging in `src/meta_uploader/`, and R2 recovery for the 7 failed `2026-12-31` items.
  - Because **Task 13.1** is a pending `P0`, `dev` → `main` merges are now blocked per `AGENTS.md` until resolved.
  - Archived `[Entry 114]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (roadmap/tracking update only).
- **Bugs Fixed**: None (root cause diagnosed and tracked as `P0`: Meta `OAuthException` code `190` missing Page permissions; R2 media verified HTTP `200`).
- **Breaking Changes**: None.

---

## [Entry 128] - 2026-12-31 (Fix CI `publish-due` Crash: Lazy-Import `src.video_review` in `src/meta_uploader/cli.py`)
- **Feature Added / Modified**:
  - Moved `from src.video_review import require_video_review_signoff` from module top level into the `schedule` branch of [`src/meta_uploader/cli.py`](src/meta_uploader/cli.py) (matching the existing lazy `from src.social_export import SocialExportReport`).
  - Added regression test `test_meta_uploader_import_stays_within_minimal_ci_deps()` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) verifying in a fresh subprocess that importing `src.meta_uploader` and parsing `publish-due --dry-run` never imports `feedparser`, `bs4`, `google.genai`, `imageio_ffmpeg`, `src.gather`, `src.qa`, `src.video_review`, or `src.social_export`.
  - Recorded the durable minimal-CI-dependency constraint in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 113]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/cli.py`, `tests/test_meta_uploader.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`publish-due` now stays strictly within `.github/workflows/social_publish.yml`'s 6 minimal packages; `schedule` still enforces Gate #2 unchanged).
- **Bugs Fixed**:
  - GitHub Actions **Instagram Scheduled Publisher** (`publish-due`) crashed with `ModuleNotFoundError: No module named 'feedparser'` because `src/meta_uploader/cli.py` eagerly imported `src.video_review` -> `src.gather` (`feedparser`, `bs4`, `google-genai`) and `src.qa` (`imageio-ffmpeg`) at module load time, even though `publish-due` never calls `require_video_review_signoff()`.
- **Breaking Changes**: None (note: GitHub Actions runs from `main`, so `dev` must be merged to `main` for scheduled runs to pick up the fix).

---

## [Entry 127] - 2026-12-31 (Phase 12 Task 12.6a: Split `src/gather.py` into `src/gather/` Package)
- **Feature Added / Modified**:
  - Split [`src/gather.py`](src/gather/) (`1,185` lines) into a cohesive sibling package following `AGENTS.md` Rule 23 (all submodules `<360` lines):
    - `src/gather/fetching.py` (`237` lines): HTTP fetch helper, timezone/timestamp parsing, HTML cleanup, article text extraction, similarity scoring, and keyword/domain/script filters.
    - `src/gather/trends.py` (`353` lines): `TrendingTopic`, trends24 HTML & Google Trends RSS parsers, `fetch_trending_topics()`, story matching, and trend news search.
    - `src/gather/clustering.py` (`260` lines): `_EventClusterGroup`, `_EventGroupingResponse`, Gemini event grouper, and `cluster_and_rank_stories()`.
    - `src/gather/dedup.py` (`124` lines): `load_recent_published_stories()` and `apply_cross_day_dedup()`.
    - `src/gather/cli.py` (`289` lines): `gather_news()` orchestrator and CLI `main()`.
    - `src/gather/__init__.py` (`106` lines) & `src/gather/__main__.py` (`8` lines): full backwards-compatible facade re-exports (`__all__`) and `python -m src.gather` entrypoint.
  - Checked off `src/gather.py` under **Task 12.6a** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) Resource Map, and archived `[Entry 112]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py` (deleted), `src/gather/{__init__,__main__,fetching,trends,clustering,dedup,cli}.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Pure structural refactor; all existing imports (`from src.gather import ...`) and `python -m src.gather` CLI usage remain unchanged.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 126] - 2026-12-31 (Phase 12 Task 12.4: Add Openverse Flickr CC Provider with Mandatory Vision QA)
- **Feature Added / Modified**:
  - Added `"openverse"` to `AssetProvider` in [`src/schemas.py`](src/schemas.py) and to `VisualsConfig` (`primary_provider`, `fallback_provider`, `low_priority_providers`) plus `enable_openverse_search: bool = True` and optional `OPENVERSE_API_TOKEN: Optional[SecretStr] = None` in [`src/config_loader.py`](src/config_loader.py).
  - Enabled `enable_openverse_search: true` in [`config/channel.yaml`](config/channel.yaml) (keeping `unsplash` primary and `pixabay` fallback) and documented optional `OPENVERSE_API_TOKEN=` in [`.env.example`](.env.example).
  - Added `_format_openverse_license()` and `_search_openverse()` in [`src/visuals/providers.py`](src/visuals/providers.py) calling `https://api.openverse.org/v1/images/` restricted strictly to `source=flickr`, `license_type=commercial`, `license=cc0,by,by-sa`, and `aspect_ratio=wide` (`tall` for `9x16`), sending `Authorization: Bearer <token>` when `OPENVERSE_API_TOKEN` is configured, double-checking `source == "flickr"` and `license in {"cc0", "by", "by-sa"}` client-side, and storing full CC attribution (`Openverse Flickr (CC ...) — by <creator>`) plus `foreign_landing_url` as `source_url`. Ordered `"openverse"` after `"unsplash"`/`"pixabay"` in `_provider_order()`, wired anonymous HTTP `429` skip handling, and added `allow_openverse: bool = True` on `fetch_remote_candidates()` (skipping anonymous broadened retries to save rate-limit quota).
  - Enforced mandatory Vision QA on Openverse hits in [`src/visuals/resolver.py`](src/visuals/resolver.py): added `_can_run_vision_qa()` and `require_vision: bool = False` on `_passes_visual_qa()`, rejecting/skipping Openverse whenever Vision QA is disabled, unavailable, or returns `source="heuristic"` instead of `"gemini_vision"` (while allowing non-Openverse fallbacks to proceed when Vision QA was simply disabled).
  - Added `test_openverse_flickr_cc_filters_preserves_attribution_and_uses_token` and `test_openverse_requires_vision_qa_and_skips_429` in [`tests/test_visuals.py`](tests/test_visuals.py), and extended `test_load_repo_configs_with_isolated_env` in [`tests/test_config_loader.py`](tests/test_config_loader.py).
  - Checked off **Task 12.4** in [`docs/ROADMAP.md`](docs/ROADMAP.md), recorded the durable gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 111]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/schemas.py`, `src/config_loader.py`, `config/channel.yaml`, `.env.example`, `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_config_loader.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `AssetProvider` adds `"openverse"`; `VisualsConfig` adds `enable_openverse_search: bool = True`; `EnvSettings` adds optional `OPENVERSE_API_TOKEN`; `fetch_remote_candidates()` adds `allow_openverse: bool = True`; `_passes_visual_qa()` adds `require_vision: bool = False`.
- **Bugs Fixed**: None (new provider expansion with fail-closed Vision QA gating).
- **Breaking Changes**: None (anonymous Openverse hits may hit HTTP `429` limits; set `OPENVERSE_API_TOKEN` in `.env` to raise limits).

---

## [Entry 125] - 2026-12-31 (Phase 12 Tasks 12.2 & 12.3: India Visual Query Localization, PD Guards & Reuse Cap)
- **Feature Added / Modified**:
  - **Task 12.2 (P1)**:
    - Documented keeping `unsplash` as `visuals.primary_provider` in [`config/channel.yaml`](config/channel.yaml) (general B-roll remains on Unsplash, not `public_domain`).
    - Updated rule 4 in `build_scriptwriter_prompt()` ([`src/scriptwriter/prompts.py`](src/scriptwriter/prompts.py)) to localize `visual_query` values for Indian stories (e.g., `'New Delhi Parliament'`, `'Mumbai skyline'`, `'Indian metro'`, `'Supreme Court of India'`) instead of generic prompts like `'government office building'` or `'voting ballot box'`.
  - **Task 12.3 (P1)**:
    - Hardened [`src/visuals/relevance.py`](src/visuals/relevance.py): (a) added `_WHITE_HOUSE_RE` requiring exact `"white house"` phrase match when queried (stops *Longfellow House* matching via `house`+`facade`+`exterior`); (b) added `Rep\.?` to `_PD_OFFICIAL_NAME_RE` (stops US *Rep. Hixson* press-conference mismatches); (c) added `_PD_INDIA_CONTEXT_TERMS`, `_PD_INDIA_CIVIC_TERMS`, and `_PD_INDIA_CANDIDATE_MARKERS` requiring an India/Indian marker (`india`, `indian`, `new delhi`, `sansad`, `lok sabha`, `rajya sabha`, `rashtrapati bhavan`) on `public_domain` civic/parliament queries in Indian story context (ordered after museum/official checks so specific reasons stay intact); and (d) added `"court"` to `_NAMED_INFRA_HINTS` and scoped `should_try_public_domain()` strictly to landmark/entity beats with an infra/civic hint (dropping the overly broad `proper[0]` and generic `q_words[-1]` fallbacks).
    - Added `MAX_SAME_STORY_ASSET_USES = 2` in [`src/visuals/resolver.py`](src/visuals/resolver.py) so Step 3.5 alternates verified assets by least-used (avoiding the immediately preceding beat when possible) and caps every asset at 2 appearances per story (1 original + 1 reuse) instead of repeating across 3+ beats.
  - Added regression tests `test_prompt_localizes_india_visual_queries` ([`tests/test_scriptwriter.py`](tests/test_scriptwriter.py)), `test_task_12_3_pd_guards_white_house_rep_india_civic_and_scoping`, and `test_task_12_3_step_3_5_reuse_alternates_and_caps_at_two` ([`tests/test_visuals.py`](tests/test_visuals.py)); updated `test_prefers_same_story_verified_photo_over_text_cards_keeps_stat_and_outro` for the 2-use cap.
  - Checked off **Tasks 12.2** and **12.3** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated durable gotchas in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 110]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/scriptwriter/prompts.py`, `src/visuals/relevance.py`, `src/visuals/resolver.py`, `tests/test_scriptwriter.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New constant `MAX_SAME_STORY_ASSET_USES = 2` in `src/visuals/resolver.py`; `should_try_public_domain()` now returns `None` unless the beat contains a `_NAMED_INFRA_HINTS` term.
- **Bugs Fixed**:
  - `public_domain` queries could match *Longfellow House* for `"white house"`, US *Rep. Hixson* for press conferences, and *Parliament House, Canberra* for Indian parliament beats; broad `proper[0]` fallback also triggered Wikimedia searches on non-landmark headlines.
  - Step 3.5 same-story reuse had no per-asset cap, allowing a single (potentially mismatched) photo to repeat across 3+ beats of one story.
- **Breaking Changes**: None (Step 3.5 now falls back to `local_card` once every verified photo in a story reaches 2 appearances).

---

## [Entry 124] - 2026-12-31 (Deprioritize Unavailable Pexels Provider & Demote Task 12.1 to `P2`)
- **Feature Added / Modified**:
  - Added `low_priority_providers: list[Literal["pixabay", "unsplash", "pexels"]] = Field(default_factory=list)` to `VisualsConfig` in [`src/config_loader.py`](src/config_loader.py) and set `low_priority_providers: ["pexels"]` in [`config/channel.yaml`](config/channel.yaml).
  - Updated `_provider_order()` in [`src/visuals/providers.py`](src/visuals/providers.py) so `low_priority_providers` are always ordered last (even if referenced as `primary_provider`/`fallback_provider`).
  - Updated `resolve_beat_visual()` in [`src/visuals/resolver.py`](src/visuals/resolver.py) so both `local_pool` and `scored_remote` rank `low_priority_providers` strictly behind normal providers (ensuring `pexels` is sampled last even on higher relevance scores).
  - Demoted **Task 12.1** (and its sub-items) from **`P0`** to **`P2`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (clearing the sole pending `P0` task until Pexels APIs are configured) and noted the config rule in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md).
  - Added regression assertions in [`tests/test_config_loader.py`](tests/test_config_loader.py) and `test_low_priority_provider_sampled_last_even_with_higher_score` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Archived `[Entry 109]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_config_loader.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VisualsConfig` gains optional `low_priority_providers` (defaults to `[]`; `config/channel.yaml` sets `["pexels"]`).
- **Bugs Fixed**: None (operational priority change while Pexels APIs are unavailable).
- **Breaking Changes**: None (remove `"pexels"` from `config/channel.yaml` `visuals.low_priority_providers` once `PEXELS_API_KEY` is configured).

---

## [Entry 123] - 2026-12-31 (Roadmap Priority Tags `P0`–`P3` Rule & Normalization)
- **Feature Added / Modified**:
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) with a **Priority Legend** (`P0`–`P3`) and added explicit priority tags (`P0`, `P1`, `P2`, `P3`) to every task and subtask across Phases 11 and 12 (including upgrading **Task 11.17** from `P2` to `P3` to match its low-priority items `F21`–`F23`).
  - Updated [`AGENTS.md`](AGENTS.md) Golden Rule 6 to require a priority indicator (`P0`, `P1`, `P2`, `P3`, etc.) on every task and subtask in `docs/ROADMAP.md`.
  - Archived `[Entry 108]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `AGENTS.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Documentation/governance update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 122] - 2026-12-31 (Phase 12 Task 12.6: Roadmap Subtasks for Files >500 Lines)
- **Feature Added / Modified**:
  - Audited all Python files in `src/` and `tests/` exceeding the 500-line soft cap (`AGENTS.md` Rule 23): found **17 `src/` files** (`3` ≥1,000 lines: `gather.py`, `social_export.py`, `qa.py`; `4` in 600–999; `10` in 501–599) and **9 `tests/` files** (`4` ≥1,000 lines: `test_visuals.py`, `test_meta_uploader.py`, `test_scriptwriter.py`, `test_assembler.py`).
  - Added **Task 12.6 (P2 — Modularize Files >500 Lines)** with prioritized subtasks (`12.6a`–`12.6d`) to [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Archived `[Entry 107]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Documentation/roadmap tracking update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 121] - 2026-12-31 (Roadmap Cleanup, Branch-First Workflow & `P0` `dev` → `main` Merge Gate)
- **Feature Added / Modified**:
  - Updated [`AGENTS.md`](AGENTS.md) (TL;DR Rule 4, Section 2 item 2, and Section 3 Step 6):
    - Required **all improvements to be implemented on a separate branch first** (branched from `dev`), verified, and **merged into `dev` first** before pushing `dev`.
    - Added the **`P0` Merge Gate**: if there are any pending (`[ ]`) `P0` tasks in [`docs/ROADMAP.md`](docs/ROADMAP.md), **`dev` must NOT be merged into `main`**.
  - Cleared completed old tasks from [`docs/ROADMAP.md`](docs/ROADMAP.md) (removed completed **Phases 8–10**, completed **Phase 11** tasks `11.1`–`11.7`, `11.11`–`11.14`, and the completed `src/meta_uploader/` split sub-item of `11.10`) while preserving all pending `[ ]` Phase 11 tasks and all of **Phase 12** (latest phase; **Task 12.1 (P0)** remains open on owner `.env` `PEXELS_API_KEY` action, currently blocking `dev` → `main` merge).
  - Archived `[Entry 106]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `AGENTS.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Process/governance update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 120] - 2026-12-31 (Phase 11 Task 11.14: Scriptwriter Batching Integrity — `F27`, `F28`)
- **Feature Added / Modified**:
  - Updated [`src/scriptwriter/generation.py`](src/scriptwriter/generation.py):
    - Extracted `_call_gemini_schema()` (preserving `_call_gemini_structured()` signature and model-chain fallback behavior).
    - **`F27`**: Added `_LlmEpisodeMetaSummary` and `_synthesize_episode_metadata()` so `_generate_batched_production_draft()` synthesizes `episode_title` and `youtube_description` across all *covered* headlines after merging batches, with a warning + Batch 1 fallback if that call fails.
    - **`F28`**: Added `_retry_single_story_draft()` so any story still omitted after batch retry is retried individually; logs a clear warning and skips it if it still fails to return.
  - Updated `test_cold_open_non_numeric_stat_downgrade_and_batching` and added `test_batched_draft_f27_and_f28_retry_omitted_and_synthesize_metadata` and `test_batched_draft_f27_falls_back_when_meta_synthesis_fails` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py).
  - Checked off **Task 11.14** (and noted Pexels API unavailability under **Task 12.1**) in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 105]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/generation.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New internal helpers `_call_gemini_schema()`, `_LlmEpisodeMetaSummary`, `_synthesize_episode_metadata()`, and `_retry_single_story_draft()` in `src/scriptwriter/generation.py`; batched production runs make 1 extra lightweight metadata synthesis call.
- **Bugs Fixed**:
  - `F27`: Merged batched production drafts previously copied `episode_title` and `youtube_description` from Batch 1 only, omitting later batches' top stories.
  - `F28`: Stories still omitted after a single batch retry were silently dropped with no individual retry and no warning.
- **Breaking Changes**: None.

---

## [Entry 119] - 2026-12-31 (Phase 12 Task 12.1 Code Fix: Fail Fast on Stock HTTP 401 & Preserve Fallbacks on Download 429)
- **Feature Added / Modified**:
  - Updated [`src/visuals/providers.py`](src/visuals/providers.py): added `_STOCK_SKIP_CODES = frozenset({401, 429})`, `_PD_SKIP_CODES = frozenset({403, 429})`, and `_record_skipped_provider()` so HTTP `401 Unauthorized` (e.g., invalid/expired `PEXELS_API_KEY`) and `403`/`429` add the provider to `skip_providers` and log a warning once per skip instead of retrying silently across queries and beats.
  - Updated [`src/visuals/resolver.py`](src/visuals/resolver.py):
    - Added thread-safe `shared_skip`/`skip_lock` propagation across pooled `_run_beat_remote_search()` workers so a `401`/`429` discovered in an earlier beat skips that provider for later queued beats.
    - Generalized PD-only fallback reservation into `_select_candidates_to_try()` so no single provider (such as `pixabay` or `public_domain`) can monopolize all 5 download slots.
    - Logged a warning when image downloads hit HTTP `429` / rate-limit bodies and added one bounded fallback download pass (up to 3 untried candidates from non-skipped providers) whenever rate-limiting occurs.
  - Added regression tests `test_pexels_401_fails_fast_warns_and_skips_for_rest_of_run` and `test_pixabay_download_429_preserves_fallback_slots_and_retries_next_provider` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Updated Task 12.1 sub-status in [`docs/ROADMAP.md`](docs/ROADMAP.md) (code fix `[x]`; owner `.env` `PEXELS_API_KEY` regeneration still `[ ]`), recorded the durable gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 104]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `_run_provider_search()` / `_execute_search_batch()` return optional HTTP status codes instead of `bool`; `_run_beat_remote_search()` accepts optional `shared_skip` and `skip_lock` parameters.
- **Bugs Fixed**:
  - HTTP `401 Unauthorized` from Pexels was not included in provider skip codes and logged nothing, causing every beat and broadened/tail retry to repeat failing API calls.
  - Pixabay `largeImageURL` HTTP `429` download throttling could exhaust the top-5 download slice and strand valid fallback candidates from Unsplash/other providers.
- **Breaking Changes**: None (owner still needs to regenerate/fix `PEXELS_API_KEY` in `.env` to restore Pexels results).

---

## [Entry 118] - 2026-12-31 (Fix Silent TTS Batch-Split Merging & Duplication via Marker Accounting & Bisection Recovery)
- **Feature Added / Modified**:
  - Updated `group_beats_into_batches()` in [`src/tts/splitting.py`](src/tts/splitting.py) to count `_BATCH_PAUSE_MARKER` (`28` chars/gap) against `max_chars_per_batch` and lowered `max_beats_per_batch` from `18` to `16` so actual sent prompts stay within cap instead of reaching `2,000–2,250` chars (`90–105s` monolithic turns).
  - Added `detect_batch_split_anomalies()` in [`src/tts/splitting.py`](src/tts/splitting.py) (re-exported in [`src/tts/__init__.py`](src/tts/__init__.py)) flagging beats whose speaking rate (`chars/sec`) deviates sharply from batch/reference median (`ratio < 0.66` or `> 1.65`, `min_chars=25`). Verified `3/3` hits across real corrupted episodes (`2026-12-31` `beat_15` `0.52`, `2026-12-26` `beat_62` `0.61`, `2026-12-29` `beat_06` `0.65`) with `0` false positives across all 6 production episodes.
  - Added `_synthesize_and_split_batch()` and `max_split_recovery_calls: int = 6` in [`src/tts/__init__.py`](src/tts/__init__.py) so anomalous batches automatically retry via bounded recursive bisection (writing `batch_XX_a.wav` / `batch_XX_b.wav`), and unrecovered anomalous beats are never poisoned into `audio/tts_cache.json`.
  - Added regression tests `test_group_beats_into_batches_counts_pause_marker_overhead`, `test_detect_batch_split_anomalies_flags_merged_and_allows_normal`, and `test_generate_tts_auto_recovers_corrupted_batch_split_via_bisection` in [`tests/test_tts.py`](tests/test_tts.py).
  - Recorded the durable TTS batch-size/duplication gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 103]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/tts/splitting.py`, `src/tts/__init__.py`, `tests/test_tts.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `group_beats_into_batches()` adds `marker_len: int = len(_BATCH_PAUSE_MARKER)` and defaults `max_beats_per_batch=16`; `generate_tts_for_episode()` adds `max_split_recovery_calls: int = 6`; new public helper `detect_batch_split_anomalies()`.
- **Bugs Fixed**:
  - `group_beats_into_batches()` previously ignored `_BATCH_PAUSE_MARKER` characters, allowing oversized `2,000–2,250` char single-turn requests (`90–105s` audio) to Gemini 3.8 TTS. On `2026-12-31` `batch_00.wav` (`90.000s` exact), `gemini-3.8-flash-tts` duplicated the final line (`beat_17`) verbatim (19 spoken lines for 18 beats), forcing `split_pcm_by_dp_silences()` to merge `beat_15`+`beat_16` into `beat_15.wav` (`8.12s`, `0.52×` median CPS) and place duplicate `beat_17` into both `beat_16.wav` and `beat_17.wav`.
  - `generate_tts_for_episode()` previously lacked post-split anomaly detection/recovery and permanently cached shifted/merged splits (also uncovered on `2026-12-26` `beat_62` `0.61×` and `2026-12-29` `beat_06` `0.65×`).
- **Breaking Changes**: None.

---

## [Entry 117] - 2026-12-31 (Fix Wikimedia Commons HTTP 403 Downloads, Fallback Slots & PD Guards)
- **Feature Added / Modified**:
  - Exported `WIKIMEDIA_USER_AGENT` and enforced `16x9`/`9x16` orientation filtering in `_search_wikimedia_commons()` in [`src/visuals/providers.py`](src/visuals/providers.py).
  - Updated `_download_candidate_bytes()` in [`src/visuals/resolver.py`](src/visuals/resolver.py) to pass `WIKIMEDIA_USER_AGENT` for `public_domain` downloads, passed `is_public_domain=(cand.provider == "public_domain")` to `evaluate_candidate_relevance()`, and reserved up to 3 fallback stock slots whenever the top 5 remote candidates are all `public_domain`.
  - Tightened [`src/visuals/relevance.py`](src/visuals/relevance.py): expanded Indian civic/bank foreign-conflict terms (`white house`, `wells fargo`, `wesbanco`, `bank of america`, `bank of canada`, `seychelles`, `frankfort, ky`, `kentucky`) and added `is_public_domain=True` guards blocking museum/antique photos (`museum`, `sangrahalaya`) when not queried and blocking unrelated named officials (`_PD_OFFICIAL_NAME_RE`) whose surname is absent from the beat query/context.
  - Added regression tests `test_wikimedia_download_sends_user_agent_and_falls_back_when_pd_fails` and `test_public_domain_guards_reject_wrong_official_museum_and_foreign_bank` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Recorded the durable `upload.wikimedia.org` `User-Agent` and PD-guard gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 102]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/providers.py`, `src/visuals/resolver.py`, `src/visuals/relevance.py`, `tests/test_visuals.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `evaluate_candidate_relevance()` adds optional `is_public_domain: bool = False` keyword argument; `config/channel.yaml` retains `unsplash`/`pixabay` as primary/fallback for generic scenes.
- **Bugs Fixed**:
  - `upload.wikimedia.org` rejected `_download_candidate_bytes()` with HTTP `403` because no `User-Agent` header was sent on image downloads (only on search API calls), causing `public_domain` to land `0` assets in `assets/stock/catalog.db`.
  - When all 5 top remote candidates were `public_domain` and failed to download, `candidates_to_try[:5]` never attempted `unsplash`/`pixabay` fallbacks and dropped beats to `local_card`.
  - Wikimedia Commons returned unrelated named officials (e.g., *Shri Shivraj Patil* for an *Ashwini Vaishnaw* beat, US SBA Administrator *Isabel Guzman* for an RBI beat), foreign banks (*WesBanco, Frankfort, KY*), and museum photos (*Government Museum - Mathura*, *Museum De Javasche Bank*) when tested as P1.
- **Breaking Changes**: None.

---

## [Entry 116] - 2026-12-31 (Fix R2 Weak ETag `412` Conflict on Conditional Queue `PUT`)
- **Feature Added / Modified**:
  - Updated `R2Client.get_bytes_with_etag()` in [`src/meta_uploader/r2.py`](src/meta_uploader/r2.py) to send `Accept-Encoding: identity` on queue `GET` requests and strip any leading `W/` weak-ETag prefix before storing the ETag used by conditional `If-Match` `PUT`.
  - Added regression test `test_r2_get_bytes_requests_identity_and_normalizes_weak_etag` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Updated durable R2 ETag gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 101]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/r2.py`, `tests/test_meta_uploader.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**:
  - Live Cloudflare R2 `GET` requests without `Accept-Encoding: identity` returned gzip-encoded responses with weak ETags (`W/"..."`), causing every conditional `If-Match` `PUT` in `R2Client.save_queue()` to fail unconditionally with HTTP `412` (`QueueConflictError`).
- **Breaking Changes**: None.

---

## [Entry 115] - 2026-12-30 (Phase 11 Task 11.13: Gather Reliability — `F24`, `F25`, `F26`)
- **Feature Added / Modified**:
  - Updated [`src/gather.py`](src/gather.py):
    - **`F24`**: Added `_blocked_keyword_match()` using whole-word/phrase boundaries (`(?<![a-z0-9])...(?![a-z0-9])`) with simple plural matching (`s`/`es` and consonant `y`/`ies`), and logged dropped items in `_is_blocked()`.
    - **`F25`**: Logged failed HTTP fetches in `_fetch_url_text()` and per-feed skips in `gather_news()`, and refused to overwrite an existing `stories.json` when zero stories are gathered (logs warning and returns bundle unchanged).
    - **`F26`**: Added `_MAX_FUTURE_SKEW = timedelta(minutes=5)`, `_IST_SUFFIX_RE`, `_IST_TZ = +05:30`, and optional `now_utc` kwarg on `parse_entry_timestamp()` (wired through `gather_news()`, `fetch_trending_topics()`, `_parse_google_trends_rss()`, and `_fetch_trend_news_items()`).
  - Added `test_f24_blocked_keywords_use_word_boundaries_and_log_drops`, `test_f25_logs_failed_fetches_and_preserves_existing_stories_json`, and `test_f26_parse_entry_timestamp_maps_ist_and_rejects_future` in [`tests/test_gather.py`](tests/test_gather.py).
  - Checked off **Task 11.13** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 100]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py`, `tests/test_gather.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `parse_entry_timestamp()`, `fetch_trending_topics()`, `_parse_google_trends_rss()`, and `_fetch_trend_news_items()` accept optional `now_utc`; `gather_news()` no longer overwrites an existing `stories.json` on 0 gathered stories.
- **Bugs Fixed**:
  - `F24`: Substring keyword blocking previously dropped legitimate stories containing `"factor"`, `"reactor"`, `"contractor"`, or `"tractor"` when `"actor"` was blocked.
  - `F25`: Feed outages previously failed silently and overwrote a good `stories.json` with an empty list.
  - `F26`: `"IST"` timestamps fell back to naive UTC and far-future feed dates passed the 24-hour filter.
- **Breaking Changes**: None.

---

## [Entry 114] - 2026-12-30 (Phase 11 Task 11.12: Interactive Review Safety — `F36`, `F37`)
- **Feature Added / Modified**:
  - Updated [`src/scriptwriter/review.py`](src/scriptwriter/review.py):
    - **`F36`**: Validated inline narration edits with `check_hinglish_narration()` inside `_apply_beat_edit()` (re-prompting on Devanagari/pure-English/empty input in `hinglish_audio_en_text` mode) and re-checked all beats before saving `approved=True` on interactive `[a]pprove` in `approve_script()`.
    - **`F37`**: Returned `bool` change flags from `_apply_beat_edit()` and `_edit_english_and_stat_fields()`, tracked `has_unsaved_edits` in `approve_script()`, and prompted `You have unsaved edits. Discard and quit? [y/N]:` before discarding on `[q]uit`.
  - Added `test_interactive_review_f36_and_f37_hinglish_and_unsaved_quit` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py).
  - Checked off **Task 11.12** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 99]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/review.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `_apply_beat_edit()` and `_edit_english_and_stat_fields()` now return `bool` indicating whether fields changed; interactive review validates Hinglish on edits/approval and confirms discard on `[q]uit`.
- **Bugs Fixed**:
  - `F36`: Inline narration edits previously bypassed `check_hinglish_narration()`, allowing Devanagari or pure-English text into `script.json` during manual review.
  - `F37`: Entering `[q]uit` in `approve_script()` silently discarded pending inline edits without warning.
- **Breaking Changes**: None.

---

## [Entry 113] - 2026-12-30 (Phase 11 Task 11.7: Human Gate #2 Video-Review Gate — `F9`)
- **Feature Added / Modified**:
  - Added [`src/video_review.py`](src/video_review.py) (`VideoReviewSignOff` Pydantic model, `compute_file_sha256()`, `require_passing_qa_report()`, `require_video_review_signoff()`, `record_video_review()`, and CLI `python -m src.video_review --approve|--reject|--check`) to persist and verify Human Gate #2 sign-off at `output/YYYY-MM-DD/video_review.json` bound to `final.mp4` SHA-256.
  - Enforced the gate across all three downstream publishers (with `--allow-unreviewed` / `allow_unreviewed=True` dev-testing overrides):
    - [`src/meta_uploader/cli.py`](src/meta_uploader/cli.py): requires passing `qa_report.json` + approved `video_review.json` before `schedule` (both live and `--dry-run`).
    - [`src/social_export.py`](src/social_export.py): tightens `export_episode_social()` beyond script approval to require passing `qa_report.json` + approved `video_review.json` (unless `allow_unapproved` or `allow_unreviewed` is set).
    - [`src/uploader.py`](src/uploader.py): requires approved `video_review.json` after `run_prepublish_qa()` passes (unless `allow_unapproved` or `allow_unreviewed` is set; appends a warning when `allow_unreviewed=True`).
  - Updated [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md) with the `python -m src.video_review --date YYYY-MM-DD --approve` Gate #2 step.
  - Added [`tests/test_video_review.py`](tests/test_video_review.py) and updated [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) (`test_f9_schedule_requires_qa_and_video_review_signoff`), [`tests/test_social_export.py`](tests/test_social_export.py), and [`tests/test_uploader.py`](tests/test_uploader.py) to cover missing/invalid/failed QA, missing/unapproved sign-off, and post-approval `final.mp4` hash mismatch.
  - Updated [`GUIDE.md`](GUIDE.md), checked off **Task 11.7** in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 98]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/video_review.py`, `src/meta_uploader/cli.py`, `src/social_export.py`, `src/uploader.py`, `.agents/skills/daily-news-runbook/SKILL.md`, `tests/test_video_review.py`, `tests/test_meta_uploader.py`, `tests/test_social_export.py`, `tests/test_uploader.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Added `output/YYYY-MM-DD/video_review.json` (`VideoReviewSignOff`, `extra="forbid"`) and `--allow-unreviewed` CLI override on `social_export`, `uploader`, and `meta_uploader schedule`.
- **Bugs Fixed**:
  - `F9`: Previously, `meta_uploader schedule` did not verify QA/video review, `social_export.py` checked only `script.approved`, and YouTube `uploader.py` lacked a recorded human Gate #2 sign-off (so re-rendered `final.mp4` could publish without fresh human review).
- **Breaking Changes**: Live `social_export`, `uploader`, and `meta_uploader schedule` runs now require passing `qa_report.json` (uploader runs QA live) and `video_review.json` sign-off recorded via `python -m src.video_review --date YYYY-MM-DD --approve`.

---

## [Entry 112] - 2026-12-30 (Phase 11 Task 11.5: Polling Retries & CI Backlog Cap — `F8`, `F10`)
- **Feature Added / Modified**:
  - **`F8`** in [`src/meta_uploader/graph.py`](src/meta_uploader/graph.py): Added `_POLL_MAX_TRANSIENT_ERRORS = 3` and `max_transient_errors` kwarg to `_wait_for_ig_container()`. Retries consecutive HTTP `5xx` and `httpx.TransportError` errors (resetting on HTTP `200`), fails immediately on `4xx`, and leaves `media_publish` strictly single-shot.
  - **`F10`** in [`.github/workflows/social_publish.yml`](.github/workflows/social_publish.yml): Added `--max-per-run 2` to both live and `--dry-run` `publish-due` commands so worst-case polling (`2 × 3 min`) stays safely inside `timeout-minutes: 10`.
  - Added `test_f8_wait_for_ig_container_retries_transient_5xx_and_network_only` and `test_f10_social_publish_workflow_caps_max_per_run` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Checked off **Task 11.5** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 97]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/graph.py`, `.github/workflows/social_publish.yml`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `_wait_for_ig_container()` adds optional `max_transient_errors: int = 3`; CI workflow caps each scheduled run at `--max-per-run 2`.
- **Bugs Fixed**:
  - `F8`: Single transient `5xx` or network blip while polling IG container transcoding previously aborted publishing an already-created container.
  - `F10`: Unbounded overdue IG backlogs previously risked hitting the 10-minute GitHub Actions job timeout.
- **Breaking Changes**: None.

---

## [Entry 111] - 2026-12-30 (Phase 11 Task 11.4: Queue Integrity & Failure Visibility — `F3`, `F4`, `F7`)
- **Feature Added / Modified**:
  - **`F3` (tombstones)** in [`src/meta_uploader/models.py`](src/meta_uploader/models.py) and [`src/meta_uploader/queue.py`](src/meta_uploader/queue.py):
    - Added `pruned_item_ids: list[str] = Field(default_factory=list)` to `SocialQueue` and `_canonical_item_id()` (`YYYY-MM-DD-{media_type}-{story_id}`). **Rollout note**: merge `dev` → `main` before writers emit `pruned_item_ids` because `SocialQueue` sets `extra="forbid"`.
    - `prune_queue_and_r2()` appends canonical IDs of pruned items to `queue.pruned_item_ids`; `schedule_social_items()` skips matching exports without calling Facebook or uploading to R2.
  - **`F4` (conditional ETag `PUT`)** in [`src/meta_uploader/r2.py`](src/meta_uploader/r2.py) (re-exported in [`src/meta_uploader/__init__.py`](src/meta_uploader/__init__.py)):
    - Added optional `if_match` signing to `sign_s3_request()`, `get_bytes_with_etag()`, `_put_bytes_with_etag()`, `QueueConflictError`, and `_merge_queues()`.
    - `R2Client.load_queue()` caches per-key ETags; `save_queue()` sends `If-Match` when cached, reloads and merges on HTTP `412` (up to 2 retries), and raises `QueueConflictError` if conflicts persist.
  - **`F7` (failure visibility & redaction)** in [`src/meta_uploader/queue.py`](src/meta_uploader/queue.py) and [`src/meta_uploader/cli.py`](src/meta_uploader/cli.py):
    - Redacted `fb_error`/`ig_error` through `_redact_secret()` and printed `[ERROR]` lines on FB scheduling and IG staging failures; `meta_uploader schedule` now prints failure counts and exits `1` when any FB or IG item fails.
  - Added regression tests `test_f3_pruned_item_tombstones_block_old_export_requeue`, `test_f4_r2_save_queue_etag_if_match_and_conflict_merge`, and `test_f7_schedule_redacts_errors_logs_and_exits_nonzero` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Checked off **Task 11.4** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 96]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/{__init__,models,r2,queue,cli}.py`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `SocialQueue` adds `pruned_item_ids: list[str] = Field(default_factory=list)`; `R2Client` adds `get_bytes_with_etag()` and raises `QueueConflictError` after exhausting `412` retries; `sign_s3_request()` accepts optional `if_match`; `meta_uploader schedule` exits `1` on FB/IG failures.
- **Bugs Fixed**:
  - `F3`: Pruning old terminal queue items previously lost their IDs, allowing reruns on old exports to re-queue and repost them.
  - `F4`: Unconditional R2 `PUT` in `save_queue()` could silently overwrite concurrent writes between CI (`publish-due`) and local `schedule`.
  - `F7`: Failed FB scheduling and R2 IG uploads previously stored raw unredacted exception text silently and exited `0`.
- **Breaking Changes**: None (merge `main` before writing `pruned_item_ids` to shared R2 queues; `schedule` CLI now exits non-zero on partial failures).

---

## [Entry 110] - 2026-12-30 (Phase 11 Task 11.11 P0 Fixes: `F2` Residual & `F35`)
- **Feature Added / Modified**:
  - **`F2` residual** in [`src/meta_uploader/queue.py`](src/meta_uploader/queue.py):
    - Added `_POST_PUBLISH_SAVE_ATTEMPTS = 3`, `_POST_PUBLISH_SAVE_RETRY_SEC = 0.5`, `_save_queue_with_retry()`, and optional `save_retry_delay_sec` kwarg on `publish_due_items()`.
    - When post-publish `r2.save_queue()` still fails after all 3 attempts, `publish_due_items()` keeps `ig_status = "published"`, logs the redacted `[WARN]`, skips deleting that item's R2 media, breaks out of the publish loop, and skips end-of-run `prune_queue_and_r2()` so no further items publish or lose media during an R2 outage.
  - **`F35`** in [`src/scriptwriter/review.py`](src/scriptwriter/review.py):
    - Added `_edit_english_and_stat_fields()` called from `_apply_beat_edit()`: when `english_text` is present, prompts to update it and clears it to `None` if narration changed and the reviewer presses Enter; when editing a `stat_card` or any beat with stat fields, prompts for `stat_value`, `stat_label`, and `stat_note` (`-` clears) and updates both `target.<field>` and mirrored `target.card.<field>`.
  - Added regression tests `test_publish_due_items_f2_retries_save_and_halts_on_persistent_failure` ([`tests/test_meta_uploader.py`](tests/test_meta_uploader.py)) and `test_interactive_review_f35_clears_stale_english_and_updates_stats` ([`tests/test_scriptwriter.py`](tests/test_scriptwriter.py)); updated `test_interactive_review_edits_beat_and_renormalizes_tts` for the 3 stat prompts on cold-open `beat_01` (`stat_card`).
  - Checked off **Task 11.11** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated durable gotchas in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 95]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/queue.py`, `src/scriptwriter/review.py`, `tests/test_meta_uploader.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `publish_due_items()` adds optional `save_retry_delay_sec: float = 0.5`; `_apply_beat_edit()` now prompts for `english_text` (when set) and `stat_value`/`stat_label`/`stat_note` (on `stat_card` or stat-bearing beats).
- **Bugs Fixed**:
  - `F2` (residual): Previously, if post-publish `r2.save_queue()` failed, `publish_due_items()` still deleted the item's R2 media, continued publishing further items, and ran `prune_queue_and_r2()`, risking missing media or reposts under `--no-cleanup`.
  - `F35`: Previously, editing narration in `_apply_beat_edit()` left stale `english_text` and stale `stat_value`/`stat_label`/`stat_note` (including mirrored `beat.card` fields) on screen.
- **Breaking Changes**: None (interactive reviewers editing `stat_card` or `english_text`-bearing beats see the new prompts; Enter keeps stats and clears stale `english_text` when narration changed).

---

## [Entry 109] - 2026-12-30 (Cross-Validate Code Review Findings `F1`–`F37` & Expand Phase 11 Roadmap)
- **Feature Added / Modified**:
  - Cross-validated all 37 findings (`F1`–`F37`) from `NAFO code review findings – Findings.md` against `dev` (`3160c8a`) and `main` (`3bc581a`, merged during `2026-12-30` social rollout):
    - Confirmed `F1`, `F5`, `F6`, `F11`–`F15` are fixed and merged into `main`.
    - Confirmed `F2` is **partly fixed** in `src/meta_uploader/queue.py`: post-publish failures no longer flip `ig_status` back to `"failed"`, but if `r2.save_queue()` keeps failing, the item stays `"queued"` (repost risk with `--no-cleanup`) and `cleanup_r2` still deletes its R2 media.
    - Confirmed all 17 newly reported findings (`F21`–`F37`) verbatim across `src/config_loader.py` (all 9 listed keys unused; weak timezone/beat-range validation), `src/schemas.py` (duplicate `beat_id` accepted), `src/gather.py` (substring keyword blocking, silent feed failures/empty overwrite, future/`IST` timestamp handling), `src/scriptwriter/generation.py` (Batch-1-only title/summary, silent omitted stories), `src/scriptwriter/validation.py` (blank field crashes, raw `<`/`>` in YouTube metadata, single-marker Hinglish check & missing on-screen Devanagari check), `src/scriptwriter/prompts.py` & `config/pronunciation.json` (contradictory prompt word targets, digit-adjacent units & missing `"Rs."`, unused `check_reel_hook_words`), and `src/scriptwriter/review.py` (stale `english_text`/stat fields after narration edit, unchecked edits, unsaved edits dropped on quit).
    - Confirmed `F19` (`src/visual_qa.py:455–456`) still returns pixel heuristic silently when `GEMINI_API_KEY` is missing.
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) Phase 11 header/Task 11.1 (`F2` partial status + `main` merge `3bc581a`), updated deleted `src/meta_uploader.py` refs to `src/meta_uploader/`, and added **Tasks 11.11–11.17** (`F2` residual + `F21`–`F37`) plus **Task 11.18** (separate `2026-12-30` live-run follow-ups for Tier-2 trend displacement, ET Tech scraper noise, and repeated Devanagari retry).
  - Archived `[Entry 94]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation/roadmap audit update only).
- **Bugs Fixed**: None (findings logged and prioritized for upcoming bounded slices).
- **Breaking Changes**: None.

---

## [Entry 108] - 2026-12-29 (Phase 11 Task 11.10: Split `src/meta_uploader.py` into Package)
- **Feature Added / Modified**:
  - Split monolithic `src/meta_uploader.py` (`1,147` lines) into a cohesive [`src/meta_uploader/`](src/meta_uploader/__init__.py) package per `AGENTS.md` Rule 23 (zero behavioral changes):
    - `models.py` (`211` lines): Pydantic schemas, constants, timezone/redaction helpers, and env config loaders.
    - `r2.py` (`181` lines): AWS SigV4 signer, `R2Client`, and `stage_ig_media_to_r2()`.
    - `graph.py` (`215` lines): Facebook carousel/Reel scheduling and Instagram container polling/publishing.
    - `queue.py` (`454` lines): `build_social_queue()`, `prune_queue_and_r2()`, `publish_due_items()`, and `schedule_social_items()`.
    - `cli.py` (`145` lines): CLI parser and `main()`.
    - `__init__.py` (`87` lines) re-exporting all public/helper symbols and `__main__.py` (`8` lines) keeping `python -m src.meta_uploader` compatible (including `.github/workflows/social_publish.yml`).
  - Updated [`GUIDE.md`](GUIDE.md), [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 11.10 split sub-item `[x]`; noted `tests/test_uploader.py` now emits 6 deprecation warnings).
  - Archived `[Entry 93]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py` (deleted), `src/meta_uploader/{__init__,__main__,models,r2,graph,queue,cli}.py`, `GUIDE.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Module layout refactored from single file to package; all imports and CLI entrypoints remain backwards-compatible.
- **Bugs Fixed**: None (pure modularity refactor ahead of Tasks 11.4 and 11.5).
- **Breaking Changes**: None.

---

## [Entry 107] - 2026-12-29 (Phase 11 Task 11.6: YouTube Upload Safety — `F12`, `F13` & Task 11.10 Roadmap)
- **Feature Added / Modified**:
  - Updated [`src/uploader.py`](src/uploader.py):
    - **`F12`**: Added `_read_existing_video_id()` and `force: bool = False` / `--force` CLI flag; `upload_episode_to_youtube()` now aborts before QA/OAuth/upload if `upload_result.json` already contains a real `video_id` (or fails to parse), while allowing legacy `DRY_RUN` receipts to be replaced and recording a warning when `force=True` overrides an existing receipt.
    - **`F13`**: Added `_DRY_RUN_RECEIPT_FILENAME = "upload_result.dry_run.json"` so `--dry-run` no longer overwrites a real `upload_result.json`.
  - Added `test_upload_episode_f12_and_f13_guard_existing_receipt` and `test_upload_episode_f12_allows_legacy_dry_run_receipt_and_blocks_corrupt` (plus dry-run filename assertions) in [`tests/test_uploader.py`](tests/test_uploader.py).
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md): checked off **Task 11.6** and added **Task 11.10 (P2 — Modularity & Hygiene)** tracking `src/meta_uploader.py` touch-to-split, guarded failure-path `save_queue()`, `social_queue.dry_run.json` dry-run parity, and deprecated `hi_audio_en_text` fixture cleanup in `tests/test_uploader.py`.
  - Archived `[Entry 92]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/uploader.py`, `tests/test_uploader.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `upload_episode_to_youtube()` adds `force: bool = False` (CLI `--force`); `--dry-run` writes `upload_result.dry_run.json` instead of `upload_result.json`.
- **Bugs Fixed**:
  - `F12`: Re-running YouTube upload on an already-uploaded episode previously uploaded a duplicate video without warning.
  - `F13`: Running `--dry-run` previously overwrote a real `upload_result.json` receipt with `video_id="DRY_RUN"`.
- **Breaking Changes**: None (legacy `DRY_RUN` receipts remain replaceable; re-uploading over a real `video_id` now requires explicit `--force`).

---

## [Entry 106] - 2026-12-29 (Phase 11 Task 11.3: Idempotent Scheduling — `F6`, `F14`, `F15`)
- **Feature Added / Modified**:
  - Updated [`src/meta_uploader.py`](src/meta_uploader.py):
    - **`F15`**: Dropped position-dependent `seq_num` from `build_social_queue()` `item_id` (`YYYY-MM-DD-{media_type}-{story_id}`) and added `_item_identity()` (`(run_date, media_type, story_id)`) so legacy `seq_num` IDs still deduplicate cleanly.
    - **`F6` & `F14`**: Extracted `schedule_social_items()` (and `_load_local_queue()`) so `schedule` reads prior local `social_queue.json` + R2 before writing, skips Facebook scheduling when `fb_post_id` is already persisted (preserving out-of-slice local entries and mirroring `fb_post_id` to R2), updates still-`queued` IG items in place on reschedule without re-uploading media, skips terminal IG entries, avoids overwriting existing local `social_queue.json` on `--dry-run`, and writes R2 only when `dirty`.
  - Added `test_build_social_queue_f15_item_id_independent_of_position` and `test_schedule_social_items_f6_and_f14_idempotent_fb_and_ig_reschedule` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Checked off **Task 11.3** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 91]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New `schedule_social_items()` helper in `src/meta_uploader.py`; `item_id` format drops `seq_num` (legacy IDs matched via `_item_identity()`).
- **Bugs Fixed**:
  - `F6`: Rerunning `schedule` previously called Facebook scheduling unconditionally, creating duplicate posts.
  - `F14`: Rerunning `schedule` with a new start time previously re-uploaded media to R2 and silently skipped updating the existing queued IG entry.
  - `F15`: Reordering or inserting stories changed `seq_num` inside `item_id`, bypassing deduplication.
- **Breaking Changes**: None (legacy `YYYY-MM-DD-NN-{media_type}-{story_id}` records remain matched via `(run_date, media_type, story_id)`).

---

## [Entry 105] - 2026-12-29 (Phase 11 P0 Fixes: `F1`, `F2`, `F5` & `F11`)
- **Feature Added / Modified**:
  - **Task 11.1 (`F1`, `F2`, `F5`)** in [`src/meta_uploader.py`](src/meta_uploader.py):
    - Added optional `failed_at_utc: Optional[str] = None` to `SocialQueueItem`, recorded it on publish failure, cleared it on success, and updated `prune_queue_and_r2()` to age `failed` items from `failed_at_utc` (legacy fallback to `scheduled_at_utc`). **Rollout note**: merge to `main` before writers emit `failed_at_utc` because `SocialQueueItem` sets `extra="forbid"`.
    - Split `publish_instagram_item()` into `try / except / else` inside `publish_due_items()` so post-publish `r2.save_queue()` and `r2.delete_object()` errors log redacted `[WARN]` messages without flipping `ig_status` to `"failed"` or double-counting `failed_count`.
    - Added `test_publish_due_items_f1_retention_counts_from_failure_time`, `test_publish_due_items_f2_isolated_post_publish_errors`, and `test_publish_due_items_f5_cleanup_deletes_and_saves_queue` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - **Task 11.2 (`F11`)** in [`src/uploader.py`](src/uploader.py):
    - Updated `resolve_publish_at()` to reject non-future (`parsed <= now_dt`) `--publish-at` overrides, matching the `--schedule` guard, and added regression assertions in [`tests/test_uploader.py`](tests/test_uploader.py).
  - Recorded durable queue/scheduler gotchas in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), checked off Tasks 11.1 & 11.2 in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 90]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `src/uploader.py`, `tests/test_meta_uploader.py`, `tests/test_uploader.py`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `SocialQueueItem` gains optional `failed_at_utc: Optional[str] = None`; `resolve_publish_at()` now raises `ValueError` for non-future `--publish-at` timestamps.
- **Bugs Fixed**:
  - `F1`: Overdue failed IG items previously aged from `scheduled_at_utc`, deleting media and history prematurely on the same run they failed.
  - `F2`: Exceptions in post-publish `r2.save_queue()` or `r2.delete_object()` previously fell into the publish `except` block and overwrote `published` with `failed`.
  - `F11`: `--publish-at` previously checked timezone offset only and allowed past timestamps to reach YouTube.
- **Breaking Changes**: None (merge `main` before writing `failed_at_utc` into shared R2 queues; callers passing past `--publish-at` timestamps now fail loudly as intended).

---

## [Entry 104] - 2026-12-29 (Add Phase 11 Code Review Hardening Roadmap)
- **Feature Added / Modified**:
  - Verified all 20 findings (`F1`–`F20`) from `NAFO code review findings – Findings.md` against `dev` at `ceabeaf` and added **Phase 11: Code Review Hardening** (**Tasks 11.1–11.9**) to [`docs/ROADMAP.md`](docs/ROADMAP.md) ordered from merge blockers (`F1`, `F2`, `F5`) and YouTube scheduling safety (`F11`) to idempotency, queue integrity, retry/pacing, upload safety, video-review gating, citation/resume fixes, and fact/vision/licence QA.
  - Recorded verified precision notes: `F2` covers both post-publish `r2.save_queue()` (L720) and `r2.delete_object()` (L724); `F1` notes `extra="forbid"` rollout ordering with `main`; `F7` notes missing `_redact_secret()` on L948/L960; `F9` distinguishes Instagram (no QA/approval check) from YouTube (already runs automated QA + script approval, missing human video-review sign-off).
  - Archived `[Entry 89]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (roadmap tracking update only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 103] - 2026-12-29 (Auto-Cleanup Stale Failed R2 Media & Old Queue History)
- **Feature Added / Modified**:
  - Added `DEFAULT_FAILED_MEDIA_RETENTION_DAYS = 7`, `DEFAULT_QUEUE_HISTORY_RETENTION_DAYS = 30`, and `prune_queue_and_r2()` in [`src/meta_uploader.py`](src/meta_uploader.py). Called automatically from `publish_due_items()` when `cleanup_r2=True` and `not dry_run` (saving `queues/social_queue.json` only when something was actually deleted/pruned).
  - Deletes R2 media for `failed` items older than `7` days while preserving their queue record (`r2_keys`/`public_urls` cleared, `ig_error` kept); drops terminal (`published`/`skipped`/`failed`) items older than `30` days after deleting any leftover R2 keys. Never touches `queued` or `pending` items.
  - Added optional `--failed-retention-days` and `--history-retention-days` flags to `publish-due` CLI (defaults apply automatically to `.github/workflows/social_publish.yml` without workflow edits).
  - Added `test_prune_queue_and_r2_retention_and_safety` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) and archived `[Entry 88]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `publish_due_items()` adds optional `failed_retention_days` (default `7`) and `history_retention_days` (default `30`) kwargs; CLI `publish-due` adds matching flags.
- **Bugs Fixed**: None (prevents orphaned R2 media from unretried failed posts and unbounded growth of `queues/social_queue.json`).
- **Breaking Changes**: None.

---

## [Entry 102] - 2026-12-29 (Log Redacted Instagram Publish Errors in `publish_due_items`)
- **Feature Added / Modified**:
  - Added `_redact_secret()` (regex + exact token match for `access_token=...`) in [`src/meta_uploader.py`](src/meta_uploader.py) and updated the `except Exception` block in `publish_due_items()` to print `[ERROR] Failed to publish IG {item.item_id} ({item.title}): {err_text}` (`flush=True`) and store the redacted string in `item.ig_error` so GitHub Actions logs expose failure causes without leaking `META_PAGE_ACCESS_TOKEN`.
  - Added `test_publish_due_items_logs_and_redacts_failure` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) covering stdout error logging and `access_token` redaction in both stdout and persisted `queues/social_queue.json`.
  - Archived `[Entry 87]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (logging & secret-redaction safeguard only).
- **Bugs Fixed**: GitHub Actions `publish-due` failures previously swallowed exception text into `item.ig_error` on R2 without printing it to stdout, making CI diagnostics blind; raw `httpx.HTTPStatusError` strings on Graph API `GET` polling URLs could also contain `access_token=<secret>` in `item.ig_error`.
- **Breaking Changes**: None.

---

## [Entry 101] - 2026-12-28 (Record Flexible Pacing & Duration Target Decision — Task 10.7)
- **Feature Added / Modified**:
  - Recorded owner decision for **Task 10.7** in [`config/channel.yaml`](config/channel.yaml) comments: keep `stories_per_episode: 10`, treat `target_duration_minutes: 9.0` as a flexible pacing hint (no hard 9-min cap — longer/shorter episodes allowed based on news depth), and keep `min/max_beats_per_story` (`6–8`) and `beat_max_sec: 5.5` as soft guidance / advisory QA warnings only (existing `src/qa.py` behavior unchanged).
  - Marked Task 10.7 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) (all Phase 8–10 roadmap items complete) and archived `[Entry 86]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation/comments only; config values unchanged).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 100] - 2026-12-28 (Stage 4 Cross-Beat Remote Search Prefetch & Profiling — Task 10.11)
- **Feature Added / Modified**:
  - Profiled `output/2026-12-28` Stage 4 (`75` beats, `287.063s` wall clock in `logs/run_logs.db`): card rendering (`13` cards) `0.899s`, local FTS5 + relevance filter (`62` photo beats) `0.370s` (`50` hits / `12` misses vs current `catalog.db`), sample remote search `0.503–0.907s`/beat and top-1 download `0.184–0.921s`/beat (`~58s` est. max for `45` fresh downloads). **Finding**: Vision QA dominates (`~79%` of wall clock; Task 10.1's `5s` `VisionGate` pacing floor sets the serial ceiling).
  - Updated [`src/visuals/resolver.py`](src/visuals/resolver.py): extracted `_beat_wants_photo()` and `_effective_query()`, added `_identify_local_miss_beats()` and thread-safe `_run_beat_remote_search()` (isolated `local_skip: set[str]`, inner `max_workers=1` so total concurrency stays bounded), and added optional `prefetched_remote` kwarg to `resolve_stock_image_for_beat()`. `resolve_visuals_for_episode()` now prefetches remote searches **only** for local-miss beats (`len(miss_beats) > 1 and max_workers > 1`), keeping `catalog.db`, selection, `rate_limited_providers`, Vision QA, and file writes strictly on the main thread in beat order.
  - Added barrier-verified test `test_cross_beat_remote_prefetch_is_concurrent_skips_local_hits_and_deterministic` in [`tests/test_visuals.py`](tests/test_visuals.py) (`21 passed, 6 warnings in 7.92s`, `flake8` & `black` clean); 8-beat simulated HTTP benchmark improved from `9.347s` (`max_workers=1`) to `2.665s` (`max_workers=4`, **3.51× faster**) with exact deterministic parity.
  - Marked Task 10.11 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 85]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/resolver.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `resolve_stock_image_for_beat()` accepts optional `prefetched_remote: Optional[tuple[list[StockCandidate], set[str]]] = None`.
- **Bugs Fixed**: None (eliminates sequential per-beat remote search waits across local-miss beats with zero wasted API calls on local-hit beats and zero shared mutable state across threads).
- **Breaking Changes**: None.

---

## [Entry 99] - 2026-12-28 (Patch/Review CLI Helper & Doc Consistency — Tasks 10.8 & 10.9)
- **Feature Added / Modified**:
  - **Task 10.8**: Added [`src/patch_helper.py`](src/patch_helper.py) (`python -m src.patch_helper`) with typed helpers and CLI subcommands: `stock lookup` (`--id`, `--key`, `--query`), `stock ban` (`--id` / `--key`, `--reason`), and `audio resplit` (`--date`, `--beats`, optional `--source-wav`, `--split-at`, `--min-segment-sec`, `--no-trim`, `--no-concat`). Reuses `StockCatalog` (no ad-hoc SQLite queries/column guessing) and Pydantic `SpeechWindow` / `BeatAudioTiming` / `TtsTimingsReport` models with atomic `os.replace` writes to `audio/timings.json`.
  - Added [`tests/test_patch_helper.py`](tests/test_patch_helper.py) covering provider-key parsing, lookup/ban persistence (and rejected lookup), DP re-splitting, manual `split_points_sec`, out-of-bounds validation, and strict `TtsTimingsReport` reload.
  - **Task 10.9**: Aligned `AGENTS.md` Lifecycle Step 4 with Rule 11 (targeted `pytest` vs full `pytest -v` only for shared core changes/requests), updated `docs/CURRENT_STATE.md` TTS batching note from "batch narration per story" to `single_batch` (up to `18` beats / `1,800` chars; `2026-12-28` used `5` API calls under `10 RPD`), and clarified `true_peak_db: -1.0` (QA warning threshold) vs `-1.5 dBTP` headroom / `-1.2 dB` limiter pre-AAC in `src/assembler/audio.py` and `±3.5 LUFS` QA tolerance in `src/qa.py`.
  - Updated [`GUIDE.md`](GUIDE.md) (`src/patch_helper.py`, `tests/test_patch_helper.py`), marked Tasks 10.8 & 10.9 `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 84]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/patch_helper.py`, `tests/test_patch_helper.py`, `AGENTS.md`, `docs/CURRENT_STATE.md`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Added standalone CLI module `src/patch_helper.py` (no changes to existing manifest schemas or pipeline stages).
- **Bugs Fixed**: None (eliminates manual SQLite column guessing during stock bans and Pydantic `ValidationError` retries when re-splitting `audio/timings.json` beats; removes doc drift in `AGENTS.md` and `docs/CURRENT_STATE.md`).
- **Breaking Changes**: None.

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
  - Added optional `max_stories: Optional[int] = None` to `check_source_citations` in [`src/qa.py`](src/qa.py) and wired `run_prepublish_qa` to pass `cfg.channel.channel.stories_per_episode`, failing QA if `len(script.stories_used) > max_stories`.
  - Updated [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (`stories_per_episode == 10`) and added regression tests in [`tests/test_config_loader.py`](tests/test_config_loader.py) and [`tests/test_qa.py`](tests/test_qa.py).
  - Updated [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 10.7), and archived `[Entry 75]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/qa.py`, `tests/test_scriptwriter.py`, `tests/test_config_loader.py`, `tests/test_qa.py`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `ChannelMetaConfig.stories_per_episode` and `test_stories_per_episode` now enforce `le=10`; `check_source_citations` accepts `max_stories` and `run_prepublish_qa` enforces it.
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

---

## [Entry 71] - 2026-12-27 (Cloudflare Worker R2 Smart Due-Item Check)
- **Feature Added / Modified**:
  - Updated [`infra/cf_cron_worker/worker.js`](infra/cf_cron_worker/worker.js), [`wrangler.toml`](infra/cf_cron_worker/wrangler.toml), and [`README.md`](infra/cf_cron_worker/README.md) so the Worker checks `queues/social_queue.json` via R2 binding `QUEUE_BUCKET` (or optional `QUEUE_PUBLIC_URL` fallback) before calling GitHub Actions.
  - When `0` items are `queued` and due (`scheduled_at_utc <= now`), the Worker skips the `workflow_dispatch` call completely (`0` idle GitHub Actions minutes burned overnight or after the queue finishes); if neither binding nor URL is configured, it falls back to dispatching unconditionally.
  - Verified JavaScript syntax with `node --check infra/cf_cron_worker/worker.js` (`JS syntax OK`).
  - Archived `[Entry 56]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `infra/cf_cron_worker/worker.js`, `infra/cf_cron_worker/wrangler.toml`, `infra/cf_cron_worker/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (Worker skips empty/future ticks when `QUEUE_BUCKET` R2 binding is attached in Cloudflare Dashboard).
- **Bugs Fixed**: Avoided burning idle GitHub Actions minutes on private repos when no Instagram items are due.
- **Breaking Changes**: None.

---

## [Entry 70] - 2026-12-27 (Cloudflare Worker Cron Trigger for Instagram `publish-due`)
- **Feature Added / Modified**:
  - Added zero-dependency Cloudflare Worker cron trigger under [`infra/cf_cron_worker/`](infra/cf_cron_worker/) (`worker.js`, `wrangler.toml`, `README.md`) to fire every 15 minutes (`*/15 * * * *`) and dispatch `.github/workflows/social_publish.yml` via the GitHub Actions `workflow_dispatch` API, bypassing GitHub's unreliable `schedule` cron.
  - Uses minimal-scope fine-grained PAT secret `GITHUB_DISPATCH_TOKEN` (`Actions: Read and write` on `Shubham496/NAFO` only); `/fetch` returns only `{ ok: true, service: "nafo-ig-cron-trigger" }` with no public trigger endpoint or secrets exposed.
  - Archived `[Entry 55]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `infra/cf_cron_worker/worker.js`, `infra/cf_cron_worker/wrangler.toml`, `infra/cf_cron_worker/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (deployment helper added; existing `social_publish.yml` unchanged until Worker is verified live).
- **Bugs Fixed**: Addresses dropped/delayed GitHub Actions `*/15` scheduled runs that left Instagram Reels/Carousels overdue while Facebook native scheduling posted on time.
- **Breaking Changes**: None.

---

## [Entry 69] - 2026-12-27 (Meta Queue Per-Item Save Durability & `--max-per-run` Cap)
- **Feature Added / Modified**:
  - Updated `publish_due_items` in [`src/meta_uploader.py`](src/meta_uploader.py) to persist the Cloudflare R2 queue (`r2.save_queue`) immediately after **each** item publishes or fails instead of only once at the end of the batch, so a runner timeout or mid-batch crash never causes already-published Instagram Reels/Carousels to be re-published.
  - Added optional `max_per_run: Optional[int] = None` parameter and `--max-per-run` CLI flag to `publish-due` for paced catch-up runs when recovering from delayed cron triggers.
  - Added `test_publish_due_items_saves_per_item_and_respects_max_per_run` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) (`8 passed`, `flake8` & `black --check` clean).
  - Archived `[Entry 54]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Optional `--max-per-run` CLI flag added to `python -m src.meta_uploader publish-due` (default unlimited).
- **Bugs Fixed**: Prevented potential duplicate Instagram posts when a multi-item `publish-due` batch times out or crashes mid-run before persisting queue state.
- **Breaking Changes**: None.

---

## [Entry 68] - 2026-12-27 (Raise Bottom Text Safe Zones Above YouTube Bar & Shorts/Reels UI)
- **Feature Added / Modified**:
  - Updated `visual_zone_height` (`1240 -> 920`) in [`config/channel.yaml`](config/channel.yaml) and refactored `mews_9x16` `_render_lower_third_overlay` in [`src/assembler.py`](src/assembler.py) to accept `visual_zone_h` and keep all badge/headline/`english_text`/source copy above `y=1480` (`>=440px` clear of the bottom edge; previously source sat at `y=1858`, only `62px` from bottom!).
  - Updated `src/cards.py` `_safe_margins` (`9:16` `bottom_pad`: `380 -> 440`, `16:9` `bottom_pad`: `64 -> 136`), `_render_intro_welcome_card` (`height - 74 -> height - 136`), and `16:9` `eng_reserve` (`255 -> 220`).
  - Lifted `16:9` overlays in [`src/assembler.py`](src/assembler.py) above YouTube's bottom video bar (~`130–136px`): `_render_split_left_overlay` source strip (`height - bar_h - 124 = 944`), `_render_lower_third_overlay` band (`y=796..1068`, headline `y=880..950`), and `_render_card_english_overlay` (`9:16` `1070..1360`, `16:9` `636..846`).
  - Updated [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py) (`y=1525 -> 1455`) and added pixel regression test `test_bottom_safe_zones_clear_youtube_and_shorts_ui` in [`tests/test_assembler.py`](tests/test_assembler.py) (`20 passed, 5 warnings`, `flake8` & `black --check` clean; visually inspected `9:16` and `16:9` mockups).
  - Archived `[Entry 53]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/cards.py`, `src/assembler.py`, `tests/test_cards_and_qa.py`, `tests/test_assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `mews_9x16` `visual_zone_height` is now `920`; `_render_lower_third_overlay` accepts optional `visual_zone_h`.
- **Bugs Fixed**: Prevented bottom source/headline/`english_text` copy from being covered by the YouTube player bar (`16:9`) and Shorts/Reels channel name, caption, and progress bar (`9:16`).
- **Breaking Changes**: None.

---

## [Entry 67] - 2026-12-27 (Complete NAFO Cobalt Logo Suite, Fix Preview Clipping & Refresh `output/design_kit/`)
- **Feature Added / Modified**:
  - Added `render_wordmark_logo` and `render_logo_variants` in [`src/theme.py`](src/theme.py) and wired them into `generate_brand_assets` so `python -m src.theme` generates the full `nafo_cobalt_redesign` logo suite in `assets/brand/`: `logo.png`, `logo_light.png`, `logo_navy.png`, `logo_transparent_white.png`, `logo_transparent_dark.png`, and `logo_badge.png`.
  - Added vector master SVGs [`assets/brand/logo.svg`](assets/brand/logo.svg) (white on cobalt `#1A3FD4`) and [`assets/brand/logo_light.svg`](assets/brand/logo_light.svg) (navy `#0C1747` on white `#FFFFFF`).
  - Fixed right-edge text clipping in `render_theme_preview` ([`src/theme.py`](src/theme.py)): scaled `DISPLAY` specimen (`42 -> 30px`) and stat callout headline (`52 -> 38px`) to fit `Archivo-Black`, and removed stale `"maroon"` wording.
  - Updated [`tests/test_theme.py`](tests/test_theme.py) to validate all 9 `generate_brand_assets` outputs and transparent alpha corners (`5 passed`, `flake8` & `black --check` clean).
  - Completely refreshed stale git-ignored `output/design_kit/` (previously 17–23 Dec `nafo_crimson_wire` maroon files): synced all fresh `assets/brand/` & `assets/brand/social/` files, current `config/theme.yaml`, `assets/templates/briefing_16x9.yaml`, `frame_news_*.png`, updated `output/design_kit/DESIGN_GUIDE.md`, and replaced stale `sample_renders/` with `2026-12-26` cobalt thumbnail/cards/carousel slides.
  - Archived `[Entry 52]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/theme.py`, `tests/test_theme.py`, `assets/brand/logo.svg`, `assets/brand/logo_light.svg`, `Changes_logs.md`, `docs/Changes_logs_old.md` (plus regenerated git-ignored `assets/brand/*.png` and `output/design_kit/`).
- **Important Pipeline / Schema Changes**: `generate_brand_assets` now returns 5 wordmark logo keys alongside `logo_badge`, `frame_16x9`, `frame_9x16`, and `theme_preview`.
- **Bugs Fixed**: Fixed right-edge clipping and stale `"maroon"` label in `theme_preview.png`; replaced stale maroon `output/design_kit/`.
- **Breaking Changes**: None.

---

## [Entry 66] - 2026-12-26 (Hinglish TTS Style Prompt & Devanagari/Edge Audit — T-B4 & T-B5)
- **Feature Added / Modified**:
  - **T-B4**: Added configurable `AudioConfig.tts_style_prompt` in [`config/channel.yaml`](config/channel.yaml) and [`src/config_loader.py`](src/config_loader.py) (`"Natural Indian English-Hindi (Hinglish) news-anchor style, clear, confident, moderate pace; pronounce English words in English."`), plus `DEFAULT_HINGLISH_STYLE_PROMPT`, `resolve_tts_style_prompt`, and `_build_tts_contents` in [`src/tts.py`](src/tts.py).
  - Verified against official Gemini 3.8 TTS docs: `gemini-3.8-*` treats plain `text` strictly as a verbatim transcript and reads inline stage directions aloud, so `_build_tts_contents` sends `types.Part(text=..., speech_metadata=types.SpeechMetadata(style=...))` on `gemini-3.8-*` models and plain-text prefix only on legacy `gemini-3.1-flash-tts-preview` fallback. `generate_tts_for_episode` records `voice_style_prompt` in `audio/timings.json`; `tts_cache.json` fingerprints are kept unchanged so existing cached WAVs are not unexpectedly invalidated. No live TTS API call was executed (awaiting owner approval for `output/samples/sample16_hinglish.wav`).
  - Added `test_tts_style_prompt_metadata_and_legacy_fallback` in [`tests/test_tts.py`](tests/test_tts.py) (`21 passed, 4 warnings` across `test_tts.py`, `test_config_loader.py`, `test_config_and_schemas.py`; `flake8` & `black --check` clean).
  - **T-B5**: Audited Devanagari / Microsoft Edge headless usage across `src/`, `tests/`, `assets/fonts/`, and docs — zero Edge code paths exist, `PIL.features.check("raqm")` is `False` on Windows `.venv`, and `assets/fonts/` only bundles `Archivo` TTFs (`scriptwriter.py` rejects Devanagari `[\u0900-\u097F]`). Removed stale Edge mentions from [`GUIDE.md`](GUIDE.md) and replaced the note in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) with the audit findings (keeping `devanagari` key in `config/theme.yaml` / `src/theme.py` for schema compatibility).
  - Marked `T-B4` and `T-B5` `[x]` in [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`docs/tasks/TASK_structure_and_hinglish_fixes.md`](docs/tasks/TASK_structure_and_hinglish_fixes.md); archived `[Entry 51]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/tts.py`, `tests/test_tts.py`, `GUIDE.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `docs/tasks/TASK_structure_and_hinglish_fixes.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Optional `AudioConfig.tts_style_prompt` added; `audio/timings.json` now records `voice_style_prompt`.
- **Bugs Fixed**: Prevented Gemini 3.8 TTS from reading style directions aloud by passing them through `Part.speech_metadata.style` instead of plain `text`.
- **Breaking Changes**: None.

---

## [Entry 65] - 2026-12-26 (Add High-Signal Comments & Missing Docstrings — Batch 4 / Complete)
- **Feature Added / Modified**:
  - Completed concise "why" comments and missing docstrings across the remaining 5 `src/*.py` modules: [`src/thumbnail.py`](src/thumbnail.py) (`+3` comments + `black` wrap cleanup), [`src/tts.py`](src/tts.py) (`+7`), [`src/theme.py`](src/theme.py) (`+6` + `black` blank line), [`src/visuals.py`](src/visuals.py) (`+10`), and [`src/assembler.py`](src/assembler.py) (`+6`).
  - Zero behavior changes; verified with targeted `pytest` (`28 passed, 16 warnings`), `flake8`, and `black --check` (`5 files would be left unchanged`).
  - Archived `[Entry 50]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/thumbnail.py`, `src/tts.py`, `src/theme.py`, `src/visuals.py`, `src/assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (comments, docstrings, and `black` formatting only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 64] - 2026-12-26 (Add High-Signal Comments & Missing Docstrings — Batch 3)
- **Feature Added / Modified**:
  - Added concise "why" comments and missing docstrings across [`src/social_export.py`](src/social_export.py) (`+11`), [`src/scriptwriter.py`](src/scriptwriter.py) (`+11`), and [`src/visual_qa.py`](src/visual_qa.py) (`+4`).
  - Zero behavior changes; verified with targeted `pytest` (`20 passed, 1 warning`), `flake8`, and `black --check` (`3 files would be left unchanged`).
  - Archived `[Entry 49]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_export.py`, `src/scriptwriter.py`, `src/visual_qa.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (comments and docstrings only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 63] - 2026-12-26 (Add High-Signal Comments & Missing Docstrings — Batch 2)
- **Feature Added / Modified**:
  - Added concise "why" comments and missing docstrings across the next 4 modules with zero block comments: [`src/config_loader.py`](src/config_loader.py) (`+6`), [`src/gather.py`](src/gather.py) (`+15`), [`src/cards.py`](src/cards.py) (`+7`), and [`src/uploader.py`](src/uploader.py) (`+7`).
  - Zero behavior changes; verified with targeted `pytest` (`21 passed, 5 warnings`), `flake8`, and `black --check` (`4 files would be left unchanged`).
  - Archived `[Entry 48]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/config_loader.py`, `src/gather.py`, `src/cards.py`, `src/uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (comments and docstrings only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 62] - 2026-12-26 (Add High-Signal Comments & Missing Docstrings to Core Modules)
- **Feature Added / Modified**:
  - Added concise "why" comments (invariants, regex gotchas, API contracts, Windows/CI fallbacks, and SQL/FTS5 notes) plus missing docstrings across the 6 highest-signal core modules: [`src/schemas.py`](src/schemas.py) (`+13`), [`src/stock_catalog.py`](src/stock_catalog.py) (`+11`), [`src/qa.py`](src/qa.py) (`+13`), [`src/pipeline.py`](src/pipeline.py) (`+17`), [`src/run_log.py`](src/run_log.py) (`+23`), and [`src/meta_uploader.py`](src/meta_uploader.py) (`+19`).
  - Zero behavior changes; verified with targeted `pytest` (`31 passed, 4 warnings`), `flake8`, and `black --check` (`6 files would be left unchanged`).
  - Archived `[Entry 47]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/schemas.py`, `src/stock_catalog.py`, `src/qa.py`, `src/pipeline.py`, `src/run_log.py`, `src/meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (comments and docstrings only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 61] - 2026-12-26 (Fix QA fps Probe, DB Hygiene Guards & Sync Outdated Docs)
- **Feature Added / Modified**:
  - Fixed `_VIDEO_RE` backtracking bug in [`src/qa.py`](src/qa.py) by extracting a dedicated `_FPS_RE` matched on the `Video:` stream line (fixes `fps: 0.0` in `qa_report.json`); added `assert info.fps == 30.0` in [`tests/test_qa.py`](tests/test_qa.py).
  - Hardened [`src/run_log.py`](src/run_log.py): added header-only `_probe_video_meta` so `chapter_*.mp4` and social Reels populate `duration_sec`/`width`/`height`/`codec`; added social indexing (`social/shorts/*/final.mp4`, `social/posts/*/slide_*.png`, `social/social_queue.json`); added `reconcile_stale_runs` + CLI `reconcile` subcommand; added regression test `test_reconcile_stale_runs_and_social_indexing` in [`tests/test_run_log.py`](tests/test_run_log.py).
  - Added `a.source_url LIKE 'http%'` filter in `StockCatalog.search_local` ([`src/stock_catalog.py`](src/stock_catalog.py)) with regression assertion in [`tests/test_stock_catalog.py`](tests/test_stock_catalog.py) so unverifiable local-path `Cached Stock` imports can never leak into episodes.
  - Repaired live SQLite DBs: reconciled stuck `running` row `2026-12-26_9253fa51` as `failed`, re-indexed `output/2026-12-26/` (all video/image/audio rows now have full metadata; `12` Reels, `72` carousel slides, `social_queue.json` indexed), and rejected `6` legacy non-HTTP `Cached Stock` rows (`1–6`) + `1` short-height row (`10`, `1080×508`) in `assets/stock/catalog.db`.
  - Synced outdated docs ([`GUIDE.md`](GUIDE.md), [`README.md`](README.md), [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), [`docs/architecture.md`](docs/architecture.md), [`docs/README.md`](docs/README.md), [`docs/tasks/nafo_reels_improvement_tasks.md`](docs/tasks/nafo_reels_improvement_tasks.md)) to reflect `nafo_cobalt_redesign`, `english_text`, `skip_intro_card`, `run_logs.db`, `meta_uploader.py`, `.github/workflows/social_publish.yml`, and removal of `output/samples/`.
  - Archived `[Entry 46]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/qa.py`, `src/run_log.py`, `src/stock_catalog.py`, `tests/test_qa.py`, `tests/test_run_log.py`, `tests/test_stock_catalog.py`, `GUIDE.md`, `README.md`, `docs/CURRENT_STATE.md`, `docs/architecture.md`, `docs/README.md`, `docs/tasks/nafo_reels_improvement_tasks.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `run_log.py` CLI adds `reconcile`; `media_files` now indexes `social_reel`, `social_carousel`, and `social_queue` roles.
- **Bugs Fixed**: Fixed `qa_report.json` `fps: 0.0` regex bug, missing `chapter_video` duration/dims in `media_files`, unindexed `social/` artifacts, stale `running` pipeline run row, and unverifiable legacy `Cached Stock` local-path eligibility in `catalog.db`.
- **Breaking Changes**: None.

---

## [Entry 60] - 2026-12-26 (Block Framing-Word & Missing-Place Stock False Positives + Log Vision QA Fallbacks)
- **Feature Added / Modified**:
  - Added framing/composition stop-words (`close`, `closeup`, `shot`, `wide`, `angle`, `macro`, `focus`, `background`, `detail`, `texture`, `overhead`, `aerial`, `portrait`, `landscape`, `indoor`, `outdoor`, etc.) to `_GENERIC_QUERY_TOKENS` in [`src/visuals.py`](src/visuals.py) so generic photography terms cannot spoof 2-token subject overlap.
  - Added a structural place-noun guard in `evaluate_candidate_relevance` ([`src/visuals.py`](src/visuals.py)): when a query contains a place noun (`building`, `court`, `hall`, `office`, `hq`, `parliament`, `ministry`, etc.) and fewer than 2 subject tokens overlap, candidates without a matching structural place noun fail closed.
  - Added warning logging via `_LOGGER.warning(...)` in `run_visual_qa` ([`src/visual_qa.py`](src/visual_qa.py)) whenever Gemini Vision QA raises an exception and falls back to pixel heuristics instead of failing silently.
  - Added regression test `test_relevance_rejects_framing_words_and_missing_place_nouns` in [`tests/test_visuals.py`](tests/test_visuals.py) (`10 passed`; `flake8` & `black` clean) and rejected mislabeled mallard duck asset `237` in `assets/stock/catalog.db`.
  - Archived the oldest `[Entry 45]` (Instagram review) to [`docs/Changes_logs_old.md`](Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals.py`, `src/visual_qa.py`, `tests/test_visuals.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Fixed `2026-12-26` production contact-sheet catches where `beat_65` (`electronic voting machine close up`) matched a mallard duck via `"close up"` and `beat_66` (`indian city municipal building`) matched a yellow street-sweeper broom via `"municipal"` when Vision QA fell back to heuristics silently; both now fail closed to `local_card`.
- **Breaking Changes**: None.

---

## [Entry 59] - 2026-12-26 (Fix Missing Pillow Dependency in Instagram Publisher GitHub Action)
- **Feature Added / Modified**:
  - Added `pillow` to the `pip install` step in [`.github/workflows/social_publish.yml`](../.github/workflows/social_publish.yml) (`src.meta_uploader` imports `src.config_loader` -> `src.theme` -> `PIL` at module load time).
  - Added regression test `test_social_publish_workflow_installs_pillow` in [`tests/test_meta_uploader.py`](../tests/test_meta_uploader.py).
  - Archived the oldest `[Entry 45]` (Meta Graph API Scheduler) to [`docs/Changes_logs_old.md`](Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `.github/workflows/social_publish.yml`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Fixed `publish-due` exit code 1 (`ModuleNotFoundError: No module named 'PIL'`) in the `Instagram Scheduled Publisher` GitHub Actions workflow.
- **Breaking Changes**: None.

---

## [Entry 58] - 2026-12-26 (Sync GUIDE.md With Complete English Overlay, Hard-Cut Card & Stock Guard Updates)
- **Feature Added / Modified**:
  - Updated [`GUIDE.md`](GUIDE.md) to reflect commits `a92b93d`, `ec6423f`, `62ddb9e`, and `cc6eb75`: optional `ScriptBeat.english_text` complete-sentence overlay, adaptive compact card sizing in `src/cards.py`, hard-cut card boundaries (`concat=n=2`) and disabled cobalt stat bar in `src/assembler.py`, local filename/India-vs-US stock relevance guards in `src/visuals.py`, and `output/samples/english_lines_test/` (`briefing_16x9` + `reels_9x16`).
  - Archived `[Entry 44]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (documentation sync only).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 57] - 2026-12-26 (Display Complete English Beat Translation On Screen At Once)
- **Feature Added / Modified**:
  - Updated `render_chapter_segment` in [`src/assembler.py`](src/assembler.py) to display each beat's **complete** `english_text` on screen at once (no `step 1/3` chunk chopping, no progress dots, single clean overlay PNG per beat) instead of splitting one sentence into sequential fragments.
  - Updated `_draw_english_caption_strip`, `_render_card_english_overlay`, `_render_lower_third_overlay`, and `_render_split_left_overlay` in [`src/assembler.py`](src/assembler.py) to auto-fit up to 4–5 balanced lines (`max_lines=5`, shrinking smoothly down to `26px` only when needed) inside the enlarged reading boxes freed up by `[Entry 56]`.
  - Updated `test_english_text_one_line_at_a_time_splitting_and_filter` in [`tests/test_assembler.py`](tests/test_assembler.py) (`5 passed` in `test_assembler.py`; `flake8` & `black` clean) and re-rendered/verified both `output/samples/english_lines_test/` clips (`briefing_16x9` + `reels_9x16`).
  - Archived `[Entry 43]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/assembler.py`, `tests/test_assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`english_text` field unchanged; `split_english_lines` helper retained).
- **Bugs Fixed**: Stopped chopping a beat's single English sentence into partial chunks across 3 separate frames.
- **Breaking Changes**: None.

---

## [Entry 56] - 2026-12-26 (Compact Card Titles & Bigger One-Line English Reading Box + Unit Keep-Together)
- **Feature Added / Modified**:
  - Updated `_render_maroon_stat_card` and `_render_headline_or_quote_card` in [`src/cards.py`](src/cards.py) to scale down hero stats (`340->200` on `9:16`, `220->148` on `16:9`), headlines (`104->72` / `80->58`), and labels/notes **only when `beat.english_text` is present**, reserving generous bottom reading space (`340px` `9:16` / `255px` `16:9`).
  - Updated [`src/assembler.py`](src/assembler.py) to scale down `16:9` split (`58->42px`) and `9:16` lower-third (`44px`) headlines when `english_line` is active, enlarge the reading strip text (`46–50px` bold `#FFFFFF`, `8px` `#FFD23F` bar, `r=6` dots, tighter padding), and keep `<number> <unit>` phrases together in `split_english_lines` (e.g. `105 billion dollar`, `500 billion dollar`).
  - Verified via targeted tests (`8 passed` in `test_assembler.py` + `test_cards_and_qa.py`; `flake8` & `black` clean) and re-rendered/inspected both `output/samples/english_lines_test/` clips (`briefing_16x9` + `reels_9x16`).
  - Archived `[Entry 42]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/cards.py`, `src/assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (adaptive layout triggers strictly when `beat.english_text` is set).
- **Bugs Fixed**: Eliminated cramped English line strips below oversized hero stats/headlines and stopped `split_english_lines` from breaking `"500"` / `"billion dollar"` or `"105 billion"` / `"dollar"` across steps.
- **Breaking Changes**: None.

---

## [Entry 55] - 2026-12-26 (One-Line-At-A-Time English Translation Overlay + 16:9/9:16 Test Clips)
- **Feature Added / Modified**:
  - Added optional backward-compatible `english_text: Optional[str] = None` to `ScriptBeat` in [`src/schemas.py`](src/schemas.py) for the faithful English translation of each Hinglish narration beat.
  - Added `split_english_lines`, `split_english_timings`, `_draw_english_caption_strip`, and `_render_card_english_overlay` in [`src/assembler.py`](src/assembler.py) and wired hard-cut line-by-line chunk concatenation (`ov{idx}c{c_i}` / `en{idx}c{c_i}`) across `16:9` split `stock_photo`, `16:9`/`9:16` full-bleed `local_card`, and `9:16` `stock_photo` lower-thirds (with `#FFD23F` left accent bar + progress dots; unchanged when `english_text` is `None`).
  - Added `test_english_text_one_line_at_a_time_splitting_and_filter` in [`tests/test_assembler.py`](tests/test_assembler.py) (`11 passed` across `test_assembler.py` + `test_config_and_schemas.py`; `flake8` and `black` clean).
  - Rendered and visually inspected two real-audio test clips (`output/samples/english_lines_test/briefing_16x9/final.mp4` and `reels_9x16/final.mp4`, 4 beats from `2026-12-26`, 0 extra TTS quota).
  - Archived `[Entry 41]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/schemas.py`, `src/assembler.py`, `tests/test_assembler.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `ScriptBeat` adds optional `english_text: Optional[str] = None` (backward-compatible).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 54] - 2026-12-26 (Hard-Cut Card Boundaries, Cobalt Stat Bar Fix & Local Filename Relevance Guard)
- **Feature Added / Modified**:
  - Updated `render_chapter_segment` in [`src/assembler.py`](src/assembler.py) to normalize base clips (`format=rgba,setsar=1,settb=AVTB,setpts=PTS-STARTPTS`) and run `xfade` **only** between adjacent photo beats (`base_has_photo[idx - 1] and base_has_photo[idx]`); transitions touching a full-screen `local_card` now hard-cut via `concat=n=2:v=1:a=0` with zero `pad_xf` overlap so baked card text (e.g. `"$105 Billion"`) never ghosts across the next beat's photo panel.
  - Disabled the legacy animated yellow `_render_stat_accent_bar` overlay on `nafo_cobalt_redesign` in [`src/assembler.py`](src/assembler.py) (`theme.name != "nafo_cobalt_redesign"`), removing the strikethrough over `stat_note` on 9:16 Reel `#7` and the floating bar on 16:9 `stat_card`s / downgraded `beat_17`.
  - Updated `_filter_local_records` in [`src/visuals.py`](src/visuals.py) to stop scoring legacy mislabeled `filename`/`query_history` tokens once `tags` or `description` exist, and added an `india/indian` civic/flag vs. explicit US landmark/flag rule to `_SUBTYPE_CONFLICT_RULES`.
  - Updated [`tests/test_assembler.py`](tests/test_assembler.py) (`ch1` card boundaries use `concat`, no `_bar.png`) and added `test_local_filename_cannot_spoof_relevance_when_tags_or_desc_exist` in [`tests/test_visuals.py`](tests/test_visuals.py) (`13 passed`; `flake8` and `black` clean).
  - Archived `[Entry 40]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/assembler.py`, `src/visuals.py`, `tests/test_assembler.py`, `tests/test_visuals.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (filter-graph transition logic and local stock scoring tightened only).
- **Bugs Fixed**: Eliminated `b39 -> b40` `"llion"` `xfade` ghosting, 9:16 `stat_card` yellow divider strikethrough, and filename-spoofed local stock matches (`b52` handcuffs for cyber analyst, `b30` US *Milford Police HQ* for Indian platform laws).
- **Breaking Changes**: None.

---

## [Entry 53] - 2026-12-26 (`media_files` SQL Table, Attribution Credits & Episode Indexer)
- **Feature Added / Modified**:
  - Extended [`src/run_log.py`](src/run_log.py) (`logs/run_logs.db`) with the `media_files` table (file path, type, MIME, extension, size, duration, dimensions, codec, sample rate, `thumbnail_path`, provider, license, `source_url`, `attribution_text`, `credit_required`, `approved`), 4 indexes, and the `v_episode_media_overview` view.
  - Added `upsert_media_file`, `register_episode_media`, `list_media_files`, `episode_media_overview`, and `attribution_credits` plus CLI commands `index`, `media`, `episodes`, and `credits`; wired auto-indexing into `run_pipeline` in [`src/pipeline.py`](src/pipeline.py) after `visuals`/`render`/`qa` runs.
  - Added unit test `test_media_files_indexing_overview_and_credits` in [`tests/test_run_log.py`](tests/test_run_log.py), indexed `output/2026-12-26/` into `logs/run_logs.db`, and archived `[Entry 39]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/run_log.py`, `src/pipeline.py`, `tests/test_run_log.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `logs/run_logs.db` adds `media_files` + `v_episode_media_overview` (idempotent migration on existing DB).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 52] - 2026-12-26 (SQLite Run & Activity Log Table — `src/run_log.py`)
- **Feature Added / Modified**:
  - Added [`src/run_log.py`](src/run_log.py) with stdlib `sqlite3` schema (`logs/run_logs.db`, git-ignored under `logs/`): `pipeline_runs`, `activity_logs`, 6 indexes, and `v_stage_timing_summary` view, plus `RunLogDB`, `track_action` context manager, `get_git_short_sha`, and CLI (`init`, `runs`, `logs`, `summary`, `log`).
  - Wired optional `run_log: Optional[RunLogDB] = None` into `run_pipeline` in [`src/pipeline.py`](src/pipeline.py) and enabled it by default in CLI `main()` so every real pipeline run and stage records start/end timestamps, duration, status, error info, item count, primary artifact size, and git commit SHA.
  - Added unit tests in [`tests/test_run_log.py`](tests/test_run_log.py), initialized `logs/run_logs.db`, updated [`GUIDE.md`](GUIDE.md), and archived `[Entry 38]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/run_log.py`, `src/pipeline.py`, `tests/test_run_log.py`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New optional `run_log` & `triggered_by` kwargs on `run_pipeline`; CLI runs write to `logs/run_logs.db`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 51] - 2026-12-26 (Mandatory Lowest-Token AI Video Review Policy)
- **Feature Added / Modified**:
  - Added `AGENTS.md` TL;DR #10 and Rule #22 mandating pre-handoff AI visual review of every generated video using the lowest-token strategy verified against official Gemini API tokenization docs (`tokens.md`, `media-resolution.md`): beat-level `ffmpeg` keyframe contact sheets + transition boundaries + `thumbnail.png` + `qa_report.json` (~80–95% fewer visual tokens than 1 FPS full video), with `final.mp4` preferred over watching all `chapter_*.mp4` parts separately (same duration, extra overhead, no audio) and single `chapter_XX.mp4` reserved for targeted single-chapter re-checks.
  - Recorded the exact 510s/74-beat/14-chapter token breakdown in `docs/CURRENT_STATE.md` and updated Step 4 of `.agents/skills/daily-news-runbook/SKILL.md`.
  - Archived `[Entry 37]` to `docs/Changes_logs_old.md` (15-entry rolling window preserved).
- **Files Affected**: `AGENTS.md`, `docs/CURRENT_STATE.md`, `.agents/skills/daily-news-runbook/SKILL.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Process/governance rule only; no code or manifest schema changes.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 50] - 2026-12-26 (Review Fixes: Cold Open, Numeric Stats, Left Panel, Hard-Cut Text, Peak Limiter & Batching — Slices 2-6)
- **Feature Added / Modified**:
  - **Slice 2 — Numeric `stat_card` gate & cold-open start**: Added `skip_intro_card` (`true` in [`config/channel.yaml`](config/channel.yaml)) in [`src/config_loader.py`](src/config_loader.py) and `is_numeric_stat_value` in [`src/scriptwriter.py`](src/scriptwriter.py). Stage 2 now opens directly on Story 1 (no 3s intro screen) and downgrades digit-less `stat_card` beats (like `"High Endurance"`) to `headline_card`; [`src/cards.py`](src/cards.py) enforces the same defensive digit check and uses `stat_note` instead of repeating `chapter_title`.
  - **Slice 3 — Left-panel dedup & mobile-first typography**: Redesigned `_render_split_left_overlay` in [`src/assembler.py`](src/assembler.py) to drop repeated `chapter_title` lines above/below, show only `CATEGORY` next to `NAFO ■`, vertically center larger typography (`148px` hero stat, `58px` headline, `50px` label, `34–36px` fact), and render a high-contrast `#FFFFFF` source bar (`30px` bold `#0C1747` text).
  - **Slice 4 — Hard-cut text transitions**: Refactored `render_chapter_segment` in [`src/assembler.py`](src/assembler.py) so `xfade` crossfades **only** the base photo layer (`b{idx}`), while text/card overlays (`ovc{idx}`) concatenate with hard cuts (`concat=n=N:v=1:a=0`), eliminating text-on-text dissolves.
  - **Slice 5 — True-peak audio limiter**: Updated `mix_episode_audio` in [`src/assembler.py`](src/assembler.py) to leave `-1.5 dBTP` `loudnorm` headroom and append `alimiter=limit=-1.2dB:attack=5:release=50:level=disabled`, and tightened `src/qa.py` true-peak warning threshold to `target_peak` (`-1.0 dBFS`).
  - **Slice 6 — Batching, fallback hygiene & celeb/dup filter**: Pruned dead/slow scripting fallbacks in [`config/channel.yaml`](config/channel.yaml) (`gemini-3.1-flash-lite` only), added `_generate_batched_production_draft` (chunks of 3 stories) in [`src/scriptwriter.py`](src/scriptwriter.py), lowered `dedup_similarity_threshold` to `0.62`, and added film-promo keywords in [`config/sources.yaml`](config/sources.yaml).
  - Updated [`tests/test_thumbnail.py`](tests/test_thumbnail.py) (`#0C1747` navy assertion) and added regression tests in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) and [`tests/test_assembler.py`](tests/test_assembler.py) (`45 passed`, `flake8` and `black --check` clean).
  - Archived `[Entry 36]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `config/sources.yaml`, `src/config_loader.py`, `src/scriptwriter.py`, `src/cards.py`, `src/assembler.py`, `src/qa.py`, `tests/test_scriptwriter.py`, `tests/test_assembler.py`, `tests/test_thumbnail.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VideoConfig.skip_intro_card` defaults to `False` in code and is `true` in `config/channel.yaml`; production scripting runs in 3-story batches.
- **Bugs Fixed**: Eliminated 3s welcome bumper, vague non-numeric stat cards, repeated chapter label lines, small phone-unreadable source text, text-on-text `xfade` dissolves (`$105 BILLION` overlap), `-0.8 dBFS` AAC peak overshoot, dead/slow Gemini fallbacks, and single-call 2-story truncation.
- **Breaking Changes**: None.

---

## [Entry 49] - 2026-12-26 (Strict Stock Relevance Gate, Beat-Level Vision QA & Fail-Closed Cards — Slice 1)
- **Feature Added / Modified**:
  - Added `_GENERIC_QUERY_TOKENS` exclusion set in [`src/visuals.py`](src/visuals.py) and tightened `evaluate_candidate_relevance` to score strictly against `query` tokens (not noisy `story_context`), reject generic-only overlaps (e.g., `indian`, `technology`, `house`, `modern`), and require `>= 2` subject-token matches when a query has `>= 2` subject tokens.
  - Updated `resolve_stock_image_for_beat` in [`src/visuals.py`](src/visuals.py) to stop bypassing beat-level Vision QA on reused local assets with non-empty `description`, and removed the loose `_broaden_stock_query` local fallback so unmatched beats fail closed to branded `local_card` PNGs.
  - Updated `resolve_visuals_for_episode` in [`src/visuals.py`](src/visuals.py) so only `beat.visual_type == "stock_photo"` requests photos (keeping `stat_card`/`quote_card`/`headline_card` beats clean on `briefing_16x9`).
  - Added regression test `test_generic_single_token_overlap_fails_closed_to_local_card` in [`tests/test_visuals.py`](tests/test_visuals.py) covering the `2026-12-26` review mismatches, mandatory local Vision QA, fail-closed `local_card` fallback, and card preservation (`8 passed`; `flake8` and `black --check` clean).
  - Archived `[Entry 35]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/visuals.py`, `tests/test_visuals.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 4 no longer forces stock photos onto non-photo card beats in `briefing_16x9` and fails closed to `local_card` when no strict match passes QA.
- **Bugs Fixed**: Prevented off-topic reused stock photos (RBI notes for Bal Puraskar, child with phone for DRDO drone, alarm clock for DRDO stat card, farmhouse bathtub for solar, cash bundles for elections, lab workers for coal mine blast).
- **Breaking Changes**: None.

---

## [Entry 48] - 2026-12-26 (Cobalt Redesign Cards, Before-vs-After & 3 Key Points Layouts)
- **Feature Added / Modified**:
  - Redesigned `src/cards.py` to follow `docs/DESIGN_GUIDE.md` (`nafo_cobalt_redesign` palette: `#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `#FFFFFF` pure white; `Archivo` typography; flat `NAFO ■` wordmark with half-height yellow square; high-contrast `#FFFFFF` rectangular source strip with `#0C1747` bold text; `220px 80px 380px` Instagram Reel safe zone on `1080×1920`).
  - Upgraded **Big-Number Hero Stat** card (`_render_maroon_stat_card`) with `_fit_hero_stat_font` auto-scaling up to `340px` on `9:16` (`220px` on `16:9`) on full-bleed Deep Navy.
  - Upgraded **Before vs After** comparison card (`render_timeline_split_card`) to flat sharp-cornered Navy/Cobalt blocks with `#FFD23F` tags.
  - Added **3 Key Points** summary card (`render_key_points_card` + `_extract_key_points`) auto-dispatched from `render_beat_card` when 3 bullet/semicolon/newline points are supplied in `stat_note` or `on_screen_text`.
  - Removed redundant lower-third frame composite on redesigned `9:16` cards so the white source strip sits cleanly inside the `380px` Reel safe zone.
  - Updated `tests/test_cards_and_qa.py` for `nafo_cobalt_redesign` color/safe-zone assertions and added 3-key-points coverage (`3 passed` in targeted `tests/test_cards_and_qa.py`; `flake8` and `black --check` clean).
- **Files Affected**: `src/cards.py`, `tests/test_cards_and_qa.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`ScriptBeat` schema unchanged; `render_beat_card` signature preserved).
- **Bugs Fixed**: Removed unused `best_contrast_text`/`hex_to_rgb` imports in `src/cards.py`.
- **Breaking Changes**: None.

---

## [Entry 47] - 2026-12-26 (Reel Hook <=10 Words & Standalone 5-Part Arc in Scriptwriter)
- **Feature Added / Modified**:
  - Updated `build_scriptwriter_prompt` in `src/scriptwriter.py` (Week 1 Slice 1 of `docs/tasks/nafo_reels_improvement_tasks.md`) to enforce a consequence/question-first Reel opening hook (`<= 10` words, no intro/greeting, placed on frame 1's `on_screen_text`), a standalone 5-part Reel arc (`Hook -> What happened -> Why it matters -> Takeaway -> Source`, targeting `25-40s`), conversational Hinglish with varied transitions across stories, and conditional comment/share cues only when a real question fits.
  - Added `check_reel_hook_words` helper in `src/scriptwriter.py` and regression test `test_reel_hook_and_standalone_arc_rules_in_prompt` in `tests/test_scriptwriter.py` (`14 passed` in targeted `tests/test_scriptwriter.py`; `flake8` and `black --check` clean).
- **Files Affected**: `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (prompt rules & pure validator helper only; existing `script.json` schema preserved).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 45] - 2026-12-23 (Instagram News and Explainer Channel Review)
- **Feature Added / Modified**: Added a competitor and format review with recommendations for TubeProject Instagram exports.
- **Files Affected**: docs/instagram_competitor_review.md, Changes_logs.md, docs/Changes_logs_old.md.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 45] - 2026-12-24 (Meta Graph API Scheduler & GitHub Actions IG Queue Worker)
- **Feature Added / Modified**:
  - Added optional Meta Graph API & Cloudflare R2 config fields in [`src/config_loader.py`](src/config_loader.py) and placeholder keys in [`.env.example`](.env.example).
  - Created [`src/meta_uploader.py`](src/meta_uploader.py) with zero extra dependencies (`httpx`, `pydantic`, pure-stdlib AWS SigV4 R2 signing, lazy `SocialExportReport` import, and `ZoneInfo` fallback for `Asia/Kolkata` on Windows):
    - `schedule` CLI: builds alternating Reel/Carousel schedules from `social/social_export.json`, schedules **Facebook Page (`NAFO`)** posts/Reels natively (`published=false` + `scheduled_publish_time`), uploads **Instagram (`news_and_facts_only`)** media to Cloudflare R2, and saves `queues/social_queue.json` to R2.
    - `publish-due` CLI: publishes due queued IG Reels/Carousels via the 3-step container flow (`media` -> poll `FINISHED` -> `media_publish`), updates queue state in R2, and optionally deletes published media objects from R2.
  - Added [`.github/workflows/social_publish.yml`](.github/workflows/social_publish.yml) running `publish-due` every 15 minutes (`*/15 * * * *`) + manual `workflow_dispatch` with `dry_run`.
  - Added 6 mocked unit tests in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) (`86` total tests passing; `flake8` and `black` clean).
  - Archived `[Entry 30]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `.env.example`, `src/config_loader.py`, `src/meta_uploader.py`, `.github/workflows/social_publish.yml`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Adds `social_queue.json` manifest (local + R2) and optional Meta/R2 environment variables.
- **Bugs Fixed**: Avoided pulling `imageio_ffmpeg` into GitHub Actions via lazy `SocialExportReport` import and added Windows `Asia/Kolkata` timezone fallback.
- **Breaking Changes**: None.

---

## [Entry 46] - 2026-12-26 (NAFO Cobalt Redesign Theme, Archivo Fonts & Brand Assets)
- **Feature Added / Modified**:
  - Bundled static `Archivo` TTF fonts (`Archivo-Medium.ttf`, `Archivo-Bold.ttf`, `Archivo-Black.ttf`) in `assets/fonts/` for offline Pillow rendering.
  - Added and activated the `nafo_cobalt_redesign` theme preset in `config/theme.yaml`, `config/channel.yaml`, and `assets/templates/briefing_16x9.yaml` matching `docs/DESIGN_GUIDE.md` (`#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `#FFFFFF` white; all WCAG contrast checks passing).
  - Updated `render_logo_badge`, `render_news_frame_16x9`, and `render_news_frame_9x16` in `src/theme.py` to render the flat `NAFO ■` wordmark + signal yellow square mark (keeping existing dimensions and signatures intact).
  - Regenerated all reusable video & social brand assets under `assets/brand/` (`logo.png`, `logo_badge.png`, `theme_preview.png`, `frames/frame_news_16x9.png`, `frames/frame_news_9x16.png`, and `assets/brand/social/*`).
  - Organized root markdown/task docs into `docs/tasks/`, `docs/research/`, and `docs/archive/`, extracted `docs/DESIGN_GUIDE.md` from `docs/NAFO redesign.html`, and updated `AGENTS.md` with Rule #21 (Fix Once, Never Regress) and Rule #11 (targeted test gate).
  - Updated `tests/test_theme.py` assertions for `nafo_cobalt_redesign` (`14 passed` in targeted `test_theme.py` + `test_config_loader.py`; `flake8` and `black` clean).
- **Files Affected**: `assets/fonts/Archivo-*.ttf`, `assets/brand/*`, `assets/templates/briefing_16x9.yaml`, `config/theme.yaml`, `config/channel.yaml`, `src/theme.py`, `tests/test_theme.py`, `docs/DESIGN_GUIDE.md`, `AGENTS.md`, `GUIDE.md`, `README.md`, `docs/README.md`, `docs/CURRENT_STATE.md`, `docs/ROADMAP.md`, `.agents/skills/slice-workflow/SKILL.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Default active theme switched from `nafo_crimson_wire` to `nafo_cobalt_redesign`; legacy presets remain preserved in `config/theme.yaml`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None (existing theme presets and function signatures preserved).

---

## [Entry 44] - 2026-12-23 (Efficiency Task List)
- **Feature Added / Modified**: Added prioritized efficiency tasks and verification criteria in TASK_efficiency.md.
- **Files Affected**: TASK_efficiency.md, Changes_logs.md, docs/Changes_logs_old.md.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 43] - 2026-12-23 (8–10 Min Production Script Calibration & Auto-Expansion Retry)
- **Feature Added / Modified**:
  - Updated [`config/channel.yaml`](config/channel.yaml) production defaults to `stories_per_episode: 12`, `min_beats_per_story: 6`, and `max_beats_per_story: 7` (calibrated from live `Puck` pacing: `2026-12-22` = `1,658` words / `8.37 min`; `2026-12-23` = `1,839` words / `9.11 min`).
  - Updated `build_scriptwriter_prompt` in [`src/scriptwriter.py`](src/scriptwriter.py) so production mode targets `18-26 words (~6-8s spoken)` per beat and ~`1,620-1,890` total words at ~195 wpm (removing the contradictory hardcoded `10-18 words` instruction inside `narration_rule`).
  - Added `_draft_word_count`, `_needs_production_expansion`, and a single automatic expansion retry in `generate_script_and_metadata` ([`src/scriptwriter.py`](src/scriptwriter.py)) when a live production draft falls below `target_duration_minutes * 165` words or `min_beats_per_story` per story, keeping the longer draft.
  - Added `test_production_duration_target_and_expansion_check` and updated 3 legacy assertions in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (`80` total tests passing; `flake8` and `black --check` clean).
  - Produced the `2026-12-23` national-level episode (`output/2026-12-23/final.mp4`, `546.58s` / `9 min 07 sec`, `74` beats, `12` stories, `Puck`, `h264_amf`, QA **PASS**).
  - Archived `[Entry 28]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Production mode defaults are now `12` stories × `6-7` beats × `18-26` words/beat (~8–10 min at `Puck` pacing).
- **Bugs Fixed**: Fixed Stage 2 production prompt contradiction (`10-18 words` vs `8-10 min` target) that caused short ~2-minute drafts.
- **Breaking Changes**: None.

---

## [Entry 42] - 2026-12-23 (Config-Driven Model Fallbacks & Architecture Doc Sync — T-E1 & T-C4)
- **Feature Added / Modified**:
  - Moved Gemini scripting and TTS fallback model chains out of hardcoded tuples into [`config/channel.yaml`](config/channel.yaml) (`scripting.fallback_models`, `audio.tts_fallback_models`) and validated them in [`src/config_loader.py`](src/config_loader.py) (`ScriptingConfig`, `AudioConfig`), updating [`src/scriptwriter.py`](src/scriptwriter.py) (`_call_gemini_structured`), [`src/tts.py`](src/tts.py) (`build_tts_model_chain`), and [`src/visual_qa.py`](src/visual_qa.py) docstring (**T-E1**).
  - Synced [`docs/architecture.md`](docs/architecture.md) pipeline flow diagram and Stage 3 DP silence-cost documentation with the live implementation (T-C1–T-C3, direct `assets/stock/` catalog refs, `social_export.py`, `tts_cache.json`, dual-window DP cost `300.0 * smooth_energy^2 + 120.0 * wide_energy^2`, and config-driven model fallbacks) (**T-C4**).
  - Added `test_model_fallback_lists_loaded_from_channel_yaml` in [`tests/test_config_loader.py`](tests/test_config_loader.py) (`79` total tests passing; `flake8` clean; `black --check` clean on all modified files).
  - Checked off **T-E1** and **T-C4** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 27]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/scriptwriter.py`, `src/tts.py`, `src/visual_qa.py`, `docs/architecture.md`, `tests/test_config_loader.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `config/channel.yaml` adds `scripting.fallback_models` and `audio.tts_fallback_models` (with defaults in `config_loader.py` for backward compatibility).
- **Bugs Fixed**: Eliminated hardcoded model fallback drift in `scriptwriter.py`/`tts.py` and stale Stage 3/4/6 descriptions in `docs/architecture.md`.
- **Breaking Changes**: None.

---

## [Entry 41] - 2026-12-22 (Direct Stock Catalog References Without Copying Images Into Episode Folders)
- **Feature Added / Modified**:
  - Added optional `catalog_asset_id: Optional[int]` to `VisualAsset` in [`src/schemas.py`](src/schemas.py) and `StockCatalog.get_by_id` in [`src/stock_catalog.py`](src/stock_catalog.py) so every resolved stock/PD visual references its canonical SQLite row in `assets/stock/catalog.db`.
  - Removed `_stage_episode_visual` (`shutil.copy2`) from [`src/visuals.py`](src/visuals.py) (`resolve_stock_image_for_beat`) so stock/PD images stay solely inside `assets/stock/<category>/` instead of being duplicated into each day's `output/YYYY-MM-DD/visuals/` folder (`output/2026-12-22/visuals/` previously duplicated `81` stock JPEGs / `17.47 MB`); only episode-specific rendered branded cards (`local_card`) and `visuals.json` are written per episode.
  - Updated [`docs/architecture.md`](docs/architecture.md) and [`GUIDE.md`](GUIDE.md) to document `catalog_asset_id` and direct `assets/stock/` referencing.
  - Added assertions in [`tests/test_stock_catalog.py`](tests/test_stock_catalog.py) and [`tests/test_visuals.py`](tests/test_visuals.py) verifying `get_by_id`, `catalog_asset_id`, paths inside `stock_root`, and zero `.jpg` copies in `output/YYYY-MM-DD/visuals/` (`78` total tests passing; `flake8` and `black --check` clean).
  - Archived `[Entry 26]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/schemas.py`, `src/stock_catalog.py`, `src/visuals.py`, `tests/test_stock_catalog.py`, `tests/test_visuals.py`, `docs/architecture.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VisualAsset` adds optional `catalog_asset_id`; Stage 4 no longer copies stock/PD files into `output/YYYY-MM-DD/visuals/`.
- **Bugs Fixed**: Eliminated duplicate per-episode stock image copies across daily output folders.
- **Breaking Changes**: None (existing episodes and manifests remain readable; `catalog_asset_id` defaults to `None`).

---

## [Entry 40] - 2026-12-22 (Stock Catalog `description` Column & Relevance-First Visual Reuse)
- **Feature Added / Modified**:
  - Added `description` column and FTS5 indexing (`tags, description, category, filename, query_history`) plus automatic idempotent legacy migration (`_migrate_description_column`) and `update_description` to [`src/stock_catalog.py`](src/stock_catalog.py) (`StockCatalog`, `StockRecord`, `register_asset`).
  - Modified `search_local` in [`src/stock_catalog.py`](src/stock_catalog.py) and `_filter_local_records`, `fetch_remote_candidates`, `_passes_visual_qa`, and `resolve_stock_image_for_beat` in [`src/visuals.py`](src/visuals.py) to prioritize **best story/query relevance first** (`bm25` / relevance score) ahead of `use_count`, remove `cooldown_days` reuse lockout (`min_local_pool_size: 1`, `primary_provider: "unsplash"` in [`config/channel.yaml`](config/channel.yaml)), skip Wikimedia after `403`/`429`, search card beats by `chapter_title`, cap remote QA attempts at `5`, and preserve clean photos (`visual_ok = 1`) on query-only mismatches while storing Vision descriptions.
  - Extended [`src/visual_qa.py`](src/visual_qa.py) (`_GeminiQaResponse`, `VisualQaVerdict`, `check_visual_with_gemini`, `audit_stock_catalog`) to resize images (`512px` JPEG) before Vision QA and capture concise descriptions (`assets/stock/catalog.db` migrated, backfilled, and `207` clean query-mismatch assets restored).
  - Updated [`tests/test_stock_catalog.py`](tests/test_stock_catalog.py) and [`tests/test_visuals.py`](tests/test_visuals.py) (`78` total tests passing; `flake8` clean; `black --check` clean on modified files), and produced today's `8.37 min` (`502.49s`) national episode in `output/2026-12-22/final.mp4` (QA pass).
  - Archived `[Entry 25]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/stock_catalog.py`, `src/visuals.py`, `src/visual_qa.py`, `config/channel.yaml`, `tests/test_stock_catalog.py`, `tests/test_visuals.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `assets/stock/catalog.db` (`stock_assets` + `stock_assets_fts`) now stores and indexes `description` for every stock asset.
- **Bugs Fixed**: Eliminated 15-minute sequential Vision QA stalls on off-topic remote result pages and stopped poorly matching unused photos from outranking well-matching previously used photos.
- **Breaking Changes**: None.

---

## [Entry 39] - 2026-12-19 (DP Silence-Valley Fix for Mid-Beat Cuts & 9:16 Card Rendering Fix)
- **Feature Added / Modified**:
  - Updated `split_pcm_by_dp_silences` in [`src/tts.py`](src/tts.py) to combine `+/-2` frame (`100ms`) and `+/-4` frame (`180ms`) energy windows with strong active-speech penalties (`300.0 * smooth_energy^2 + 120.0 * wide_energy^2`) and segment-span + global-target cost (`0.1 * seg_err + 0.3 * glob_err`), preventing slow beats from splitting at brief internal pauses across story boundaries (`02_49064f389592` `beat_05` no longer cuts mid-sentence after *"44 percent"*).
  - Updated [`src/social_export.py`](src/social_export.py) (`export_story_short`) to render `mews_9x16` branded cards natively whenever `beat.visual_type != "stock_photo"` (fixing `stat_card`/`quote_card` beats inherited with `16:9` Unsplash photos) and lowered the `mews_9x16` stat accent bar from `y=1130` to `y=1090` in [`src/assembler.py`](src/assembler.py) above the `SOURCE:` line.
  - Added regression test in [`tests/test_tts.py`](tests/test_tts.py) and updated [`tests/test_social_export.py`](tests/test_social_export.py) (`77` total tests passing; `flake8` and `black --check` clean); re-split `batch_00.wav` (`0` extra TTS calls), re-rendered `output/2026-12-19_test/final.mp4` (`60.97s`, QA pass), and re-exported all 4 Shorts (`02_49064f389592` now `18.56s`).
  - Archived `[Entry 24]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/tts.py`, `src/social_export.py`, `src/assembler.py`, `tests/test_tts.py`, `tests/test_social_export.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Fixed mid-beat DP audio cuts across story boundaries and un-rendered `16:9`-photo `stat_card`/`quote_card` beats in `9:16` Shorts.
- **Breaking Changes**: None.

---

## [Entry 38] - 2026-12-19 (Shorts 0.5s Lead Delay & Channel-Branded Outro End-Card)
- **Feature Added / Modified**:
  - Updated `render_beat_card` in [`src/cards.py`](src/cards.py) so `chapter_card` beats with `section in {"intro", "outro"}` render the logo-bearing channel branding card (`_render_intro_welcome_card`).
  - Updated [`src/social_export.py`](src/social_export.py) (`export_story_short`, `_select_beats_for_shorts_cap`, `_prepend_silence_to_wav`, `_write_silence_wav`, `_build_shorts_outro_beat`) to prepend a `0.5s` (`_SHORTS_LEAD_DELAY_SEC`) silence delay to the Short's opening beat WAV (shifting its `speech_windows` by `+0.5s` in `audio/timings.json`) and append a `1.8s` (`_SHORTS_OUTRO_SEC`) channel-branded `beat_outro` end-card (`1080x1920` NAFO logo + subscribe CTA, capped with story beats to stay `<= 59.0s`), plus writing `visuals/visuals.json`.
  - Updated [`tests/test_social_export.py`](tests/test_social_export.py) to verify the `0.5s` lead delay, shifted speech windows, and `beat_outro` branding card (`77` total tests passing; `flake8` and `black --check` clean), and exported 4 Shorts + 4 IG carousels into `output/2026-12-19_test/social/`.
  - Archived `[Entry 23]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
- **Files Affected**: `src/cards.py`, `src/social_export.py`, `tests/test_social_export.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Each exported Short under `social/shorts/<idx>_<story_id>/` now includes a `0.5s` audio lead-in delay and a trailing `beat_outro` branding card.
- **Bugs Fixed**: Prevented Shorts from starting speech abruptly at `0.000s` and ending without channel branding.
- **Breaking Changes**: None.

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

## Historical Changelog Archive Reference

For entries older than the latest 15 implementations, see:
- [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (or root pointer [`Changes_logs_old.md`](Changes_logs_old.md))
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

## [Entry 22] - 2026-12-18 (Branded Logo Intro Welcome Screen & Welcome-Only Intro Narration)
- **Feature Added / Modified**:
  - Restored the `section="intro"` beat (`beat_00`) at `00:00:00` in [`src/scriptwriter.py`](src/scriptwriter.py) (`_LlmEpisodeDraft`, `build_scriptwriter_prompt`, `assemble_episode_script`, `build_episode_metadata`) so stories do not start at `00:00:00`.
  - Added `_sanitize_intro_welcome` and prompt rule `Welcome-Only Intro (No Topic Preview)` so the spoken intro is strictly a brief channel welcome greeting (e.g., `"नमस्कार, NAFO में आपका स्वागत है।"`) and automatically strips/replaces any phrasing that lists or previews what today's news will cover.
  - Added `ensure_logo_badge` and `_render_intro_welcome_card` to [`src/cards.py`](src/cards.py) so `section="intro"` renders a dedicated welcome screen featuring the centered channel logo ([`assets/brand/logo_badge.png`](assets/brand/logo_badge.png)), accent bar, welcome title, and brand footer for both `16:9` and `9:16`.
  - Updated [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) and [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py) to verify welcome-only intro sanitization, `00:00:00` `"Intro"` chapter, and centered logo compositing (54 total tests passing; `flake8` clean).
  - Archived `[Entry 7]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) to preserve the 15-entry rolling window.
- **Files Affected**: `src/cards.py`, `src/scriptwriter.py`, `tests/test_cards_and_qa.py`, `tests/test_scriptwriter.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 2 `script.json` starts at `beat_00` (`section="intro"`) with welcome-only narration and `00:00:00 Intro` chapter; Stage 4 renders the logo welcome screen for `section="intro"`.
- **Bugs Fixed**: Restored branded `00:00` intro screen with channel logo while preventing spoken previews of today's stories.
- **Breaking Changes**: None.

---

## [Entry 21] - 2026-12-18 (Pipeline CLI Orchestrator & Direct Story-1 Start Without Opening Topic Preview — Task 6.1)
- **Feature Added / Modified**:
  - Implemented [`src/pipeline.py`](src/pipeline.py) (`run_pipeline`, `PipelineRunResult`, `PipelineStageRunners`, `resolve_run_date`, and `python -m src.pipeline` CLI) supporting both single-stage runs (`gather`, `script`, `tts`, `visuals`, `render`) and full daily runs (`--date YYYY-MM-DD`, halting cleanly at Stage 2 human review with exit code `2` unless approved via `--review`/`--approve` or `--allow-unapproved`).
  - Removed the opening `intro` overview beat from [`src/scriptwriter.py`](src/scriptwriter.py) (`_LlmEpisodeDraft`, `build_scriptwriter_prompt`, `assemble_episode_script`, and `build_episode_metadata`) so episodes jump directly into Story 1 (at `00:00:00`) without speaking or previewing what today's news will cover.
  - Added 3 unit tests in [`tests/test_pipeline.py`](tests/test_pipeline.py) and updated [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (54 total tests passing; `flake8` clean).
  - Checked off **Task 6.1** in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 6]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/pipeline.py`, `src/scriptwriter.py`, `tests/test_pipeline.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 2 `script.json` now starts directly with Story 1 (`beat_00` in section `story`) rather than a spoken `intro` preview beat, and `metadata.json` chapters start at `00:00:00` with Story 1's chapter title.
- **Bugs Fixed**: Removed unwanted opening narration previewing what today's news covers.
- **Breaking Changes**: None.

---

## [Entry 20] - 2026-12-18 (High-Contrast 1280x720 Episode Thumbnail Generator — Task 5.3, Phase 5 Complete)
- **Feature Added / Modified**:
  - Implemented [`src/thumbnail.py`](src/thumbnail.py) (`generate_episode_thumbnail`, `render_collage_thumbnail`, `render_hero_thumbnail`, `select_thumbnail_visuals`, `build_thumbnail_kicker`, `build_hero_headline`, and `python -m src.thumbnail` CLI) generating `1280x720` RGB PNG thumbnails (`output/YYYY-MM-DD/thumbnail.png`) using only verified local episode visuals from `manifest.json` (or `visuals/` fallback) and the active NAFO theme.
  - Added automatic layout selection (`auto`): renders a `2x2` 4-panel collage with `accent_primary` grid dividers, top-left `[NAFO]` badge, centered dark banner box, and bottom gradient accent for `briefing_16x9` episodes with `>= 4` distinct visuals; falls back to a darkened full-bleed single-hero layout with per-line white highlight-strip headline for `mews_9x16` or `< 4` visuals.
  - Enforced `require_approved_script` gating (with explicit `--allow-unapproved` dev flag) and persisted `thumbnail_path` back into `output/YYYY-MM-DD/manifest.json`.
  - Added 3 unit tests in [`tests/test_thumbnail.py`](tests/test_thumbnail.py) (51 total tests passing; `flake8` clean).
  - Checked off **Task 5.3** (completing Phase 5) in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 5]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/thumbnail.py`, `tests/test_thumbnail.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 5/6 writes `output/YYYY-MM-DD/thumbnail.png` and populates `EpisodeManifest.thumbnail_path` in `manifest.json`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 19] - 2026-12-18 (Stage 5 Per-Chapter GPU Assembler, Audio Mixing & SRT Export — Tasks 5.1 & 5.2)
- **Feature Added / Modified**:
  - Implemented [`src/assembler.py`](src/assembler.py) (`assemble_episode`, `render_chapter_segment`, `concat_chapters`, `mix_episode_audio`, `export_srt_captions`, `build_beat_slots`, `group_slots_into_chapters`, `select_video_encoder`, `find_background_music`, and `python -m src.assembler` CLI).
  - Built per-chapter C-level `ffmpeg` filtergraph rendering supporting `zoompan` (`zoom_in`/`zoom_out`), animated `crop` (`pan_left`/`pan_right`), slide-in Pillow lower-third overlays on `stock_photo` beats, animated stat accent ramps on `stat_card` beats, exact-duration-preserving `xfade` transitions, `h264_amf` GPU encoding (with automatic `libx264` fallback), and zero-reencode `-f concat -c copy` chapter stitching for 10–15 min targets.
  - Added `mix_episode_audio` ducking optional background music from `assets/music/` at `-22 dB` beneath speech via `sidechaincompress` + `-14 LUFS` `loudnorm` (`44.1 kHz` AAC mux into `final.mp4`), plus `export_srt_captions` synced to exact beat timelines and RMS speech windows.
  - Added 3 unit & real-`ffmpeg` integration tests in [`tests/test_assembler.py`](tests/test_assembler.py) (48 total tests passing; `flake8` clean).
  - Checked off **Tasks 5.1 & 5.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 4]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/assembler.py`, `tests/test_assembler.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 5 writes `render/chapter_*.mp4`, `audio/mixed_master.wav`, `captions.srt`, and `final.mp4`, and updates `output/YYYY-MM-DD/manifest.json` (`output_video_path`, `captions_path`, `encoder`, `total_duration_sec`).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 18] - 2026-12-18 (Stage 4 Branded Card Renderer & Automated Visual QA Filter — Tasks 4.2 & 4.3, Phase 4 Complete)
- **Feature Added / Modified**:
  - Implemented [`src/cards.py`](src/cards.py) (`render_beat_card`, `render_timeline_split_card`, `load_template_spec`, `ensure_brand_frame`) generating Pillow PNG cards for both `briefing_16x9` (`1920x1080`) and `mews_9x16` (`1080x1920`) using [`assets/templates/briefing_16x9.yaml`](assets/templates/briefing_16x9.yaml), `assets/brand/frames/`, and [`src/theme.py`](src/theme.py) (`nafo_crimson_wire`), supporting `chapter_card`, white highlight-strip `headline_card`, dark maroon `stat_card`, `quote_card`, and `A -> B` / `A vs B` timeline split cards.
  - Implemented [`src/visual_qa.py`](src/visual_qa.py) (`inspect_image_heuristics`, `check_visual_with_gemini`, `run_visual_qa`, `audit_stock_catalog`, and `python -m src.visual_qa` CLI) rejecting chroma green-screen mockups, flat cartoons/vectors, blank placeholders, watermarks, and off-topic/mismatched structural subtypes via pixel heuristics + optional `gemini-3.5-flash-lite` structured vision verification (`30s` timeout, single retry), marking failures `visual_ok=0` in `assets/stock/catalog.db`.
  - Wired `render_beat_card` and `run_visual_qa` directly into [`src/visuals.py`](src/visuals.py) (`resolve_stock_image_for_beat` and `resolve_visuals_for_episode`) so rejected candidates are flagged in `catalog.db` and skipped while non-photo/fallback beats emit rendered PNGs on disk.
  - Added 3 unit tests in [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py) (45 total tests passing; `flake8` clean).
  - Checked off **Tasks 4.2 & 4.3** (completing Phase 4) in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 3]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/cards.py`, `src/visual_qa.py`, `src/visuals.py`, `tests/test_cards_and_qa.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 4 now renders PNG cards into `output/YYYY-MM-DD/visuals/` and runs automated pixel + vision QA before updating `manifest.json`.
- **Bugs Fixed**: Replaced deprecated Pillow `Image.getdata()` call with `get_flattened_data()` fallback to eliminate Pillow 14 deprecation warnings.
- **Breaking Changes**: None.

---

## [Entry 17] - 2026-12-18 (Stage 4 Diversity & Subtype-Aware Visual Resolver — Task 4.1)
- **Feature Added / Modified**:
  - Implemented [`src/visuals.py`](src/visuals.py) (`resolve_visuals_for_episode`, `resolve_stock_image_for_beat`, `evaluate_candidate_relevance`, `fetch_remote_candidates`, `should_try_public_domain`, `infer_stock_category`, and `python -m src.visuals` CLI).
  - Enforced **stock pool diversity & rotation prevention**: added `min_local_pool_size` (`5`), `reuse_cooldown_days` (`7`), and `enable_public_domain_search` (`true`) to [`config/channel.yaml`](config/channel.yaml) and [`src/config_loader.py`](src/config_loader.py) (`VisualsConfig`), plus `exclude_ids`, `cooldown_days`, `has_provider_asset`, and `get_by_provider_asset` to [`src/stock_catalog.py`](src/stock_catalog.py). When eligible local matches fall below `min_local_pool_size` (and no `use_count=0` unused asset exists), `src/visuals.py` fetches fresh assets from remote APIs to grow the pool instead of rotating 1–2 images.
  - Enforced **structural/subject subtype compatibility & copyright-safe original subject lookups**: added table-driven subtype conflict rules (e.g., rejecting `suspension`/`cable-stayed`/`wooden` bridge images when `concrete`/`viaduct`/`arch`/`railway` is requested, and similar rules for rail, energy, aviation, and shipping), anti-mockup/watermark filtering, Wikimedia Commons lookup strictly filtered to commercial-safe PD/CC-BY/CC-BY-SA licenses for named landmarks/bridges, and updated [`src/scriptwriter.py`](src/scriptwriter.py) prompt guidance for structural specificity in `visual_query`.
  - Added 5 unit tests in [`tests/test_visuals.py`](tests/test_visuals.py) covering concrete-vs-suspension subtype filtering, pool-diversity fresh fetching, local LRU reuse + Stage 3 audio preservation, Wikimedia Commons PD/CC license filtering, and approval gating (42 total tests passing; `flake8` clean).
  - Checked off **Task 4.1** in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 2]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md), and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/visuals.py`, `tests/test_visuals.py`, `src/stock_catalog.py`, `src/config_loader.py`, `src/scriptwriter.py`, `config/channel.yaml`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Added optional `min_local_pool_size`, `reuse_cooldown_days`, and `enable_public_domain_search` fields to `VisualsConfig` / `config/channel.yaml`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 16] - 2026-12-18 (Stage 3 Expressive TTS Voiceover, DP Silence Splitting & Manifest Timing — Tasks 3.1 & 3.2, Phase 3 Complete)
- **Feature Added / Modified**:
  - Implemented [`src/tts.py`](src/tts.py) (`generate_tts_for_episode`, `synthesize_speech_bytes`, `resolve_tts_voice`, `build_tts_model_chain`, `create_gemini_tts_client`, `ensure_wav_bytes`, `split_pcm_by_dp_silences`, `detect_speech_windows`, `measure_wav_duration`, `probe_audio_duration`, `concat_beat_wavs`, and `python -m src.tts` CLI).
  - Enforced the mandatory Hindi voiceover rule (`hi_audio_en_text`, `Puck` default or `GEMINI_TTS_VOICE_ID`, rejecting `en_audio_en_text` unless explicitly overridden), strict `30s` `httpx.Client` timeouts with `HttpRetryOptions(attempts=1)` for `429` fail-fast, 3-tier model fallback (`gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview`), raw `audio/l16` PCM RIFF WAV wrapping, `single_batch` `<short pause>` synthesis with `O(K * M)` smoothed DP silence splitting, and `require_approved_script` gate enforcement.
  - Added RMS speech-window detection (`audio/timings.json` via `TtsTimingsReport`) and `manifest.json` updates (`EpisodeManifest`, preserving any existing Stage 4 `VisualAsset` records).
  - Added 4 unit tests in [`tests/test_tts.py`](tests/test_tts.py) covering Hindi/custom voice enforcement, 3-tier `429` fallback + raw PCM wrapping, DP silence splitting + speech window detection, and approval gating + manifest preservation (37 total tests passing; `flake8` clean).
  - Checked off **Tasks 3.1 & 3.2** (completing Phase 3) in [`docs/ROADMAP.md`](docs/ROADMAP.md), archived `[Entry 1]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) to preserve the 15-entry rolling window, and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/tts.py`, `tests/test_tts.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Stage 3 writes per-beat WAVs, `audio/narration_full.wav`, `audio/timings.json` (`TtsTimingsReport`), and updates `output/YYYY-MM-DD/manifest.json` (`EpisodeManifest`).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 15] - 2026-12-17 (Stage 2 Human Review Gate `approve_script` — Task 2.3, Phase 2 Complete)
- **Feature Added / Modified**:
  - Added [`approve_script`](src/scriptwriter.py), `verify_script_grounding`, `format_script_review_summary`, and `require_approved_script` to [`src/scriptwriter.py`](src/scriptwriter.py), plus `--review` / `--approve` / `--reject` CLI flags on `python -m src.scriptwriter`.
  - Interactive review prints source-grounded stories and Hindi/English beat details and supports inline beat editing (`e <beat_id>`) with automatic [`config/pronunciation.json`](config/pronunciation.json) re-normalization; non-interactive `--approve` / `--reject` flags support single-command sign-off while validating `stories.json` URL/ID consistency and rejecting forbidden meta-exclusion text.
  - Added 3 unit tests in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) covering approval gating (`require_approved_script`), interactive beat edits + TTS re-normalization, and grounding failure detection (33 total tests passing).
  - Checked off **Task 2.3** (completing Phase 2) in [`docs/ROADMAP.md`](docs/ROADMAP.md) and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Downstream stages can call `require_approved_script(script_path)` to enforce `approved=True` before TTS/visuals/rendering.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 14] - 2026-12-17 (Stage 2 Fact-Grounded Scriptwriter, Pronunciation & Metadata — Tasks 2.1 & 2.2)
- **Feature Added / Modified**:
  - Implemented [`src/scriptwriter.py`](src/scriptwriter.py) (`generate_script_and_metadata`, `select_stories_for_episode`, `build_scriptwriter_prompt`, `assemble_episode_script`, `normalize_pronunciation`, `build_episode_metadata`, `EpisodeMetadata`, and `python -m src.scriptwriter` CLI) using `google-genai` structured output (`gemini-3.5-flash-lite`, 30s timeout, single retry) to generate beat-by-beat scripts strictly bound to `stories.json` IDs and verified source URLs.
  - Enforced mandatory `hi_audio_en_text` (`Puck`) Hindi narration + English card/headline output, boundary-aware [`config/pronunciation.json`](config/pronunciation.json) normalization into `tts_text`, `approved=False` gate default, and `metadata.json` generation with `NAFO - NewsAndFactsOnly` title, chapters, verified source credits, CTA, hashtags, and `privacy_status: "private"`.
  - Added 4 unit tests in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py) (30 total tests passing) and verified live execution via `python -m src.scriptwriter --date 2026-12-17 --stories 4` (`11` beats across `4` stories -> `output/2026-12-17/script.json` + `metadata.json`).
  - Checked off **Tasks 2.1 & 2.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and synced [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/scriptwriter.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Added `EpisodeMetadata` schema for `output/YYYY-MM-DD/metadata.json`.
- **Bugs Fixed**: Removed `extra="forbid"` (`additionalProperties`) from the internal `_Llm*` structured-output Pydantic draft models so Gemini's `generation_config.response_schema` validator accepts the schema cleanly.
- **Breaking Changes**: None.

---

## [Entry 13] - 2026-12-17 (Default Channel Theme Switched to `nafo_crimson_wire`)
- **Feature Added / Modified**:
  - Switched the active channel theme across [`config/theme.yaml`](config/theme.yaml) (`active_theme: "nafo_crimson_wire"`), [`config/channel.yaml`](config/channel.yaml), [`assets/templates/briefing_16x9.yaml`](assets/templates/briefing_16x9.yaml), and [`src/config_loader.py`](src/config_loader.py) (`ChannelMetaConfig.theme` default).
  - Regenerated active brand overlays & previews ([`assets/brand/logo_badge.png`](assets/brand/logo_badge.png), [`assets/brand/frames/frame_news_16x9.png`](assets/brand/frames/frame_news_16x9.png), [`assets/brand/frames/frame_news_9x16.png`](assets/brand/frames/frame_news_9x16.png), [`assets/brand/theme_preview.png`](assets/brand/theme_preview.png)) and comparison samples in `output/samples/themes/`.
  - Updated [`tests/test_theme.py`](tests/test_theme.py) assertions for `nafo_crimson_wire` (26 total tests passing).
- **Files Affected**: `config/theme.yaml`, `config/channel.yaml`, `assets/templates/briefing_16x9.yaml`, `src/config_loader.py`, `tests/test_theme.py`, `assets/brand/logo_badge.png`, `assets/brand/frames/frame_news_16x9.png`, `assets/brand/frames/frame_news_9x16.png`, `assets/brand/theme_preview.png`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Default active theme changed from `nafo_midnight_gold` to `nafo_crimson_wire`.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 12] - 2026-12-17 (NAFO - NewsAndFactsOnly Theme, Fonts, Color Palettes & Brand Assets)
- **Feature Added / Modified**:
  - Updated [`config/channel.yaml`](config/channel.yaml) (`name: "NAFO - NewsAndFactsOnly"`, `brand_badge: "NAFO"`, `theme: "nafo_midnight_gold"`) and synced [`assets/templates/briefing_16x9.yaml`](assets/templates/briefing_16x9.yaml).
  - Created [`config/theme.yaml`](config/theme.yaml) defining channel branding tokens, 6 semantic font roles (`display`, `headline`, `body`, `emphasis_italic`, `mono`, `devanagari` checking `assets/fonts/` before system fonts), `16:9` / `9:16` typography scales, and 5 WCAG-checked color & font presets (`nafo_midnight_gold`, `nafo_crimson_wire`, `nafo_civic_indigo`, `nafo_emerald_ledger`, `nafo_obsidian_mono`).
  - Implemented [`src/theme.py`](src/theme.py) with Pydantic v2 validation (`ThemeConfig`, `ColorPalette`, `ThemePreset.font_overrides`, `FontStackConfig`, `TypographyConfig`), WCAG 2.1 contrast calculation (`wcag_contrast_ratio`, `best_contrast_text`), cached Pillow font loading (`ResolvedTheme`), brand asset rendering (`logo_badge.png`, `frame_news_16x9.png`, `frame_news_9x16.png`, `theme_preview.png`), and multi-theme comparison gallery generation (`--samples` -> `output/samples/themes/`).
  - Integrated optional `theme` loading into [`src/config_loader.py`](src/config_loader.py) (`AppConfig.theme`) and added 5 unit tests in [`tests/test_theme.py`](tests/test_theme.py) (26 total tests passing).
- **Files Affected**: `config/channel.yaml`, `config/theme.yaml`, `assets/templates/briefing_16x9.yaml`, `src/theme.py`, `src/config_loader.py`, `tests/test_theme.py`, `assets/brand/logo_badge.png`, `assets/brand/frames/frame_news_16x9.png`, `assets/brand/frames/frame_news_9x16.png`, `assets/brand/theme_preview.png`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Added `config/theme.yaml` (`ThemeConfig`) and optional `channel.theme` / `AppConfig.theme` fields.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 11] - 2026-12-17 (Stage 1 RSS News Gatherer, Clustering & Ranking — Tasks 1.1 & 1.2)
- **Feature Added / Modified**:
  - Implemented [`src/gather.py`](src/gather.py) (`gather_news`, `cluster_and_rank_stories`, `parse_entry_timestamp`, `strip_html_text`, `extract_article_plain_text`, `resolve_timezone`, and `python -m src.gather` CLI) fetching enabled feeds from [`config/sources.yaml`](config/sources.yaml), enforcing strict timezone-aware last-24h timestamp cutoffs, stripping HTML/images, silently dropping `blocked_keywords` (celebrity/gossip/sponsored/horoscope), deduplicating overlapping headlines into `cluster_sources`, ranking by trust tier + corroboration + recency, and writing `output/YYYY-MM-DD/stories.json` (`StoriesBundle`).
  - Added 5 unit tests in [`tests/test_gather.py`](tests/test_gather.py) using `httpx.MockTransport` covering timestamp normalization, HTML/image stripping, clustering/ranking, blocked keyword filtering, timezone-aware `run_date`, and `stories.json` output (21 total tests passing).
  - Verified live execution via `python -m src.gather` (gathered `131` deduplicated stories into `output/2026-12-17/stories.json`) and verified the reusable `sample15` 8-chapter (`8m 44s`, `157.94 MB`, `4` TTS calls, `h264_amf`) stress test.
  - Checked off **Tasks 1.1 & 1.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and synced [`GUIDE.md`](GUIDE.md), [`README.md`](README.md), and [`agent.md`](agent.md).
- **Files Affected**: `src/gather.py`, `tests/test_gather.py`, `assets/brand/frames/frame_news_16x9.png`, `docs/ROADMAP.md`, `GUIDE.md`, `README.md`, `agent.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Added built-in `Asia/Kolkata` (`+05:30`) / `UTC` timezone fallback in `resolve_timezone` so `ZoneInfo` works on minimal Windows Python environments without `tzdata`.
- **Breaking Changes**: None.

---

## [Entry 10] - 2026-12-17 (SQLite FTS5 Stock Catalog, Nomenclature & Reusable Templates — Task 4.0)
- **Feature Added / Modified**:
  - Implemented [`src/stock_catalog.py`](src/stock_catalog.py) (`StockCatalog`, `StockRecord`, `build_stock_filename`, `infer_aspect`, `slugify_keywords`) backed by Python's built-in `sqlite3` + `FTS5` full-text index (`assets/stock/catalog.db` in WAL mode), organizing downloaded photos across 6 category folders (`infra`, `tech_ai`, `economy_finance`, `mobility_ev`, `cyber_policy`, `environment_agri`) using `<category>__<slug>__<aspect>__<provider>_<id>.<ext>` nomenclature, `(provider, provider_asset_id)` deduplication, QA rejection tracking (`visual_ok`), and least-recently-used (`use_count`, `last_used_at`) ordering.
  - Added 3 unit tests in [`tests/test_stock_catalog.py`](tests/test_stock_catalog.py) (16 total tests passing) and verified sub-millisecond (`0.10–0.29 ms`) live FTS5 lookups by seeding `assets/stock/catalog.db` with 8 verified `sample13` photos.
  - Scaffolded reusable template & brand folders ([`assets/templates/briefing_16x9.yaml`](assets/templates/briefing_16x9.yaml), `assets/brand/frames/.gitkeep`, `assets/stock/*/.gitkeep`), updated [`.gitignore`](.gitignore) to exclude `assets/stock/*.db*` and downloaded image files, and updated [`docs/ROADMAP.md`](docs/ROADMAP.md) (Task 4.0 checked off; Phase 3–5 updated for `10–15 min` per-chapter `h264_amf` assembly) and [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `src/stock_catalog.py`, `tests/test_stock_catalog.py`, `assets/templates/briefing_16x9.yaml`, `assets/brand/frames/.gitkeep`, `assets/stock/*/.gitkeep`, `.gitignore`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Added reusable `assets/stock/catalog.db` SQLite + FTS5 schema and `assets/templates/briefing_16x9.yaml` declarative layout/animation spec.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 9] - 2026-12-17 (Core Typed Pipeline Schemas & Low-Resource `sample14` Verification — Task 0.3)
- **Feature Added / Modified**:
  - Implemented [`src/schemas.py`](src/schemas.py) with Pydantic v2 stage contracts: `StoryItem`, `StoriesBundle`, `StorySourceRef`, `ScriptBeat`, `EpisodeScript`, `VisualAsset`, `BeatTiming`, and `EpisodeManifest`—enforcing timezone-aware timestamps, strict fact-grounding (`story`/`context` beats require valid `story_id` and `source_url`), copyright-safe visual provider enums, unapproved script gate defaults, mandatory `hi_audio_en_text` (`Puck`) defaults, `single_batch` TTS / `h264_amf` metadata fields, and timeline consistency validation.
  - Added 5 unit tests in [`tests/test_config_and_schemas.py`](tests/test_config_and_schemas.py) covering schema contracts, invariant rejections, JSON round-tripping, and repo config alignment (13 total tests passing).
  - Verified the low-resource production strategy in `output/samples/sample14_low_resource_hindi_16x9.mp4` (`88.16s`, `1920x1080`, `30 fps`, `h264_amf` + `AAC 44.1kHz`) using 1 single Gemini `Puck` Hindi TTS call (`<short pause> <short pause>` + DP silence splitting across 6 segments) and `ffmpeg`-native `zoompan`/`crop`/`subtitles` assembly (`27.29s` render).
  - Checked off **Task 0.3** (completing Phase 0) in [`docs/ROADMAP.md`](docs/ROADMAP.md) and synced [`GUIDE.md`](GUIDE.md), [`README.md`](README.md), and [`agent.md`](agent.md).
- **Files Affected**: `src/schemas.py`, `tests/test_config_and_schemas.py`, `docs/ROADMAP.md`, `GUIDE.md`, `README.md`, `agent.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Established typed Pydantic contracts for `stories.json`, `script.json`, and `manifest.json`, including `chapter_card` / `stat_card` beat fields and `tts_strategy` / `encoder` manifest metadata.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 8] - 2026-12-16 (Mandatory Hindi Audio Rule & `@PowerTrain`-Style `briefing_16x9` Docs Sync)
- **Feature Added / Modified**:
  - Enforced **Mandatory Hindi Narration (`hi_audio_en_text`, `Puck`)** as a hardline rule across [`AGENTS.md`](AGENTS.md), [`agent.md`](agent.md), [`GUIDE.md`](GUIDE.md), [`README.md`](README.md), [`docs/architecture.md`](docs/architecture.md), [`config/channel.yaml`](config/channel.yaml), [`.agents/skills/tts-and-audio-mixing/SKILL.md`](.agents/skills/tts-and-audio-mixing/SKILL.md), and [`.agents/skills/daily-news-runbook/SKILL.md`](.agents/skills/daily-news-runbook/SKILL.md)—prohibiting defaulting or falling back to English audio unless explicitly requested by the owner.
  - Documented the verified `@PowerTrain` (2017)-inspired `briefing_16x9` cross-category highlights format (`sample13_powertrain_style_hindi_16x9.mp4`, `85.39s`, `Puck` Hindi audio + English chapter divider cards, Ken Burns stock photos, maroon stat cards, and `1280x720` 4-panel collage thumbnail), plus 100% local Pillow-to-`ffmpeg` frame piping (`1.10x` pre-fit + `aresample=44100`).
  - Added silent celebrity/gossip topic filtering (`celebrity`, `bollywood`, `hollywood`, `gossip`) to [`config/sources.yaml`](config/sources.yaml) and prohibited meta-exclusion labels on screen.
- **Files Affected**: `AGENTS.md`, `agent.md`, `GUIDE.md`, `README.md`, `docs/architecture.md`, `config/channel.yaml`, `config/sources.yaml`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `.agents/skills/daily-news-runbook/SKILL.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Prevented silent/accidental English TTS generation and removed meta-exclusion text from video cards.
- **Breaking Changes**: None.

---

## [Entry 7] - 2026-12-16 (Project-Grounded `agent.md` Operating Guide)
- **Feature Added / Modified**:
  - Replaced the minimal redirect stub in [`agent.md`](agent.md) with a project-grounded AI agent operating guide reflecting the verified codebase state (Python `3.10.11` `.venv`, `src/config_loader.py` & `tests/test_config_loader.py` through Task 0.2, `pyproject.toml`/`.flake8` tooling commands, `.agents/skills/` map, verified Gemini TTS 3-tier fallback & `ffmpeg` frame-piping constraints, and governance/git/copyright boundaries aligned with [`AGENTS.md`](AGENTS.md)).
  - Updated the `agent.md` description in [`GUIDE.md`](GUIDE.md).
- **Files Affected**: `agent.md`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 6] - 2026-12-15 (Live Indian News Briefing Render `2026-12-15` & Documentation Sync)
- **Feature Added / Modified**:
  - Generated and verified the `2026-12-15` `briefing_16x9` Indian evening news briefing (`output/2026-12-15/final.mp4`, `63.69s` / `1911` frames, `1920x1080`, `30 fps`, `H.264` + `AAC`, `-14 LUFS`) in `hi_audio_en_text` mode (`Puck` Hindi voiceover + English lower-thirds, maroon stat cards, karaoke captions, `thumbnail.png`, `captions.srt`, `metadata.json`, `manifest.json`, `stories.json`, `script.json`) covering 4 live Indian stories (India–US Trade Deal at G20, CJI at 21st Ramnath Goenka Awards, UP CM Kamal Yojana, Bengaluru 2025 Road Safety Report).
  - Updated [`README.md`](README.md), [`GUIDE.md`](GUIDE.md), [`docs/architecture.md`](docs/architecture.md), and [`.agents/skills/tts-and-audio-mixing/SKILL.md`](.agents/skills/tts-and-audio-mixing/SKILL.md) to reflect Task 0.2 completion, 11 prototype samples, test/lint commands, and the verified `models.generate_content` + `httpx.Client(timeout=30.0)` + `HttpRetryOptions(attempts=1)` 3-tier TTS fallback (`gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview`) that avoids `interactions.create` hangs on `429` quota exhaustion.
- **Files Affected**: `README.md`, `GUIDE.md`, `docs/architecture.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Documented TTS `interactions.create` hang mitigation via `models.generate_content` with explicit `httpx` timeout and single-attempt retry options.
- **Breaking Changes**: None.

---

## [Entry 5] - 2026-12-15 (Git Initialization, Tooling Config & Validated Config Loader — Task 0.2)
- **Feature Added / Modified**:
  - Initialized local Git repository (`master` branch) with baseline scaffolding commit and verified `.gitignore` excludes `.env`, `.venv/`, and `output/`.
  - Implemented [`src/config_loader.py`](src/config_loader.py) and [`src/__init__.py`](src/__init__.py) with Pydantic v2 + `pydantic-settings` validation for `.env` (`EnvSettings`), `config/channel.yaml` (`ChannelConfig`), `config/sources.yaml` (`SourcesConfig`), and `config/pronunciation.json` (`PronunciationConfig`), enforcing copyright invariants (`allow_scraped_news_images: false`), 24h age/lookback bounds, HH:MM schedules, and masked `SecretStr` handling.
  - Added unit tests in [`tests/test_config_loader.py`](tests/test_config_loader.py) (8 tests covering repo config loading, invariant rejections, range checks, placeholder secret handling, and malformed file errors).
  - Added [`pyproject.toml`](pyproject.toml) and [`.flake8`](.flake8) to align `pytest`, `black`, and `flake8`, and checked off **Task 0.2** in [`docs/ROADMAP.md`](docs/ROADMAP.md).
- **Files Affected**: `src/__init__.py`, `src/config_loader.py`, `tests/test_config_loader.py`, `pyproject.toml`, `.flake8`, `docs/ROADMAP.md`, `GUIDE.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 4] - 2026-12-15 (Complete 16:9 Hindi-Audio + English-Text Briefing & Bilingual Default)
- **Feature Added / Modified**:
  - Updated `config/channel.yaml` default `language_mode` to `"hi_audio_en_text"` (Hindi narration paired with English on-screen headlines, stat cards, and captions).
  - Generated and verified the complete 4-story `16:9` Hindi-audio evening briefing (`sample11_full_briefing_hindi_audio_16x9.mp4`, `78.34s` / `10.63 MB`, `1920x1080`, `30 fps`, `-14 LUFS`) plus `sample11_captions.srt` using `Puck` Hindi TTS across Intro + 4 real stories (Azure Outage & 8 Special Trains, Quick Commerce Profitability Shift, ₹3,204.11 Cr Mumbai MTNL Land Deal, Russia Telegram/YouTube Advertiser Fines) + Outro.
  - Verified multi-tier TTS quota fallback: `gemini-3.8-flash-tts` (`10 RPD`) -> `gemini-3.8-flash-lite-tts` (`10 RPD`) -> `gemini-3.1-flash-tts-preview` (requires wrapping raw `s16le` `24kHz` PCM output into a RIFF WAV header).
- **Files Affected**: `config/channel.yaml`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Wrapped raw `audio/l16` PCM from `gemini-3.1-flash-tts-preview` into valid RIFF WAV headers so `wave` stdlib & `ffmpeg` concat handle fallback audio seamlessly.
- **Breaking Changes**: None.

---

## [Entry 3] - 2026-12-15 (Indian News Prototypes, Bilingual Mode, Live RSS Sources & Complete 16:9 Long-Form Briefing)
- **Feature Added / Modified**:
  - Updated `README.md`, `GUIDE.md`, `config/channel.yaml`, `config/sources.yaml`, `docs/architecture.md`, `docs/ROADMAP.md`, and `.agents/skills/tts-and-audio-mixing/SKILL.md`:
    - Enabled 5 real curated RSS feeds in `config/sources.yaml` (`The Hindu - National`, `Indian Express - India`, `Economic Times - Tech`, `Livemint - News`, `BBC News - Technology`).
    - Codified approved voice modes in `config/channel.yaml` and `README.md`: `en_audio_en_text` (`Kore`, primary approved English presenter) and `hi_audio_en_text` (`Puck` Hindi audio + English on-screen text).
    - Documented both `mews_9x16` Shorts/Reels and `briefing_16x9` Long-Form Evening Briefing presets, headless Edge HTML-to-PNG rendering for Devanagari shaping, and automatic `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` `429` fallback (`10 RPD` Free Tier cap observed).
  - Generated and verified 4 Indian news video prototypes in `output/samples/`:
    - `sample7_india_english_9x16.mp4` (`22.60s`, `Kore` English, live The Hindu Bengaluru story).
    - `sample8_india_hindi_9x16.mp4` (`21.33s`, `Puck` Hindi + Edge-shaped Devanagari overlays).
    - `sample9_hindi_audio_english_text_9x16.mp4` (`21.33s`, `Puck` Hindi audio + English headlines/cards/captions).
    - `sample10_full_briefing_16x9.mp4` (`82.18s` / `1m22s`, `1920x1080`, `11.6 MB`, 4 real stories from ET Tech, Indian Express & Livemint + `sample10_thumbnail.png`, `sample10_captions.srt`, and `sample10_metadata.json`).
- **Files Affected**: `README.md`, `GUIDE.md`, `config/channel.yaml`, `config/sources.yaml`, `docs/architecture.md`, `docs/ROADMAP.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Added `briefing_16x9` preset, `language_mode` config keys, and per-story TTS batching + `429` model fallback.
- **Bugs Fixed**: Resolved Windows Pillow missing `raqm` Devanagari shaping via headless Edge sprite sheets; resolved TTS `429` daily quota block via automatic `gemini-3.8-flash-lite-tts` fallback.
- **Breaking Changes**: None.

---

## [Entry 2] - 2026-12-15 (Architecture Alignment, Environment Verification & `@mewsinsta`-Style Sample Prototypes)
- **Feature Added / Modified**: Completed Phase 0 Task 0.1 environment setup (`.venv`, `google-genai`, `imageio-ffmpeg` bundling `ffmpeg 9.0.2`), verified live APIs (`BBC Technology RSS`, `Pixabay`, `Unsplash`, `gemini-3.5-flash-lite`, `gemini-3.8-flash-tts`), generated 6 playable sample videos in `output/samples/` (including `sample6_mews_style_9x16.mp4` modeled on `@mewsinsta`), and updated project documentation & starter config templates for editing before coding:
  - Added `imageio-ffmpeg>=0.6.0` to `requirements.txt`.
  - Updated `README.md`, `GUIDE.md`, `docs/architecture.md`, `docs/ROADMAP.md`, `.agents/skills/safe-visual-sourcing/SKILL.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, and `config/channel.yaml` to codify the **`mews_9x16` 70/30 visual template** (top visual zone + magenta-pill karaoke captions + solid black lower-third with `[BRAND]` badge, white highlight-strip headline, and red-to-purple bottom gradient bar + dark maroon yellow-italic emphasis cards), `wave` stdlib audio-first timing, Pillow-to-`ffmpeg` frame piping, and mockup/green-screen image filtering.
  - Checked off **Task 0.1** in `docs/ROADMAP.md`.
- **Files Affected**: `README.md`, `GUIDE.md`, `requirements.txt`, `config/channel.yaml`, `docs/architecture.md`, `docs/ROADMAP.md`, `.agents/skills/safe-visual-sourcing/SKILL.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Default `config/channel.yaml` switched to `style_preset: "mews_9x16"` (`1080x1920`, `gemini-3.5-flash-lite`, `Puck`, `pixabay`/`unsplash`).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 1] - 2026-11-30 (Project Foundation: Governance, Skills, Resource Layout Guide, Config Scaffolds & Roadmap)
- **Feature Added / Modified**: Initialized the complete non-code governance, documentation, skill, and configuration scaffolding for the daily 6:00 PM -> 7:00 PM stock-visual + AI-voiceover YouTube news pipeline:
  - Authored [`AGENTS.md`](../AGENTS.md) and [`agent.md`](../agent.md) establishing the Golden Rules, local-only git commit policy, incremental 1–2 subtask slicing protocol, news fact-grounding invariant, and strict prohibition on scraping copyrighted news photos.
  - Authored [`GUIDE.md`](../GUIDE.md) as the single-source-of-truth Resource & Directory Map so AI agents jump directly to exact locations without scanning the workspace.
  - Created four workspace-discoverable Antigravity skills under `.agents/skills/`: `daily-news-runbook`, `safe-visual-sourcing`, `tts-and-audio-mixing`, and `slice-workflow`.
  - Created [`README.md`](../README.md), [`Changes_logs.md`](../Changes_logs.md), [`Changes_logs_old.md`](../Changes_logs_old.md), [`docs/Changes_logs_old.md`](Changes_logs_old.md), [`task_new.md`](../task_new.md), [`docs/ROADMAP.md`](ROADMAP.md), [`docs/README.md`](README.md), [`docs/architecture.md`](architecture.md), and [`docs/copyright_and_policy.md`](copyright_and_policy.md).
  - Created repo hygiene and starter configuration templates: `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt`, `config/channel.yaml`, `config/sources.yaml`, `config/pronunciation.json`, and directory placeholders for `assets/`, `output/`, `src/`, and `tests/`.
- **Files Affected**: `AGENTS.md`, `agent.md`, `GUIDE.md`, `README.md`, `Changes_logs.md`, `Changes_logs_old.md`, `task_new.md`, `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt`, `.agents/skills/*`, `config/*`, `docs/*`, `assets/*/.gitkeep`, `output/.gitkeep`, `src/.gitkeep`, `tests/.gitkeep`.
- **Important Pipeline / Schema Changes**: Defined `stories.json`, `script.json`, and `manifest.json` stage contracts in `docs/architecture.md`.
- **Bugs Fixed**: None (initial repository scaffolding).
- **Breaking Changes**: None.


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
