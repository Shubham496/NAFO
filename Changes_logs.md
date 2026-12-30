# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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













