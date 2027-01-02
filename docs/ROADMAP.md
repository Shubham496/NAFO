# TubeProject — Prioritized Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

> **Priority Legend** *(required on every task and subtask)*:
> **`P0`** = Critical / merge blocker (`dev` cannot merge to `main` while any `P0` is `[ ]`) · **`P1`** = High / reliability & safety · **`P2`** = Medium / quality, speed & modularity · **`P3`** = Low / hygiene, polish & touch-to-split.
>
> **Basis & History**: Older completed work was removed to keep this file compact; full history lives in git log and [`docs/Changes_logs_old.md`](Changes_logs_old.md). Code-review items (`F1`–`F43`) were verified against `dev` @ `4b9ab90` (`NAFO code review findings – Findings.md`, updated `2026-12-30` + `2027-01-01` missing-images addendum); verified fixed on `dev`: `F1`–`F15`, `F24`–`F29`, `F35`–`F37` (minor `F25` edge case under `P3`). Visual benchmark (`output/india-image-benchmark/`, 10 Indian news topics × 2 landscape photos): `unsplash` **16/20**, `openverse_flickr` **16/20** (anonymous `429` on topic #10), `pib` **8/8** latest `GODL-India` RSS, `wikimedia_pd` **6/20**, `pixabay` **4/20** (HTTP `429` + weak relevance), `pexels` **0/20** (HTTP `401`). Efficiency rationale lives in [`docs/AGENT_EFFICIENCY_PLAN.md`](AGENT_EFFICIENCY_PLAN.md).

---

## P0 — Critical (Merge Blockers)

*Pending: **None** — `dev` → `main` merge gate is clear.*

### Completed
- [x] **`13.1` (P0)** — Fix Instagram Scheduled Publisher `OAuthException` Code `190` & log redacted Meta Graph API error bodies (`src/meta_uploader/graph.py`, `src/meta_uploader/queue.py`, `tests/test_meta_uploader.py`, `.env`, GitHub Actions secret):
  - [x] **(P0)** Owner action: verified no token regeneration needed (account was temporarily paused by Meta; live publishing resumed cleanly on `2027-01-01`).
  - [x] **(P0)** Code fix: include redacted Meta Graph API JSON error response body (`exc.response.text`) when raising/logging `httpx.HTTPStatusError` (with regression test in `tests/test_meta_uploader.py`).
  - [x] **(P0)** Recovery: verified read-only (`GET /content_publishing_limit` HTTP `200`, `quota_usage=20/100`, `IG_ME` HTTP `200`, R2 media HTTP `200`); per owner choice, left all 13 failed `2026-12-31` items untouched on R2 to age out via automatic retention (`7d` media / `30d` record).

---

## P1 — High (Reliability & Safety)

### Pending
- [ ] **`SEP-3` (P1)**: Build standalone `src/reels/` package & CLI (`python -m src.reels --date YYYY-MM-DD`) reading directly from `stories.json` — own Hinglish/Hindi `<=60s` Reel script generator (`Puck`, Rule #18), own TTS, own `9x16` visuals + `IG-4` unique cover gate, `mews_9x16` render into `social/shorts/<idx>_<story_id>/` + `social/reels_export.json` with zero dependency on 16:9 video or `src.carousels`.

### Completed
- [x] **`SEP-2` (P1)**: Built standalone `src/carousels/` package & CLI (`python -m src.carousels --date YYYY-MM-DD`) reading directly from `stories.json` — own Gemini slide-writer (`writer.py`, fact-grounded English copy + source/stat slides + stock queries, fingerprinted `deck.json` cache), copyright-safe stock photo resolver (`visuals.py`), `1080x1350` PNG renderer (`renderer.py`), writing `social/posts/<idx>_<story_id>/` + `social/carousels_export.json` with zero dependency on `script.json`, `manifest.json`, `tts`, `ffmpeg`, `assembler`, `video_review.json`, or `src.reels`; moved `require_approved_script` import inside `resolve_visuals_for_episode()` (`src/visuals/resolver.py`) to eliminate transitive `src.scriptwriter` imports.
- [x] **`SEP-1` (P1)**: Extracted shared zero-video social utilities & standalone manifest schemas (`src/social_common.py`: `ReelsExportReport` -> `social/reels_export.json`, `CarouselsExportReport` -> `social/carousels_export.json`, `build_plain_hashtags` with slash-split categories & weak-verb stopwords, `write_plain_story_caption`, `merge_post_exports`, `merge_short_exports`) while keeping `src/social_export/models.py` re-exports backward-compatible.
- [x] **`IG-2` (P1)**: Separate Reels vs. Posts production & scheduling — added disjoint `--reel-story-ids` / `--post-story-ids` (`short_story_ids` / `post_story_ids`) selectors to `export_episode_social()` (`src/social_export/cli.py`), updated `build_social_queue()` (`src/meta_uploader/queue.py`) to default to `120`m spacing (`DEFAULT_STEP_MINUTES`) with `media_filter` (`--reels-only` / `--posts-only` in `src/meta_uploader/cli.py`) and avoid adjacent same-`story_id` slots when overlapping stories exist. *(See [`docs/research/instagram_live_audit_and_plan_2027-01-02.md`](research/instagram_live_audit_and_plan_2027-01-02.md).)*
- [x] **`IG-1` (P1)**: Rewrite Instagram captions in `_write_story_caption()` (`src/social_export/models.py`, `shorts.py`, `carousel.py`) — remove raw unclickable URLs, `•` bullet spam, and `#Shorts`, emit concise narrative copy (`english_text` preferred) + `Source: <name>` + up to 5 lowercase topic hashtags (`#nafo` prioritized).
- [x] **`F38` (P1 — `11.19`)**: Run `check_hinglish_narration()` in the non-interactive `approve_script(..., approve=True)` (`--review --approve`) path so Devanagari/English narration can never be approved (enforces hardline Hinglish rule) (`src/scriptwriter/review.py`).
- [x] **`F29` (P1 — `11.15`)**: Deterministic fallbacks for blank `outro_on_screen` (`f"Subscribe to {channel.name}"`) and blank `visual_query` (chapter title) instead of failing the whole script run (`src/scriptwriter/validation.py`).
- [x] **`12.2` (P1)**: Keep `unsplash` as `primary_provider` for general B-roll and localize `stock_query` generation for Indian stories (`config/channel.yaml`, `src/scriptwriter/prompts.py`).
- [x] **`12.3` (P1)**: Harden `public_domain` guards (exact `"white house"` phrase match, `Rep.`/`Rep` in `_PD_OFFICIAL_NAME_RE`, `india`/`indian` country match on Indian civic/parliament queries), cap Step 3.5 same-story reuse, and scope `wikimedia_pd` to landmark/entity queries (`src/visuals/relevance.py`, `src/visuals/resolver.py`).
- [x] **`12.4` (P1)**: Add Openverse API provider (`source=flickr`, `license_type=commercial`, `license=cc0,by,by-sa`, `aspect_ratio=wide`, optional `OPENVERSE_API_TOKEN`) with mandatory Vision QA and preserved CC attribution (`src/visuals/providers.py`, `src/config_loader.py`, `config/channel.yaml`, `tests/test_visuals.py`).
- [x] **`F41` (P1 — `12.7`)**: Add second-pass `_backfill_same_story_cards()` in `resolve_visuals_for_episode()` so photo-eligible `local_card` beats borrow verified photos from *any* beat of the same story within `MAX_SAME_STORY_ASSET_USES` and without back-to-back repeats; defer fallback card rendering until after backfill (`src/visuals/resolver.py`).
- [x] **`F43` (P1 — `12.7`)**: Add zero-AI configurable image-gap gate (`max_opening_card_sec: 5.0`, `max_consecutive_card_sec: 6.0`, `max_non_photo_share_pct: 10.0`; intentional `stat_card` and `intro`/`outro` exempt from consecutive/share limits only, opening window has zero exemptions), enforced in `run_prepublish_qa()` and post-`visuals` (`src/qa/image_gaps.py`, `src/qa/cli.py`, `src/pipeline/stages.py`, `config/channel.yaml`).
- [x] **`14.1` (P1)**: Automated review pack & episode ops: `src/review_pack.py` (beat-level `ffmpeg` contact sheets + transition strips + `review_digest.md`, Rule #22) and `src/episode_ops.py` wired into `src/patch_helper.py` (`episode digest`, `visual swap`, `audio anomalies`).
- [x] **`14.2` (P1)**: Content-hashed chapter cache (`--only-chapters` / `--reuse-chapters` in `src/assembler/chapter_cache.py`, `src/assembler/__init__.py`, `src/pipeline/cli.py`) and two-tier Vision QA cache (`intrinsic|` + `topic|` in `src/visual_qa.py`).

---

## P2 — Medium (Quality, Speed & Modularity)

### Pending
- [ ] **`SEP-4` (P2)**: Update `src/meta_uploader` (`cli.py`, `queue.py`) to read standalone `social/reels_export.json` and `social/carousels_export.json` independently (preserving legacy `social/social_export.json` compatibility) and decouple standalone carousel scheduling from 16:9 `video_review.json`.
- [ ] **`SEP-5` (P2)**: Update `GUIDE.md`, `docs/CURRENT_STATE.md`, and `.agents/skills/daily-news-runbook/SKILL.md` for the 3-track post-`gather` workflow (`src.pipeline` / `src.reels` / `src.carousels`), mark `src.social_export` deprecated (kept until owner approves removal), and add cross-track import isolation tests.
- [ ] **`IG-5` (P2 — Owner Action)**: Fix `@news_and_facts_only` bio link (`Watch Full Briefing 👇` currently has no link), add 2–3 Story Highlights (*Daily Briefing*, *Explainers*, *How We Verify*), and confirm Facebook Page Reels cross-posting status.
- [ ] **`F17` (P2 — `11.8`)**: Ensure `description[:5000]` truncation in `build_video_insert_body()` (`src/uploader.py`) cannot drop source credits (check length in `src/qa/content.py` and/or trim summary instead of sources).
- [ ] **`F18` (P2 — `11.9`)**: Flag numbers in narration/stat cards missing from the source article text in `verify_script_grounding()` (`src/scriptwriter/review.py`) / `src/qa/content.py` and surface them at script approval.
- [ ] **`F30` (P2 — `11.15`)**: Strip/replace `<` and `>` from YouTube `title` and `description` in `build_episode_metadata()` (`src/scriptwriter/validation.py`).
- [ ] **`F32` (P2 — `11.16`)**: Derive prompt word targets from the actual story/chunk count and `min/max_beats_per_story × beat word bounds` so single-batch, 3-story chunk, and 10-story prompts do not contradict each other (`src/scriptwriter/prompts.py`).
- [ ] **`11.10` (P2)**: Guard `r2.save_queue()` in `publish_due_items()`'s failure `except` branch so an R2 outage does not abort remaining items or cleanup (`src/meta_uploader/queue.py`).
- [ ] **`11.10` (P2)**: Write `meta_uploader schedule --dry-run` preview to `social_queue.dry_run.json` (parity with `F13`) so existing `social_queue.json` is never touched on dry run and preview output is always written (`src/meta_uploader/`).
- [ ] **`11.18` (P2)**: Prevent Tier-2 trend items (celebrity/movie buzz, empty sports box scores, headline-only Google News redirects) from displacing Tier-1 full-text stories (`src/gather/cli.py`, `config/sources.yaml`).
- [ ] **`11.18` (P2)**: Fix *Economic Times - Tech* full-text extraction pulling sidebar/related-article links instead of article body copy (`src/gather/fetching.py`).
- [ ] **`11.18` (P2)**: Tighten single-beat Hinglish retry / per-story fallback when Gemini emits Devanagari twice so whole `script` runs do not abort (`2027-01-02` wasted `118.2s` across 2 failed runs: `fc062ff3cf5a` beat 2 `85.2s`, `73ec543002eb` beat 4 `33.0s`; earlier `516243c77e76` beat 3) (`src/scriptwriter/generation.py`, `src/scriptwriter/prompts.py`).
- [ ] **`14.6` (P2)**: Populate `api_calls`, `tokens_in`, and `tokens_out` in `logs/run_logs.db` `activity_logs` across Gemini stages (`script`, `tts`, `visuals`/Vision QA, `gather` clustering) so per-run API call counts and token spend are auditable in SQLite (`2027-01-02` recorded `NULL` for all three) (`src/run_log/`, `src/scriptwriter/`, `src/tts/`, `src/visual_qa.py`, `src/visual_qa_batch.py`).
- [ ] **`12.1` (P2)**: Owner action (deferred — Pexels APIs currently unavailable): regenerate/fix `PEXELS_API_KEY` in `.env` (currently HTTP `401 Unauthorized`, `0` `pexels` assets in `assets/stock/catalog.db`), then remove `"pexels"` from `visuals.low_priority_providers` in `config/channel.yaml`.
- [ ] **`12.5` (P2)**: Add opt-in **PIB India** `GODL-India` same-day photo fetcher (`pib.gov.in` RSS `ModId=6&Lang=1&Regid=3` using `TubeProject/0.1` `User-Agent`; `WIKIMEDIA_USER_AGENT` hits HTTP `403`) strictly for same-day Indian government/minister beats, filtering out infographics, stamps, non-GODL embeds, portrait crops, and `< 600px` images (`src/visuals/`, `tests/test_visuals.py`).
- [ ] **`12.6b` (P2 — Rule #23 Touch-to-Split, `src/` 600–999 lines)** *(one module per slice on a dedicated branch, preserving `__init__.py` re-exports & `__main__.py`)*:
  - [ ] **(P2)** `src/cards.py` (`942` lines)
  - [ ] **(P2)** `src/visuals/resolver.py` (`842` lines)
  - [ ] **(P2)** `src/visuals/relevance.py` (`710` lines)
  - [ ] **(P2)** `src/visuals/providers.py` (`648` lines)
  - [ ] **(P2)** `src/thumbnail.py` (`630` lines)

> *Unscoped visual ideas (not yet committed)*: curated local Indian civic/institution fallback photo library (`GODL`/CC/PD with recorded licence) tried before text cards; single contact-sheet AI mismatch check per episode.

### Completed
- [x] **`IG-4` (P2)**: Cleaner 9:16 Reels visual packaging & photo-required cover gate — added `_cover_photo_key()` and `_select_reel_cover_beat()` (`src/social_export/models.py`) enforced serially in `export_episode_social()` (`src/social_export/cli.py`, `--allow-card-covers` opt-out) to skip/warn on text-only or duplicate-photo IG Reel covers and promote a unique later story photo via `cover_visual_override` (`src/social_export/shorts.py`); blocked cross-story Step 3 opener reuse on `9x16` (`src/visuals/resolver.py`); lightened `mews_9x16` badge/caption box borders (`src/assembler/overlays.py`); switched `headline_card` fallback from loud Cobalt `#1A3FD4` to Deep Navy `bg_stat` `#0C1747` (`src/cards.py`).
- [x] **`IG-3` (P2)**: Prioritise higher-shareability / viral-ready verified stories — added declarative `ranking` config (`ShareabilityBucket`, `RankingConfig` in `src/config_loader.py` + `config/sources.yaml`), deterministic word-boundary capped `compute_shareability_score()` boost in `cluster_and_rank_stories()` (`src/gather/clustering.py`, re-exported via `src/gather/__init__.py`), and concise grounded-stakes hook guidance in `build_scriptwriter_prompt()` (`src/scriptwriter/prompts.py`).
- [x] **`F39` (P2 — `11.19`)**: Guard `generate_script_and_metadata()` / CLI against overwriting an existing approved, edited, or pre-existing `script.json` (tracked via `script.json.sha256` sidecar) unless `--force` is passed (`src/scriptwriter/generation.py`, `src/scriptwriter/__init__.py`).
- [x] **`12.1` (P2)**: Deprioritize Pexels via `visuals.low_priority_providers: ["pexels"]` across `_provider_order()`, local pool selection, and remote candidate ranking (`config/channel.yaml`, `src/visuals/resolver.py`).
- [x] **`12.1` (P2)**: Fail fast and warn on HTTP `401` (per-run `skip_providers` across pooled prefetch beats), generalize single-provider fallback slot reservation, and run a bounded second download pass when HTTP `429` throttles a provider (`src/visuals/providers.py`, `src/visuals/resolver.py`).
- [x] **`12.6a` (P2)**: Split `src/` ≥1,000-line modules into packages: `src/gather/` (`1,185` lines), `src/social_export/` (`1,028` lines), and `src/qa/` (`1,007` lines).
- [x] **`F42` (P2 — `12.7`)**: Replaced narrow `stock_photo`-only fallback warning with `evaluate_image_gaps()` reporting every photo-eligible beat falling back to `local_card` in `details["fallback_beat_ids"]` and warnings (`src/qa/image_gaps.py`, `src/qa/content.py`).
- [x] **`14.3` (P2)**: Batched `2×2` grid Vision QA (`src/visual_qa_batch.py`, `src/visuals/resolver.py`), `python -m src.pipeline doctor` preflight (`src/doctor.py`), and `patch_helper script check` (`src/script_check.py`).
- [x] **`14.4` (P2)**: Lean Production Chat Mode in `.agents/skills/daily-news-runbook/SKILL.md` and `docs/CURRENT_STATE.md` line 73 split into compact per-stage bullets.

---

## P3 — Low (Hygiene, Polish & Touch-to-Split)

### Pending
- [ ] **`IG-6` (P3)**: Run 30-day controlled Instagram test & baseline tracking in Insights (3s hold, avg watch time, shares/saves per reach, profile visits, follows per 1K plays).
- [ ] **`F16` (P3 — `11.8`)**: Emit `--stage upload` in `format_failure_next_step()` (`src/run_state.py`) for upload failures, and make `resume_from == "auto"` (`src/pipeline/__init__.py`) rerun every stage after the earliest stale stage (including `tts`/`visuals` after `script`).
- [ ] **`F19` (P3 — `11.9`)**: Treat missing `GEMINI_API_KEY` as Vision QA unavailable (`vision_qa_unavailable_count` + warning / fail-closed policy) instead of silently passing pixel heuristics (`src/visual_qa.py`, `src/visuals/resolver.py`).
- [ ] **`F20` (P3 — `11.9`)**: Enforce allowed `va.provider` and non-empty `va.license` checks in `check_source_citations()` (`src/qa/content.py`).
- [ ] **`F31` (P3 — `11.15`)**: Require ≥2 distinct Hinglish function-word markers (preventing false passes on a single word like `par`) and reject Devanagari characters in on-screen text fields (`src/scriptwriter/validation.py`).
- [ ] **`F33` (P3 — `11.16`)**: Allow digit-adjacent units/currency (`500MW`, `100km`, `Rs500`) in `normalize_pronunciation()` and add `"Rs."` to `config/pronunciation.json` so `"Rs. 500"` no longer becomes `"rupees. 500"`.
- [ ] **`F34` (P3 — `11.16`)**: Call `check_reel_hook_words()` during `assemble_episode_script()` and warn or shorten opening headlines exceeding 10 words (`src/scriptwriter/validation.py`).
- [ ] **`F21` (P3 — `11.17`)**: Wire in or remove the 9 unused config/env settings (`tts_retry_max`, `tts_retry_backoff_sec`, `caption_style`, `max_beats_per_short`, `reuse_cooldown_days`, `gather_time`, `CHANNEL_TIMEZONE`, `GATHER_TIME_LOCAL`, `PUBLISH_TIME_LOCAL`) (`src/config_loader.py`).
- [ ] **`F22` (P3 — `11.17`)**: Resolve timezone during config load (rejecting typos like `Asia/Kolkatta`) and enforce `min_beats_per_story <= max_beats_per_story` and `test_min_beats_per_story <= test_max_beats_per_story` (`src/config_loader.py`).
- [ ] **`F23` (P3 — `11.17`)**: Reject duplicate `beat_id` values in `EpisodeScript`'s model validator (`src/schemas.py`).
- [ ] **`F40` (P3 — `11.19`)**: Validate `--stories` is strictly within `1..10` (and stop `story_count or default_count` from silently treating `0` as default) (`src/scriptwriter/__init__.py`).
- [ ] **`F25` edge case (P3 — `11.18`)**: Avoid writing an empty `stories.json` (`stories: []`) when 0 stories are gathered and no prior `stories.json` exists yet (`src/gather/cli.py:257-266`; existing files are already protected).
- [ ] **`11.10` (P3)**: Replace deprecated `hi_audio_en_text` fixture strings in `tests/test_uploader.py` with `hinglish_audio_en_text` (removes 6 deprecation warnings).
- [ ] **`14.7` (P3)**: Audit the 6 `stat_card` number-mismatch warnings surfaced on `2027-01-02` (`beat_09`: `71`, `beat_13`: `272.2`, `beat_15`: `34.1`, `beat_16`: `33983.9`, `beat_40`: `16071`, `beat_46`: `937500`) to separate comma/decimal/unit formatting mismatches from real narration omissions, and tighten `check_source_citations()` normalization or prompt guidance (`src/qa/content.py`, `src/scriptwriter/prompts.py`).
- [ ] **`12.6c` (P3 — Rule #23 Touch-to-Split, `src/` 501–599 lines)**: Trim/split on touch: `src/assembler/overlays.py` (`567`), `src/visual_qa.py` (`566`), `src/assembler/render.py` (`551`), `src/stock_catalog.py` (`536`), `src/pipeline/__init__.py` (`528`), `src/meta_uploader/queue.py` (`522`), `src/uploader.py` (`516`), `src/schemas.py` (`515`), `src/tts/splitting.py` (`505`).
- [ ] **`12.6d` (P3 — Rule #23 Touch-to-Split, `tests/` >1,000 lines)**: Split on touch: `tests/test_visuals.py` (`1,893`), `tests/test_meta_uploader.py` (`1,573`), `tests/test_scriptwriter.py` (`1,162`), `tests/test_assembler.py` (`1,022`) *(550–976 range: `test_gather.py` `976`, `test_pipeline.py` `921`, `test_tts.py` `661`, `test_social_export.py` `599`, `test_qa.py` `550`)*.

### Completed
- [x] **`14.5` (P3)**: Emit compact 5–8 line `[SUMMARY]` stdout blocks at the end of all 7 stage CLIs (`gather`, `script`, `tts`, `visuals`, `render`, `qa`, `social_export`) via `src/cli_summary.py`.
