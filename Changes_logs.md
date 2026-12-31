# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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














