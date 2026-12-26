# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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
