# TubeProject — Phased Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

> Completed **Phases 0–7** and **Structure Fixes (Phases A–G)** were removed to keep this file compact; full history lives in git log and [`docs/Changes_logs_old.md`](Changes_logs_old.md).

---

## Phase 8: Cross-Day Story Dedup & Production Quality Hardening
- [x] **Task 8.1**: Wire `src/gather.py` to query `published_stories` (`logs/run_logs.db`) over the past 3–7 days — skip unchanged repeats (same URL or high headline similarity with no new numbers/status), while allowing genuine follow-up updates tagged `is_update: true`. Also update `src/uploader.py` / `src/pipeline.py` to mark rows `status='published'` with `youtube_video_id` after upload.
- [x] **Task 8.2**: Tighten Google News trends filtering in `config/sources.yaml` / `src/gather.py` (block fantasy-sports predictions, non-English/Hindi-only opinion feeds, and non-news domains) so tier-1 news stories are not displaced.
- [x] **Task 8.3**: Generate optional `english_text` directly in `src/scriptwriter.py` (eliminating separate post-hoc backfill) and add bounded single-beat retry when `validate_hinglish_narration` rejects an English hook or stray Devanagari fragment.
- [x] **Task 8.4**: Prefer photo-backed beats (or verified same-story photo reuse) over plain text-only `local_card`/`headline_card`/`quote_card` fallbacks in `src/visuals/` / `src/scriptwriter.py`, keeping full-screen graphics for hero `stat_card` callouts and the outro card.
- [x] **Task 8.5**: Add an automated numeric consistency check in `src/qa.py` that warns whenever a `stat_card` value disagrees with numbers in its beat's `narration`/`english_text`.
- [x] **Task 8.6**: Fix contact-sheet helper timestamping (accumulate `gap_between_beats_sec` and `gap_between_stories_sec` from `config/channel.yaml` or persist `start_sec` per beat in `manifest.json`).

---

## Phase 9: Concurrency, Modularity & Pacing Decisions *(work on branch `dev`, one small slice per turn)*
- [x] **Task 9.1**: Overlap Stage 3 (`tts`) and Stage 4 (`visuals`) concurrently in `src/pipeline.py` using `ThreadPoolExecutor(max_workers=2)` with main-thread-only `RunLogDB` logging and deterministic `("tts", "visuals")` ordering (commit `a9ad77e`; saves ~`93s` avg, up to `230s`).
- [x] **Task 9.2**: Parallelize RSS/full-text HTTP fetches in `src/gather.py` with bounded `ThreadPoolExecutor(4–6)`, returning raw results to the main thread and preserving timeouts, source attribution, 24-hour cutoff, and deterministic ranking *(mirrors [`TASK_efficiency.md`](tasks/TASK_efficiency.md) **E2**; expected `35s` → `~5–8s`)*.
- [x] **Task 9.3**: Touch-to-split remaining `>1,000`-line modules one per slice under `AGENTS.md` Rule 23 (`src/assembler/`, `src/visuals/`, `src/run_log/`, `src/theme/`, `src/scriptwriter/`, `src/tts/`, `src/pipeline/` all split into focused packages with backwards-compatible `__init__.py` re-exports and `__main__.py`).
- [x] **Task 9.4**: Add bounded HTTP concurrency (`3–4` workers) for stock searches/downloads in `src/visuals/`, keeping all `catalog.db` SQLite writes strictly on the main thread *(do after **Task 9.3** / **T-G1**)*.
- [x] **Task 9.5**: Owner decision on `max_beats_per_story` in `config/channel.yaml` — raised from `7` to `8` (`min_beats_per_story: 6`, `target_duration_minutes: 9.0`, `beat_max_sec: 5.5s`).
- [x] **Task 9.6**: Overlap `qa` with `social` (when both are enabled) and benchmark `2` workers for `social` Reels/carousel exports (currently avg `342s`, max `453s`). Keep `script` → approval gate, TTS API calls, SQLite writes, `render` → `qa` → `upload`, and uploads strictly sequential.

---

## Phase 10: `2026-12-28` Production Run & Code Audit Fixes *(consolidated; keep single canonical list here)*

> Baseline metrics (`2026-12-28`, `0bf510a`, `361.63s` / `75` beats / `1,197` words): wall clock `51m 11s` (`24m 30s` Human Gate #1 wait + `26m 41s` active; clean single-pass `~11m 56s`, rework `~14m 45s`). Normalized render time: `0.523 s/s` pass 1 vs `0.673 s/s` on `2026-12-27` (`-22.3%`), `0.540 s/s` pass 2 vs `0.544 s/s` (`-0.7%`). SLA note: starting at `6:00 PM` with `51m` elapsed misses the `6:45 PM` upload target; starting at `3:04 PM` closed the 24h news window ~3h early.

- [x] **Task 10.1 (P0 — Safety)**: Vision QA must fail closed (`src/visual_qa.py`, `src/visuals/resolver.py`, `src/schemas.py`, `src/qa.py`). Today `run_visual_qa()` returns the passing pixel-heuristic verdict on any Gemini error.
  - **Reference draft (external, not yet copied into repo)**: `C:\Users\Hp\Downloads\New folder (2)\` — [`visual_qa.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/visual_qa.py), [`resolver.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/resolver.py), [`test_vision_fail_closed.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/test_vision_fail_closed.py).
  - **Verdict**: add `source="vision_unavailable"` and return `approved=False` on errors. Never reuse `source="heuristic"` for this: `_passes_visual_qa()` permanently bans heuristic rejections in `catalog.db`.
  - **Gate**: a per-run `VisionGate` object, usable as a `vision_checker`, that holds pacing (5 s minimum between calls), a circuit breaker (3 consecutive failed calls, then 30 s cooldown), cache and counters.
  - **Fallback**: try `scripting.model`, then `scripting.fallback_models` (deduplicated, 3 models at most; consider reusing `_scripting_model_chain` from Task 10.6). Add an optional `model` argument to `check_visual_with_gemini()`.
  - **Cache**: `logs/vision_qa_cache.json`, keyed on image SHA-256 + normalized query + normalized `on_screen_text`. Load once per run, save atomically (`os.replace`). Check the cache before the breaker.
  - **Resolver**: `_passes_visual_qa()` returns `None` when unavailable, without banning the asset or adding it to `episode_used_ids`. On `None`, stop Step 1, skip the Step 2 remote fetch and Step 3 re-check, and go to same-story reuse or `local_card`.
  - **Audit**: `audit_stock_catalog()` never bans on unavailable and returns an `unavailable` count; `passed` excludes it. Update the exact-dict assertion in `tests/test_cards_and_qa.py` line 364.
  - **Reporting**: add optional `vision_qa_checked`, `vision_qa_cache_hits` and `vision_qa_unavailable_count` to `VisualsManifest` (`src/schemas.py`); surface them in `qa_report.json` with a warning when unavailable > 0. Log each successful check at `INFO`.
  - **Tests** (`tests/test_visual_qa_fail_closed.py`): `503` falls back to the next model; full outage rejects and stops calling after 3 failures; cache survives a new gate and differs by headline; audit and resolver ban nothing; resolver makes one check per beat during an outage and no remote fetch.
  - **Known limits**: the headline in the cache key means it mainly helps reruns of the same episode. During an outage on a new episode, many photo beats become cards.
  - **Verify on a real run**: Stage 4 duration with pacing against the 7 PM SLA.
  - **Diagnostic**: only failures were logged before, so the 20 logged entries are not the total call count. Check locally why 3 of the 7 bad images were never banned.
  - **Done when**: no unverified stock photo reaches a video while Vision QA is enabled, and an outage bans nothing.

- [x] **Task 10.2 (P0 — Speed/SLA)**: Build social exports only after Human Gate #2.
  - `all` runs `social` only when `--social` is passed (`src/pipeline/__init__.py:188-189`), so no pipeline restructuring is needed.
  - In `.agents/skills/daily-news-runbook/SKILL.md` and `AGENTS.md`: the main run uses `--qa` without `--social`; after visual review and sign-off, run `python -m src.social_export --date YYYY-MM-DD`.
  - Keep the `social` ∥ `qa` pairing and its test in `tests/test_pipeline.py` for callers who pass both flags.
  - **Done when**: the runbook cannot produce social files before sign-off. Expected saving: about `2.5–3 min` per pass.

- [x] **Task 10.3 (P0 — Dedup)**: Stop one event filling multiple episode slots (current cap: **10 stories**).
  - **Diagnose first**: from `output/2026-12-28/stories.json`, label the historically selected `12` stories by event and print pairwise `title_similarity` scores. The threshold is `0.62`, only titles are compared, and each candidate is compared only with a cluster's first story.
  - **Check this suspect**: trend searches add several articles per topic, and Indian trend items get a `+6.0` rank boost (`src/gather.py:444-572`). See how many of the selected stories share a `trending_topic`.
  - **Fix inside `cluster_and_rank_stories()`** (no second layer): try stopword removal, shared names and numbers from title + summary, and comparison with all cluster members. If token rules cannot separate the real cases, replace the matcher with one Gemini call that groups the top 40 candidates by event, falling back to the current matcher on API errors.
  - Do not change `title_similarity()` itself: cross-day dedup (`src/gather.py:644`) also uses it. Lowering the threshold alone is not enough.
  - **Tests** (`tests/test_gather.py`): save the real `2026-12-28` headlines as a fixture; assert each event ends up in one cluster, and similar-sounding different events stay apart.
  - **Done when**: the `2026-12-28` input yields **10 distinct events** (respecting the current 10-story episode cap).
- [x] **Task 10.4 (P1 — Incremental Social)**: Add `--story-ids` (or per-story input-hash caching) to `src/social_export.py` so patching `1–5` stories takes `~30–60s` instead of rebuilding all `12` Shorts + `12` carousels (`167s`).
- [x] **Task 10.5 (P1 — Exact Chapters)**: Recompute `metadata.json` chapter timestamps from persisted `manifest.json` `start_sec` after render (fixes pre-TTS drift: `00:06:14` vs actual `00:06:02`).
- [x] **Task 10.6 (P2 — Commit Resilience Fix)**: Review and commit the existing unstaged `_scripting_model_chain` / `ReadTimeout` fallback patch in `src/scriptwriter/generation.py` + `tests/test_scriptwriter.py` (`17 passed`, `flake8`/`black` clean) with a `Changes_logs.md` entry.
- [x] **Task 10.7 (P2 — Pacing & Duration Target)**: **Owner decision recorded** — keep `stories_per_episode: 10`, do **not** lock a fixed 9-minute duration (scale episode length naturally with news depth), and keep `beat_max_sec: 5.5s` and `min/max_beats_per_story` (`6–8`) as flexible/advisory QA guidance (warnings only, no hard cap or forced auto-split). Documented in `config/channel.yaml`.
- [x] **Task 10.8 (P2 — Patch/Review Helper)**: Add a small reusable CLI/helper for `assets/stock/catalog.db` lookup/ban and `timings.json` beat re-splitting using Pydantic `SpeechWindow` models (eliminates ad-hoc SQLite column guessing and `ValidationError` retries).
- [x] **Task 10.9 (P2 — Doc Consistency)**: (a) Align `AGENTS.md` Lifecycle Step 4 with Rule 11 (targeted `pytest` vs full `pytest -v` before every handoff); (b) update `docs/CURRENT_STATE.md` line 66 from "batch narration per story" to `single_batch` (up to `18` beats / `1,800` chars; `2026-12-28` used `5` API calls, fitting under `10 RPD`); (c) clarify `true_peak_db: -1.0` (QA threshold) vs `-1.5 dBTP` headroom / `-1.2 dB` limiter pre-AAC in `src/assembler/audio.py` and `±3.5 LUFS` QA tolerance in `src/qa.py`.
- [x] **Task 10.10 (P1 — Portable Fonts)**: Make cards and tests independent of Windows fonts.
  - Added OFL-licensed `assets/fonts/JetBrainsMono-Bold.ttf` (`v2.304`) and `assets/fonts/Merriweather-BoldItalic.ttf`, removed all Windows font fallbacks from `config/theme.yaml` active roles/presets, and allowed temp `project_root` callers in `resolve_font_path()` (`src/theme/models.py`) to fall back to bundled repo fonts when `system_font_dirs is None`.
  - **Verification**: Full Windows suite `142 passed, 27 warnings in 23.85s` + `test_all_theme_presets_resolve_bundled_fonts_without_system_dirs` passing with `system_font_dirs=[]` across all 6 presets and temp `project_root` *(re-run on Linux when convenient to confirm zero remaining OS-specific failures)*.
- [x] **Task 10.11 (P2 — Stage 4 Cross-Beat Speed, after 10.1)**: Profiled `2026-12-28` (`75` beats, `287.06s` total): card rendering `0.90s`, local FTS5 + filter `0.37s`, sample remote search `0.50–0.91s`/beat & top-1 download `0.18–0.92s`/beat (`~58s` est. max; Vision QA dominates `~79%` with `VisionGate`'s 5s pacing floor). Added deterministic cross-beat remote search prefetching strictly for local-miss beats in `src/visuals/resolver.py` (keeping `catalog.db`, selection, rate limits, and file writes on the main thread).
  - **Verification**: `test_cross_beat_remote_prefetch_is_concurrent_skips_local_hits_and_deterministic` + 8-beat benchmark (`max_workers=1` `9.347s` → `max_workers=4` `2.665s`, **3.51× faster**, exact deterministic parity).

---

## Phase 11: Code Review Hardening (`ceabeaf` & `F1`–`F37` Audit)

> Source: verified against `dev` at `3160c8a` (`main` merged at `3bc581a`; `NAFO code review findings – Findings.md`, updated `2026-12-30`). **`F1`, `F2`, `F5`, `F6`, `F11`–`F15`, and `F35` are fixed (`F2` residual & `F35` on `dev`, pending `main` merge).**

- [x] **Task 11.1 (P0 — Merge Blocker: `F1`, `F2`, `F5`)**: Fix stale-media cleanup retention, post-publish state corruption, and test coverage (`src/meta_uploader/queue.py`, `tests/test_meta_uploader.py`).
  - **`F1` (High, `ceabeaf`, Fixed)**: Added `failed_at_utc` on `SocialQueueItem` and aged failed media/history from it (legacy fallback to `scheduled_at_utc`). Merged to `main` (`3bc581a`).
  - **`F2` (High, Partly Fixed)**: Split `publish_instagram_item()` into `try / except / else` so post-publish failures no longer flip `ig_status` back to `"failed"` or double-count it. **Remaining residual tracked in Task 11.11**: if `r2.save_queue()` keeps failing, the item stays `"queued"` (risking repost with `--no-cleanup`) and cleanup still deletes media.
  - **`F5` (Test gap, `ceabeaf`, Fixed)**: Added `publish_due_items()` regression tests covering `F1` failure-time aging, `F2` isolated save/delete errors, and `F5` real-deletion cleanup + save-after-cleanup.
- [x] **Task 11.2 (P0 — Safety: `F11`)**: Reject non-future (`<= now`) `--publish-at` timestamps in `resolve_publish_at()` (`src/uploader.py`), matching the `--schedule` guard so past timestamps cannot trigger immediate YouTube publish.
- [x] **Task 11.3 (P1 — Idempotent Scheduling: `F6`, `F14`, `F15`)**: Prevent duplicate Meta posts and silent no-op reschedules (`src/meta_uploader.py`).
  - **`F6` (High)**: Extracted `schedule_social_items()` to persist/merge `fb_post_id` across local `social_queue.json` and R2 and skip FB scheduling when a `fb_post_id` already exists (even across partial runs or legacy `seq_num` IDs).
  - **`F14` (Medium)**: Rescheduling still-`queued` IG entries updates `scheduled_at_*`/`caption`/`title` in place without re-uploading media; terminal IG entries are left untouched and logged.
  - **`F15` (Low)**: Removed position-dependent `seq_num` from `item_id` (`YYYY-MM-DD-{media_type}-{story_id}`) and matched existing/legacy rows by `_item_identity()` (`run_date`, `media_type`, `story_id`).
- [x] **Task 11.4 (P1 — Queue Integrity & Failure Visibility: `F3`, `F4`, `F7`)**: Harden R2 queue writes and error surfacing (`src/meta_uploader/`).
  - **`F3` (Medium, `ceabeaf`, Fixed)**: Added `pruned_item_ids` tombstones on `SocialQueue` (`extra="forbid"` — **merge `dev` → `main` before writing tombstones to shared R2 queues**), recorded canonical IDs in `prune_queue_and_r2()`, and skipped matching items in `schedule_social_items()`.
  - **`F4` (Medium, Fixed)**: Added `If-Match` signing in `sign_s3_request()`, `get_bytes_with_etag()`, `QueueConflictError`, and ETag conflict reload + `_merge_queues()` retry (up to 2 retries) inside `R2Client.save_queue()`.
  - **`F7` (Medium, Fixed)**: Redacted and logged FB/IG scheduling/staging errors in `schedule_social_items()` and exited `1` from `meta_uploader schedule` CLI whenever any FB or IG item fails.
- [x] **Task 11.5 (P1 — Retry & Backlog Cap: `F8`, `F10`)**: Add bounded retries and CI backlog pacing (`src/meta_uploader/`, `.github/workflows/social_publish.yml`).
  - **`F8` (Medium, Fixed)**: Retried bounded transient HTTP `5xx` and `httpx.TransportError` errors in `_wait_for_ig_container()` (`_POLL_MAX_TRANSIENT_ERRORS = 3`, reset on success); `4xx` and `media_publish` never retry blindly.
  - **`F10` (Low, Fixed)**: Passed `--max-per-run 2` in `.github/workflows/social_publish.yml` (both live and dry-run branches) so overdue backlogs stay inside `timeout-minutes: 10` (`2 × 3 min` max polling).
- [x] **Task 11.6 (P1 — YouTube Upload Safety: `F12`, `F13`)**: Guard against duplicate uploads and receipt overwrites (`src/uploader.py`).
  - **`F12` (Medium)**: Abort if `upload_result.json` already holds a real `video_id` (or fails to parse), unless `--force` / `force=True` is provided (recording an override warning; legacy `DRY_RUN` receipts remain replaceable).
  - **`F13` (Medium)**: Stop overwriting `upload_result.json` during `--dry-run` (write to `upload_result.dry_run.json` instead).
- [x] **Task 11.7 (P1 — Video-Review Gate: `F9`)**: Added [`src/video_review.py`](../src/video_review.py) (`VideoReviewSignOff` schema, `qa_report.json` + `final.mp4` SHA-256 verification, and `python -m src.video_review --approve|--reject|--check` CLI) and enforced it before `meta_uploader schedule`, `social_export.py`, and YouTube `uploader.py` (`--allow-unreviewed` dev override only).
- [ ] **Task 11.8 (P2 — Credits Truncation & Resume: `F16`, `F17`)**:
  - **`F17` (Medium)**: Ensure `description[:5000]` truncation in `build_video_insert_body()` (`src/uploader.py`) cannot drop source credits (check length in `src/qa.py` and/or trim summary instead of sources).
  - **`F16` (Low)**: Emit `--stage upload` in `format_failure_next_step()` (`src/run_state.py`) for upload failures, and make `resume_from == "auto"` (`src/pipeline/__init__.py`) rerun every stage after the earliest stale stage (including `tts`/`visuals` after `script`).
- [ ] **Task 11.9 (P2 — Fact, Vision & Licence QA: `F18`, `F19`, `F20`)**:
  - **`F18` (Medium)**: Flag numbers in narration/stat cards missing from the source article text in `verify_script_grounding()` (`src/scriptwriter/review.py`) / `src/qa.py` and surface them at script approval.
  - **`F19` (Low)**: Treat missing `GEMINI_API_KEY` as Vision QA unavailable (`vision_qa_unavailable_count` + warning / fail-closed policy) instead of silently passing pixel heuristics (`src/visual_qa.py`, `src/visuals/resolver.py`).
  - **`F20` (Low)**: Enforce allowed `va.provider` and non-empty `va.license` checks in `check_source_citations()` (`src/qa.py`).
- [ ] **Task 11.10 (P2 — Modularity & Hygiene)**: Follow-ups discovered during Phase 11 slices.
  - [x] Split `src/meta_uploader.py` (`1,147` lines) into a `src/meta_uploader/` package (`__init__.py` re-exports + `__main__.py`) per `AGENTS.md` Rule 23 before expanding Tasks 11.4/11.5.
  - [ ] Guard `r2.save_queue()` in `publish_due_items()`'s failure `except` branch so an R2 outage does not abort remaining items or cleanup.
  - [ ] Write `meta_uploader schedule --dry-run` preview to `social_queue.dry_run.json` (parity with `F13`) so existing `social_queue.json` is never touched on dry run and preview output is always written.
  - [ ] Replace deprecated `hi_audio_en_text` fixture strings in `tests/test_uploader.py` with `hinglish_audio_en_text` (removes 6 deprecation warnings).
- [x] **Task 11.11 (P0 — High: `F2` Residual, `F35`)**:
  - **`F2` (High, Fixed)**: In `publish_due_items()` (`src/meta_uploader/queue.py`), retry post-publish `r2.save_queue()` (`_save_queue_with_retry`, 3 attempts); if saving still fails, skip deleting R2 media, halt the publish loop, and skip end-of-run `prune_queue_and_r2()`.
  - **`F35` (High, Fixed)**: In `_apply_beat_edit()` / `_edit_english_and_stat_fields()` (`src/scriptwriter/review.py`), prompt for updated `english_text` (clearing it when narration changed and the user presses Enter) and `stat_value`/`stat_label`/`stat_note` (mirrored to both the beat and `beat.card`, `-` clears) so corrected facts never remain stale on screen.
- [x] **Task 11.12 (P1 — Interactive Review Safety: `F36`, `F37`)** (`src/scriptwriter/review.py`):
  - **`F36` (Medium, Fixed)**: Run `check_hinglish_narration()` on inline narration edits in `_apply_beat_edit()` (re-prompting on failure) and on `[a]pprove` in `approve_script()` (blocking Devanagari/English edits in Hinglish mode).
  - **`F37` (Low, Fixed)**: Track unsaved edits via `bool` return from `_apply_beat_edit()`/`_edit_english_and_stat_fields()` and prompt before discarding on `[q]uit`.
- [x] **Task 11.13 (P1 — Gather Reliability: `F24`, `F25`, `F26`)** (`src/gather.py`):
  - **`F24` (Medium, Fixed)**: Match `blocked_keywords` on whole-word/phrase boundaries (allowing simple plurals & `-y`/`-ies`) via `_blocked_keyword_match()` and log dropped items in `_is_blocked()`.
  - **`F25` (Medium, Fixed)**: Log failed feed fetches in `_fetch_url_text()` / `gather_news()`, and refuse to overwrite an existing `stories.json` when zero stories are gathered.
  - **`F26` (Low, Fixed)**: Reject timestamps > 5 minutes in the future and map `IST` explicitly to `+05:30` in `parse_entry_timestamp()`.
- [x] **Task 11.14 (P1 — Scriptwriter Batching Integrity: `F27`, `F28`)** (`src/scriptwriter/generation.py`):
  - **`F27` (Medium, Fixed)**: After merging batches in `_generate_batched_production_draft()`, `_synthesize_episode_metadata()` runs one lightweight Gemini call to synthesize `episode_title` and `youtube_description` across all covered headlines (falling back to Batch 1 with a warning on failure).
  - **`F28` (Medium, Fixed)**: `_retry_single_story_draft()` retries any still-omitted story individually and logs a clear warning if it still fails to return.
- [ ] **Task 11.15 (P1 — Validation & Metadata Safety: `F29`, `F30`, `F31`)** (`src/scriptwriter/validation.py`):
  - **`F29` (Medium)**: Add deterministic fallbacks for blank `outro_on_screen` (fixed outro text) and blank `visual_query` (chapter title) instead of failing the whole script run.
  - **`F30` (Medium)**: Strip/replace `<` and `>` from YouTube `title` and `description` in `build_episode_metadata()`.
  - **`F31` (Low)**: Require ≥2 distinct Hinglish function-word markers (preventing false passes on a single word like `par`) and reject Devanagari characters in on-screen text fields.
- [ ] **Task 11.16 (P2 — Pacing, Pronunciation & Hook Check: `F32`, `F33`, `F34`)** (`src/scriptwriter/prompts.py`, `src/scriptwriter/validation.py`, `config/pronunciation.json`):
  - **`F32` (Medium)**: Derive prompt word targets from the actual story/chunk count and `min/max_beats_per_story × beat word bounds` so single-batch, 3-story chunk, and 10-story prompts do not contradict each other.
  - **`F33` (Low)**: Allow digit-adjacent units/currency (`500MW`, `100km`, `Rs500`) in `normalize_pronunciation()` and add `"Rs."` to `config/pronunciation.json` so `"Rs. 500"` no longer becomes `"rupees. 500"`.
  - **`F34` (Low)**: Call `check_reel_hook_words()` during `assemble_episode_script()` and warn or shorten opening headlines exceeding 10 words.
- [ ] **Task 11.17 (P2 — Config & Schema Hardening: `F21`, `F22`, `F23`)** (`src/config_loader.py`, `src/schemas.py`):
  - **`F21` (Low)**: Wire in or remove the 9 unused config/env settings (`tts_retry_max`, `tts_retry_backoff_sec`, `caption_style`, `max_beats_per_short`, `reuse_cooldown_days`, `gather_time`, `CHANNEL_TIMEZONE`, `GATHER_TIME_LOCAL`, `PUBLISH_TIME_LOCAL`).
  - **`F22` (Low)**: Resolve timezone during config load (rejecting typos like `Asia/Kolkatta`) and enforce `min_beats_per_story <= max_beats_per_story` and `test_min_beats_per_story <= test_max_beats_per_story`.
  - **`F23` (Low)**: Reject duplicate `beat_id` values in `EpisodeScript`'s model validator.
- [ ] **Task 11.18 (P2 — `2026-12-30` Live-Run Follow-Up)** *(separate from `F1`–`F37`)*:
  - Prevent Tier-2 trend items (celebrity/movie buzz, empty sports box scores, headline-only Google News redirects) from displacing Tier-1 full-text stories (`src/gather.py`, `config/sources.yaml`).
  - Fix *Economic Times - Tech* full-text extraction pulling sidebar/related-article links instead of article body copy.
  - Tighten/log single-beat Hinglish retry when Gemini emits Devanagari twice (observed on Story `516243c77e76` beat 3).

---

## Phase 12: India Visual Sourcing Reliability & Provider Expansion *(from `2026-12-31` PD & 6-source benchmark)*

> Benchmark basis (`output/india-image-benchmark/`, 10 Indian news topics × 2 landscape photos each): `unsplash` **16/20** (`8/10`), `openverse_flickr` **16/20** (`8/10`, hit anonymous `429` on topic #10), `pib` **8/8** latest same-day `GODL-India` RSS photos, `wikimedia_pd` **6/20** (`3/10`, strong on landmarks like New Parliament), `pixabay` **4/20** (download HTTP `429` + weak relevance), `pexels` **0/20** (HTTP `401 Unauthorized`).

- [ ] **Task 12.1 (P0 — Fix Broken/Rate-Limited Existing Providers)** (`src/visuals/providers.py`, `src/visuals/resolver.py`, `.env`):
  - [ ] Owner action (blocked — Pexels APIs currently unavailable): regenerate/fix `PEXELS_API_KEY` in `.env` (currently returns HTTP `401 Unauthorized` across all queries, leaving `0` `pexels` assets in `assets/stock/catalog.db`).
  - [x] Code fix complete: fail fast and log a clear warning on HTTP `401` (add to per-run `skip_providers` and propagate across pooled prefetch beats), generalize single-provider fallback slot reservation, and run a bounded second download pass when HTTP `429` throttling skips a provider.
- [ ] **Task 12.2 (P1 — Keep `unsplash` Primary & Localize India Visual Queries)** (`config/channel.yaml`, `src/scriptwriter/prompts.py`):
  - Keep `unsplash` as `primary_provider` for general B-roll (do **not** make `public_domain` global P1 — both `2026-12-31` PD-as-P1 tests degraded visual accuracy vs `unsplash`).
  - Localize `stock_query` generation for Indian stories (e.g., `"New Delhi Parliament"`, `"Mumbai skyline"`, `"Indian metro"`, `"Supreme Court of India"`) instead of generic prompts like `"government office building"` or `"voting ballot box"`.
- [ ] **Task 12.3 (P1 — Harden `public_domain` Guards & Reuse Cap)** (`src/visuals/relevance.py`, `src/visuals/resolver.py`):
  - Fix the 3 gaps caught in `2026-12-31-pd-test-2`: (a) require exact `"white house"` phrase match (stops 1920 B&W *Longfellow House* matching via `house`+`facade`+`exterior`), (b) add `Rep.`/`Rep` to `_PD_OFFICIAL_NAME_RE` (stops US *Rep. Hixson* press-conference mismatch), and (c) require `india`/`indian` country match on `public_domain` civic/parliament queries when story context is Indian (stops Canberra Parliament House mismatch).
  - Cap Step 3.5 same-story reuse so one mismatched asset is not repeated across 3+ beats (e.g., Canberra ×3, Longfellow House ×2).
  - Keep `wikimedia_pd` scoped to verified landmark/entity queries (e.g., New Parliament Building).
- [ ] **Task 12.4 (P1 — Add Openverse API Provider for Flickr CC India Photos)** (`src/visuals/providers.py`, `src/config_loader.py`, `config/channel.yaml`, `tests/test_visuals.py`):
  - Add **Openverse** (`https://api.openverse.org/v1/images/`) restricted strictly to `source=flickr`, `license_type=commercial`, `license=cc0,by,by-sa`, and `aspect_ratio=wide`, with optional `OPENVERSE_API_TOKEN` in `.env` to avoid anonymous `429` limits.
  - Keep Vision QA mandatory on Openverse hits (benchmark included strong India hits like *Sansad Bhavan*, *Mumbai/Dharavi*, *Central Secretariat Delhi Metro*, *Muthanga Wildlife Sanctuary*, and Indian farmer, alongside occasional off-topic Flickr hits like *Taj Mahal* for court).
  - Preserve full CC license & attribution metadata (`license`, `source_url`) in `assets/stock/catalog.db` and `visuals.json`.
- [ ] **Task 12.5 (P2 — Add Official PIB `GODL-India` Same-Day Photo Source)** (`src/visuals/`, `tests/test_visuals.py`):
  - Add an opt-in **PIB India** photo fetcher (`pib.gov.in` RSS `ModId=6&Lang=1&Regid=3` using a `TubeProject/0.1` `User-Agent`; note `WIKIMEDIA_USER_AGENT` hit HTTP `403` from `www.pib.gov.in`) strictly for **same-day Indian government/minister** beats under **GODL-India** attribution.
  - Filter out infographics, stamps, embedded third-party/non-GODL images, portrait crops, and low-res files (`< 600px` wide); match strictly by press-release topic/named minister (benchmark returned real same-day *Ashwini Vaishnaw* portrait + snowy military rescue photo).
