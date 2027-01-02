# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 154] - 2027-01-02 (`SEP-1` & `SEP-2`: Standalone `src.carousels` Pipeline & Shared `social_common.py`)
- **Feature Added / Modified**:
  - **`SEP-1` ([`src/social_common.py`](src/social_common.py))**: extracted zero-video shared export schemas (`StoryShortExport`, `StoryPostExport`, `SocialExportReport`, plus standalone `ReelsExportReport` -> `social/reels_export.json` and `CarouselsExportReport` -> `social/carousels_export.json`), `build_plain_hashtags()` (adds weak-verb stopwords `issues`/`forms`/`does`/`attaches`/`gets`/`makes`/`takes`/`hits`/`sets` and splits slash/ampersand categories like `Business/Banking`), `write_plain_story_caption()`, `_parse_story_ids()`, `merge_post_exports()`, and `merge_short_exports()`. Re-exported shared symbols in [`src/social_export/models.py`](src/social_export/models.py) for backward compatibility.
  - **`SEP-2` ([`src/carousels/`](src/carousels/))**: added standalone 4:5 Instagram carousel package & CLI (`python -m src.carousels --date YYYY-MM-DD`) reading directly from `stories.json` with zero dependency on video `script.json`, `manifest.json`, `tts`, `ffmpeg`, `assembler`, `video_review.json`, or `src.reels`:
    - `models.py`: pure Pydantic slide/deck schemas (`CarouselSlideDraft`, `CarouselDeckDraft`, `CarouselSlidePlan`, `CarouselDeck`).
    - `writer.py`: category-balanced story selection, strict fact-grounded English prompt builder, Gemini structured output with model fallback, and SHA-256 `story_fingerprint()` caching to `deck.json` (`--force` to bypass).
    - `visuals.py`: copyright-safe stock photo lookup for `1080x740` landscape photo zones (`aspect="16x9"`) with cross-story cover deduplication and fail-closed navy fallback.
    - `renderer.py`: standalone `1080x1350` PNG renderer (`cover`, `detail`, `stat`, `sources`) + clean IG `caption.txt`.
    - `cli.py`, `__init__.py`, `__main__.py`: offline validation before paid API calls, partial `--story-ids` merge into `social/carousels_export.json`, `--no-stock` / `--no-vision-qa` flags, and compact `[SUMMARY]` output via `src/cli_summary.py`.
  - **[`src/visuals/resolver.py`](src/visuals/resolver.py)**: moved `from src.scriptwriter import require_approved_script` inside `resolve_visuals_for_episode()` so importing `src.visuals` or `src.carousels` never loads `src.scriptwriter`.
  - Added [`tests/test_carousels.py`](tests/test_carousels.py) covering hashtag cleanup/category splitting, story selection & unknown-ID errors, `deck.json` fingerprint caching, end-to-end video-free generation & partial merge, and subprocess import isolation.
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) (added `SEP-1`–`SEP-5`, checked off `SEP-1` & `SEP-2`) and archived `[Entry 139]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_common.py` (new), `src/social_export/models.py`, `src/carousels/__init__.py` (new), `src/carousels/__main__.py` (new), `src/carousels/models.py` (new), `src/carousels/writer.py` (new), `src/carousels/visuals.py` (new), `src/carousels/renderer.py` (new), `src/carousels/cli.py` (new), `src/visuals/resolver.py`, `tests/test_carousels.py` (new), `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New standalone CLI `python -m src.carousels` writing `social/posts/<idx>_<story_id>/deck.json`, `slide_*.png`, `caption.txt`, and `social/carousels_export.json`; legacy `src.social_export` and `social/social_export.json` remain intact and unchanged.
- **Bugs Fixed**:
  - Weak headline verbs (`#issues`, `#forms`, `#does`) and merged slash categories (`#businessbanking`) leaked into IG hashtags; filtered and split in `build_plain_hashtags()`.
  - Top-level `require_approved_script` import in `src/visuals/resolver.py` transitively loaded `src.scriptwriter` whenever `src.visuals` was imported; moved inline into `resolve_visuals_for_episode()` so `src.carousels` stays isolated.
- **Breaking Changes**: None.

---

## [Entry 153] - 2027-01-02 (`IG-4`: 9:16 Reels Photo-Required Cover Gate & Lighter Visual Packaging)
- **Feature Added / Modified**:
  - **`src/social_export/models.py` & `src/social_export/__init__.py`**: added `_cover_photo_key()` and `_select_reel_cover_beat()` helpers to identify unique non-card cover photos and detect duplicate/missing cover fallbacks (promoting a unique later story photo when the opener is a card or duplicates an earlier Reel cover).
  - **`src/social_export/cli.py`**: added `require_photo_cover: bool = True` (CLI override `--allow-card-covers`) to `export_episode_social()`. Pre-seeds `reserved_cover_keys` from existing `social_export.json` on partial/separate runs (excluding stories being re-exported), reserves unique Reel covers serially before spawning worker threads (race-free), logs `[WARN]` and skips text-only or duplicate-photo IG Reels.
  - **`src/social_export/shorts.py`**: added `cover_visual_override: Optional[VisualAsset] = None` to `export_story_short()` to promote a unique verified story photo onto the Reel's opening frame without mutating the parent episode script/manifest (clearing `card=None` and populating `stock_query` for `ScriptBeat` validation).
  - **`src/visuals/resolver.py`**: blocked Step 3 cross-story photo reuse specifically on `9x16` story openers (`aspect == "9x16"`) so unrelated portrait Reels never share generic stock openers while preserving `16x9` strict same-query reuse for `F43`.
  - **`src/assembler/overlays.py` & `src/cards.py`**: replaced the heavy bordered `NAFO` badge rectangle on `mews_9x16` lower-thirds with the flat `_draw_brand_badge()` wordmark, removed the outer 2px border on `_draw_english_caption_strip()` (keeping a crisp 5px accent bar), and switched `_render_headline_or_quote_card()` from loud Cobalt `#1A3FD4` (`accent_secondary`) to Deep Navy `#0C1747` (`bg_stat`).
  - Added regression test `test_ig4_reel_cover_gate_skips_cards_promotes_and_dedups` ([`tests/test_social_export.py`](tests/test_social_export.py)) and updated `mews_9x16` headline-card backdrop assertion in [`tests/test_cards_and_qa.py`](tests/test_cards_and_qa.py).
  - Checked off **`IG-4`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 138]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/social_export/models.py`, `src/social_export/cli.py`, `src/social_export/shorts.py`, `src/social_export/__init__.py`, `src/visuals/resolver.py`, `src/assembler/overlays.py`, `src/cards.py`, `tests/test_social_export.py`, `tests/test_cards_and_qa.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Additive optional `require_photo_cover=True` parameter and `--allow-card-covers` CLI flag on `python -m src.social_export`; no JSON manifest schema changes.
- **Bugs Fixed**:
  - IG Reels previously exported solid bright-blue text-only fallback cards and allowed cross-story duplicate stock photo covers within the same day's batch; caught and fixed Pydantic validation during photo promotion (`card=None` + `stock_query` required when upgrading a `headline_card` beat to `stock_photo`).
- **Breaking Changes**: None (opt-out available via `--allow-card-covers` / `require_photo_cover=False`).

---

## [Entry 152] - 2027-01-02 (`IG-3`: Shareability Ranking Boost for Verified Stories)
- **Feature Added / Modified**:
  - **`src/config_loader.py` & `config/sources.yaml`**: added `ShareabilityBucket` and `RankingConfig` (attached to `SourcesConfig.ranking` with `default_factory=RankingConfig`) and populated four declarative, capped (`max_shareability_boost: 4.0`) signal buckets in `config/sources.yaml` (`safety_weather_rescue` `2.0`, `wallet_jobs_exams` `1.5`, `civic_accountability` `1.25`, `visual_action` `0.75`) without altering `blocked_keywords` or trend filters.
  - **`src/gather/clustering.py` & `src/gather/__init__.py`**: added cached regex word-boundary matcher (`_compile_shareability_pattern`) and `compute_shareability_score()` (counting each bucket at most once per story across `title + summary[:300]`, zero extra API calls), wired into `cluster_and_rank_stories()`'s `_rank_key` (both initial and post-event-grouping sorts; returns `0.0` when `cfg is None` for backwards compatibility).
  - **`src/scriptwriter/prompts.py`**: tightened Rule #3 in `build_scriptwriter_prompt()` to guide opening hooks toward concrete human/safety/wallet/civic stakes or vivid verified facts (avoiding dry jargon or clickbait).
  - Added regression test `test_ig3_shareability_ranking_boosts_high_stakes_stories_without_stuffing` ([`tests/test_gather.py`](tests/test_gather.py)) covering real `config/sources.yaml` loading, word-boundary safety (`syntax`/`taxi`), per-bucket anti-stuffing cap, safety/wallet ordering over dry notices, and corroborated Tier-1 protection vs. capped Tier-3.
  - Checked off **`IG-3`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) and archived `[Entry 137]` verbatim to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/config_loader.py`, `config/sources.yaml`, `src/gather/clustering.py`, `src/gather/__init__.py`, `src/scriptwriter/prompts.py`, `tests/test_gather.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Additive optional `ranking` block on `SourcesConfig` (`config/sources.yaml`); `StoryItem` and `stories.json` schemas unchanged.
- **Bugs Fixed**:
  - Dry bureaucratic notices of equal tier/age could tie or outrank urgent public-safety, weather/rescue, or direct wallet/exam stories; deterministic capped shareability scoring now surfaces higher-impact verified stories while preserving 24h cutoff, tier-1 trust, and zero celebrity/gossip filtering.
- **Breaking Changes**: None.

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






































