# TubeProject — Phased Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

> Completed **Phases 0–10**, **Structure Fixes (Phases A–G)**, and completed **Phase 11** tasks (`11.1`–`11.7`, `11.11`–`11.14`, plus the `src/meta_uploader/` split in `11.10`) were removed to keep this file compact; full history lives in git log and [`docs/Changes_logs_old.md`](Changes_logs_old.md).
>
> **Priority Legend** *(required on every task and subtask)*: **`P0`** = Critical / merge blocker (`dev` cannot merge to `main` while any `P0` is `[ ]`) · **`P1`** = High / reliability & safety · **`P2`** = Medium / quality, speed & modularity · **`P3`** = Low / hygiene, polish & touch-to-split.

---

## Phase 11: Code Review Hardening *(pending P1/P2 items only)*

> Source: verified against `dev` @ `4b9ab90` (`NAFO code review findings – Findings.md`, updated `2026-12-30` + `2027-01-01` missing-images addendum). Verified **fixed on `dev`**: `F1`–`F15`, `F24`–`F29`, `F35`–`F37` (minor `F25` edge case noted below). Completed items (`11.1`–`11.7`, `11.11`–`11.14`) were cleared above.

- [ ] **Task 11.8 (P2 — Credits Truncation & Resume: `F16`, `F17`)**:
  - [ ] **`F17` (P2 — Medium)**: Ensure `description[:5000]` truncation in `build_video_insert_body()` (`src/uploader.py`) cannot drop source credits (check length in `src/qa/content.py` and/or trim summary instead of sources).
  - [ ] **`F16` (P3 — Low)**: Emit `--stage upload` in `format_failure_next_step()` (`src/run_state.py`) for upload failures, and make `resume_from == "auto"` (`src/pipeline/__init__.py`) rerun every stage after the earliest stale stage (including `tts`/`visuals` after `script`).
- [ ] **Task 11.9 (P2 — Fact, Vision & Licence QA: `F18`, `F19`, `F20`)**:
  - [ ] **`F18` (P2 — Medium)**: Flag numbers in narration/stat cards missing from the source article text in `verify_script_grounding()` (`src/scriptwriter/review.py`) / `src/qa/content.py` and surface them at script approval.
  - [ ] **`F19` (P3 — Low)**: Treat missing `GEMINI_API_KEY` as Vision QA unavailable (`vision_qa_unavailable_count` + warning / fail-closed policy) instead of silently passing pixel heuristics (`src/visual_qa.py`, `src/visuals/resolver.py`).
  - [ ] **`F20` (P3 — Low)**: Enforce allowed `va.provider` and non-empty `va.license` checks in `check_source_citations()` (`src/qa/content.py`).
- [ ] **Task 11.10 (P2 — Modularity & Hygiene)**: Follow-ups discovered during Phase 11 slices.
  - [ ] **(P2)** Guard `r2.save_queue()` in `publish_due_items()`'s failure `except` branch so an R2 outage does not abort remaining items or cleanup.
  - [ ] **(P2)** Write `meta_uploader schedule --dry-run` preview to `social_queue.dry_run.json` (parity with `F13`) so existing `social_queue.json` is never touched on dry run and preview output is always written.
  - [ ] **(P3)** Replace deprecated `hi_audio_en_text` fixture strings in `tests/test_uploader.py` with `hinglish_audio_en_text` (removes 6 deprecation warnings).
- [ ] **Task 11.15 (P1 — Validation & Metadata Safety: `F29`, `F30`, `F31`)** (`src/scriptwriter/validation.py`):
  - [x] **`F29` (P1 — Medium)**: Add deterministic fallbacks for blank `outro_on_screen` (fixed outro text) and blank `visual_query` (chapter title) instead of failing the whole script run.
  - [ ] **`F30` (P2 — Medium)**: Strip/replace `<` and `>` from YouTube `title` and `description` in `build_episode_metadata()`.
  - [ ] **`F31` (P3 — Low)**: Require ≥2 distinct Hinglish function-word markers (preventing false passes on a single word like `par`) and reject Devanagari characters in on-screen text fields.
- [ ] **Task 11.16 (P2 — Pacing, Pronunciation & Hook Check: `F32`, `F33`, `F34`)** (`src/scriptwriter/prompts.py`, `src/scriptwriter/validation.py`, `config/pronunciation.json`):
  - **`F32` (P2 — Medium)**: Derive prompt word targets from the actual story/chunk count and `min/max_beats_per_story × beat word bounds` so single-batch, 3-story chunk, and 10-story prompts do not contradict each other.
  - **`F33` (P3 — Low)**: Allow digit-adjacent units/currency (`500MW`, `100km`, `Rs500`) in `normalize_pronunciation()` and add `"Rs."` to `config/pronunciation.json` so `"Rs. 500"` no longer becomes `"rupees. 500"`.
  - **`F34` (P3 — Low)**: Call `check_reel_hook_words()` during `assemble_episode_script()` and warn or shorten opening headlines exceeding 10 words.
- [ ] **Task 11.17 (P3 — Config & Schema Hardening: `F21`, `F22`, `F23`)** (`src/config_loader.py`, `src/schemas.py`):
  - **`F21` (P3 — Low)**: Wire in or remove the 9 unused config/env settings (`tts_retry_max`, `tts_retry_backoff_sec`, `caption_style`, `max_beats_per_short`, `reuse_cooldown_days`, `gather_time`, `CHANNEL_TIMEZONE`, `GATHER_TIME_LOCAL`, `PUBLISH_TIME_LOCAL`).
  - **`F22` (P3 — Low)**: Resolve timezone during config load (rejecting typos like `Asia/Kolkatta`) and enforce `min_beats_per_story <= max_beats_per_story` and `test_min_beats_per_story <= test_max_beats_per_story`.
  - **`F23` (P3 — Low)**: Reject duplicate `beat_id` values in `EpisodeScript`'s model validator.
- [ ] **Task 11.18 (P2 — `2026-12-30` Live-Run Follow-Up)** *(separate from `F1`–`F43`)*:
  - [ ] **(P2)** Prevent Tier-2 trend items (celebrity/movie buzz, empty sports box scores, headline-only Google News redirects) from displacing Tier-1 full-text stories (`src/gather/cli.py`, `config/sources.yaml`).
  - [ ] **(P2)** Fix *Economic Times - Tech* full-text extraction pulling sidebar/related-article links instead of article body copy (`src/gather/fetching.py`).
  - [ ] **(P3)** Tighten/log single-beat Hinglish retry when Gemini emits Devanagari twice (observed on Story `516243c77e76` beat 3).
  - [ ] **`F25` edge case (P3 — Low)**: Avoid writing an empty `stories.json` (`stories: []`) when 0 stories are gathered and no prior `stories.json` exists yet (`src/gather/cli.py:257-266`; existing files are already protected).
- [ ] **Task 11.19 (P1 — Script Approval & Overwrite Safety: `F38`, `F39`, `F40`)** (`src/scriptwriter/review.py`, `src/scriptwriter/generation.py`, `src/scriptwriter/__init__.py`):
  - [ ] **`F38` (P1 — Medium)**: Run `check_hinglish_narration()` in the non-interactive `approve_script(..., approve=True)` (`--review --approve`) path so Devanagari/English narration can never be approved (enforces hardline Hinglish rule).
  - [ ] **`F39` (P2 — Medium)**: Guard `generate_script_and_metadata()` / CLI against overwriting an existing approved or edited `script.json` unless `--force` is passed.
  - [ ] **`F40` (P3 — Low)**: Validate `--stories` is strictly within `1..10` (and stop `story_count or default_count` from silently treating `0` as default).

---

## Phase 12: India Visual Sourcing Reliability & Provider Expansion *(from `2026-12-31` PD & 6-source benchmark)*

> Benchmark basis (`output/india-image-benchmark/`, 10 Indian news topics × 2 landscape photos each): `unsplash` **16/20** (`8/10`), `openverse_flickr` **16/20** (`8/10`, hit anonymous `429` on topic #10), `pib` **8/8** latest same-day `GODL-India` RSS photos, `wikimedia_pd` **6/20** (`3/10`, strong on landmarks like New Parliament), `pixabay` **4/20** (download HTTP `429` + weak relevance), `pexels` **0/20** (HTTP `401 Unauthorized`).

- [ ] **Task 12.1 (P2 — Fix Broken/Rate-Limited Existing Providers)** (`src/visuals/providers.py`, `src/visuals/resolver.py`, `config/channel.yaml`, `.env`):
  - [ ] **(P2)** Owner action (deferred — Pexels APIs currently unavailable): regenerate/fix `PEXELS_API_KEY` in `.env` (currently returns HTTP `401 Unauthorized` across all queries, leaving `0` `pexels` assets in `assets/stock/catalog.db`), then remove `"pexels"` from `visuals.low_priority_providers` in `config/channel.yaml`.
  - [x] **(P2)** Deprioritize Pexels via `visuals.low_priority_providers: ["pexels"]` so `pexels` is ordered and sampled strictly last across `_provider_order()`, local pool selection, and remote candidate ranking until APIs are configured.
  - [x] **(P2)** Code fix complete: fail fast and log a clear warning on HTTP `401` (add to per-run `skip_providers` and propagate across pooled prefetch beats), generalize single-provider fallback slot reservation, and run a bounded second download pass when HTTP `429` throttling skips a provider.
- [x] **Task 12.2 (P1 — Keep `unsplash` Primary & Localize India Visual Queries)** (`config/channel.yaml`, `src/scriptwriter/prompts.py`):
  - Keep `unsplash` as `primary_provider` for general B-roll (do **not** make `public_domain` global P1 — both `2026-12-31` PD-as-P1 tests degraded visual accuracy vs `unsplash`).
  - Localize `stock_query` generation for Indian stories (e.g., `"New Delhi Parliament"`, `"Mumbai skyline"`, `"Indian metro"`, `"Supreme Court of India"`) instead of generic prompts like `"government office building"` or `"voting ballot box"`.
- [x] **Task 12.3 (P1 — Harden `public_domain` Guards & Reuse Cap)** (`src/visuals/relevance.py`, `src/visuals/resolver.py`):
  - Fix the 3 gaps caught in `2026-12-31-pd-test-2`: (a) require exact `"white house"` phrase match (stops 1920 B&W *Longfellow House* matching via `house`+`facade`+`exterior`), (b) add `Rep.`/`Rep` to `_PD_OFFICIAL_NAME_RE` (stops US *Rep. Hixson* press-conference mismatch), and (c) require `india`/`indian` country match on `public_domain` civic/parliament queries when story context is Indian (stops Canberra Parliament House mismatch).
  - Cap Step 3.5 same-story reuse so one mismatched asset is not repeated across 3+ beats (e.g., Canberra ×3, Longfellow House ×2).
  - Keep `wikimedia_pd` scoped to verified landmark/entity queries (e.g., New Parliament Building).
- [x] **Task 12.4 (P1 — Add Openverse API Provider for Flickr CC India Photos)** (`src/visuals/providers.py`, `src/config_loader.py`, `config/channel.yaml`, `tests/test_visuals.py`):
  - Add **Openverse** (`https://api.openverse.org/v1/images/`) restricted strictly to `source=flickr`, `license_type=commercial`, `license=cc0,by,by-sa`, and `aspect_ratio=wide`, with optional `OPENVERSE_API_TOKEN` in `.env` to avoid anonymous `429` limits.
  - Keep Vision QA mandatory on Openverse hits (benchmark included strong India hits like *Sansad Bhavan*, *Mumbai/Dharavi*, *Central Secretariat Delhi Metro*, *Muthanga Wildlife Sanctuary*, and Indian farmer, alongside occasional off-topic Flickr hits like *Taj Mahal* for court).
  - Preserve full CC license & attribution metadata (`license`, `source_url`) in `assets/stock/catalog.db` and `visuals.json`.
- [ ] **Task 12.5 (P2 — Add Official PIB `GODL-India` Same-Day Photo Source)** (`src/visuals/`, `tests/test_visuals.py`):
  - Add an opt-in **PIB India** photo fetcher (`pib.gov.in` RSS `ModId=6&Lang=1&Regid=3` using a `TubeProject/0.1` `User-Agent`; note `WIKIMEDIA_USER_AGENT` hit HTTP `403` from `www.pib.gov.in`) strictly for **same-day Indian government/minister** beats under **GODL-India** attribution.
  - Filter out infographics, stamps, embedded third-party/non-GODL images, portrait crops, and low-res files (`< 600px` wide); match strictly by press-release topic/named minister (benchmark returned real same-day *Ashwini Vaishnaw* portrait + snowy military rescue photo).
- [ ] **Task 12.6 (P2 — Modularize Files >500 Lines, Rule 23 Touch-to-Split)** *(17 `src/` + 9 `tests/` files; split one module per slice on a dedicated branch, preserving `__init__.py` re-exports & `__main__.py`)*:
  - [x] **12.6a (P2 — `src/` ≥1,000 lines, split first)**:
    - [x] **(P2)** `src/gather.py` (`1,185` lines) → `src/gather/` package (`fetching.py`, `trends.py`, `clustering.py`, `dedup.py`, `cli.py`, `__init__.py`, `__main__.py`)
    - [x] **(P2)** `src/social_export.py` (`1,028` lines) → `src/social_export/` package (cards/carousel, shorts render, CLI)
    - [x] **(P2)** `src/qa.py` (`1,007` lines) → `src/qa/` package (`models.py`, `media.py`, `content.py`, `cli.py`, `__init__.py`, `__main__.py`)
  - [ ] **12.6b (P2 — `src/` 600–999 lines, split next)**:
    - [ ] **(P2)** `src/cards.py` (`942` lines)
    - [ ] **(P2)** `src/visuals/resolver.py` (`842` lines)
    - [ ] **(P2)** `src/visuals/relevance.py` (`710` lines)
    - [ ] **(P2)** `src/visuals/providers.py` (`648` lines)
    - [ ] **(P2)** `src/thumbnail.py` (`630` lines)
  - [ ] **12.6c (P3 — `src/` 501–599 lines, trim/split on touch)**:
    - [ ] **(P3)** `src/assembler/overlays.py` (`567`), `src/visual_qa.py` (`566`), `src/assembler/render.py` (`551`), `src/stock_catalog.py` (`536`), `src/pipeline/__init__.py` (`528`), `src/meta_uploader/queue.py` (`522`), `src/uploader.py` (`516`), `src/schemas.py` (`515`), `src/tts/splitting.py` (`505`)
  - [ ] **12.6d (P3 — `tests/` >1,000 lines, split on touch)**:
    - [ ] **(P3)** `tests/test_visuals.py` (`1,893`), `tests/test_meta_uploader.py` (`1,573`), `tests/test_scriptwriter.py` (`1,162`), `tests/test_assembler.py` (`1,022`) *(550–976 range: `test_gather.py` `976`, `test_pipeline.py` `921`, `test_tts.py` `661`, `test_social_export.py` `599`, `test_qa.py` `550`)*
- [x] **Task 12.7 (P1 — Eliminate Missing-Image Gaps: `F41`, `F42`, `F43`)** *(from `2027-01-01` addendum)* (`src/visuals/resolver.py`, `src/qa/image_gaps.py`, `src/qa/content.py`, `src/qa/cli.py`, `src/pipeline/stages.py`, `config/channel.yaml`):
  - [x] **`F41` (P1 — High)**: Add a second pass (`_backfill_same_story_cards()`) in `resolve_visuals_for_episode()` so photo-eligible `local_card` beats borrow verified photos from *any* beat of the same story (not only earlier beats), respecting `MAX_SAME_STORY_ASSET_USES` and avoiding back-to-back repeats while leaving intentional cards untouched; deferred fallback card rendering until after backfill.
  - [x] **`F42` (P2 — Medium)**: Replaced narrow `stock_photo`-only fallback warning in `check_source_citations()` with `evaluate_image_gaps()` (`src/qa/image_gaps.py`), reporting every photo-eligible beat falling back to `local_card` in `details["fallback_beat_ids"]` and warnings.
  - [x] **`F43` (P1 — High)**: Added zero-AI configurable image-gap gate (`max_opening_card_sec: 5.0`, `max_consecutive_card_sec: 6.0`, `max_non_photo_share_pct: 10.0` in `config/channel.yaml`; intentional `stat_card` and `intro`/`outro` exempt from consecutive/share limits only, opening window has zero exemptions). Enforced hard-fail both in `run_prepublish_qa()` and immediately post-`visuals` (`_run_visuals()` passing fresh `assets=assets` + `python -m src.visuals` CLI, using `timings.json` or deterministic estimates).
  - *Ideas (unscoped, not yet committed)*: curated local Indian civic/institution fallback photo library (`GODL`/CC/PD with recorded licence) tried before text cards; single contact-sheet AI mismatch check per episode.

---

## Phase 13: Social Publisher Auth & Error Observability

- [x] **Task 13.1 (P0 — Fix Instagram Scheduled Publisher `OAuthException` Code `190` & Log Graph API Error Bodies)** (`src/meta_uploader/graph.py`, `src/meta_uploader/queue.py`, `tests/test_meta_uploader.py`, `.env`, GitHub Actions secret):
  - *Incident (`2026-12-31`)*: `Instagram Scheduled Publisher` failed on `graph.facebook.com/v22.0/***/media` with HTTP `400` (`OAuthException` code `190`). Owner confirmed account was temporarily paused by Meta (no token regeneration required); verified `2027-01-01` healthy (`GET /content_publishing_limit` HTTP `200`, `quota_usage=20/100`, `2027-01-01` posts published cleanly through `17:00 UTC`).
  - [x] **(P0)** Owner action: verified no token regeneration needed (account was temporarily paused by Meta; live publishing resumed cleanly on `2027-01-01`).
  - [x] **(P0)** Code fix: include redacted Meta Graph API JSON error response body (`exc.response.text`) when raising/logging `httpx.HTTPStatusError` in `src/meta_uploader/graph.py` / `src/meta_uploader/queue.py` (with regression test in `tests/test_meta_uploader.py`) so future failures never hide behind generic `400 Bad Request`.
  - [x] **(P0)** Recovery: verified read-only (`GET /content_publishing_limit` HTTP `200`, `quota_usage=20/100`, `IG_ME` HTTP `200`, R2 media HTTP `200`); per owner choice, left all 13 failed `2026-12-31` items untouched on R2 to age out via automatic retention cleanup (`7d` media / `30d` record).

---

## Phase 14: Agent Offloading & Daily Production Efficiency *(from [`docs/AGENT_EFFICIENCY_PLAN.md`](AGENT_EFFICIENCY_PLAN.md))*

> Motivation (`logs/run_logs.db` + `2027-01-01` run): `src/` is `23,342` lines (`tests/` `14,089`), raw `stories.json` is `408 KB`, `visuals` averages `437.2s` (max `1,092.8s`), `render` ran `3×` (`555.7s`), and manual/agent review created a `29 min` gap before render.

- [x] **Task 14.1 (P1 — Automated Review Pack & Episode Digest Scripts)**:
  - [x] **`(P1)`** Add `src/review_pack.py` (`python -m src.review_pack --date YYYY-MM-DD [--only-chapters ...]`) to generate labeled beat-level `ffmpeg` contact sheets + transition strips + compact `review_digest.md` (`< 3 KB`), automating `AGENTS.md` Rule #22.
  - [x] **`(P1)`** Extend `src/patch_helper.py` (via `src/episode_ops.py`) with `episode digest`, `visual swap` (atomic `visuals.json` + optional `catalog.db` ban + card re-render), and `audio anomalies` (CPS/silence/hold outliers).
- [x] **Task 14.2 (P1 — Incremental Render & Two-Tier Vision QA Cache)**:
  - [x] **`(P1)`** Add content-hashed chapter caching and `--only-chapters` / `--reuse-chapters` to `src/assembler/chapter_cache.py`, `src/assembler/__init__.py`, and `src/pipeline/cli.py` so single-beat patches re-render in `~15–30s` instead of `~195s`.
  - [x] **`(P1)`** Split `src/visual_qa.py` cache into *intrinsic* (`intrinsic|model|sha256(img)`) and *topic* (`topic|model|sha256(img)|norm_query`, dropping `on_screen_text`) to eliminate redundant `5.0s` Vision QA calls on reused stock photos.
- [x] **Task 14.3 (P2 — Batched Vision QA, Preflight Doctor & Fact-Check Script)**:
  - [x] **`(P2)`** Add batched `2×2` grid Vision QA (`2–4` candidates per Gemini call) in `src/visual_qa_batch.py` / `src/visuals/resolver.py` to cut `visuals` runtime ~60–70%.
  - [x] **`(P2)`** Add `python -m src.pipeline doctor` preflight check (`src/doctor.py`: keys, provider reachability, Meta token health with secret redaction, stale `run_logs.db` `running` rows, `output/` disk usage, `run.json` resume state).
  - [x] **`(P2)`** Add `patch_helper script check` (`src/script_check.py`) pairing claims/numbers/dates with source snippets + Hinglish/Devanagari/hook checks before Human Gate #1 (pairs with `F18`/`F38`).
- [ ] **Task 14.4 (P2 — Lean Production Runbook & Doc Slimming)**:
  - [ ] **`(P2)`** Update `.agents/skills/daily-news-runbook/SKILL.md` to separate lean **Production Chat Mode** (Runbook Quick Card + subagent Fact-Check / Visual QA / Audio / Debugger roles) from Development Slice Mode, and split `docs/CURRENT_STATE.md` line 73 (`2,945` chars) into compact per-stage bullets.
- [ ] **Task 14.5 (P3 — Stage CLI Summaries)**:
  - [ ] **`(P3)`** Emit a compact 5–8 line `[SUMMARY]` stdout block at the end of all 7 stage CLIs (`gather`, `script`, `tts`, `visuals`, `render`, `qa`, `social_export`) so agents don't inspect large JSON outputs just to verify completion.
