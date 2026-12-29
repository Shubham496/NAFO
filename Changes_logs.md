# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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











