# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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
  - Archived the oldest `[Entry 45]` (Instagram review) to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals.py`, `src/visual_qa.py`, `tests/test_visuals.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: Fixed `2026-12-26` production contact-sheet catches where `beat_65` (`electronic voting machine close up`) matched a mallard duck via `"close up"` and `beat_66` (`indian city municipal building`) matched a yellow street-sweeper broom via `"municipal"` when Vision QA fell back to heuristics silently; both now fail closed to `local_card`.
- **Breaking Changes**: None.

---

## [Entry 59] - 2026-12-26 (Fix Missing Pillow Dependency in Instagram Publisher GitHub Action)
- **Feature Added / Modified**:
  - Added `pillow` to the `pip install` step in [`.github/workflows/social_publish.yml`](.github/workflows/social_publish.yml) (`src.meta_uploader` imports `src.config_loader` -> `src.theme` -> `PIL` at module load time).
  - Added regression test `test_social_publish_workflow_installs_pillow` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Archived the oldest `[Entry 45]` (Meta Graph API Scheduler) to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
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
