# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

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
