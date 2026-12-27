# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 75] - 2026-12-27 (Fix Critical Review Bugs #1–#4: Dedup Eligibility, Upload CLI, TTS Cache, Beat Pacing)
- **Feature Added / Modified**:
  - **#1 Cross-day dedup eligibility & same-URL updates** ([`src/gather.py`](src/gather.py)): Filtered `load_recent_published_stories` to `AND status = 'published'` so unuploaded `selected`/`approved` rows (all 24 existing rows in `logs/run_logs.db`) never suppress coverage; updated `apply_cross_day_dedup` so same-URL articles whose title gains a new update marker (e.g., `verdict`, `arrested`) survive with `is_update=True` even without a new numeric figure.
  - **#2 Explicit upload CLI guard** ([`src/pipeline.py`](src/pipeline.py)): `run_pipeline` now raises `ValueError` before creating dirs or run rows if `--schedule-upload`, `--publish-at`, or `--dry-run` are supplied when `target != "upload"`, preventing silent no-ops.
  - **#3 Versioned TTS cache identity** ([`src/tts.py`](src/tts.py)): Added `_TTS_CACHE_VERSION = 2` and included `style_prompt`, `is_custom_voice_id`, and `model_chain` in `_beat_tts_fingerprint` so style/model changes invalidate stale WAVs cleanly instead of mixing styles in one episode.
  - **#4 Single source of truth for beat pacing** ([`src/scriptwriter.py`](src/scriptwriter.py), [`src/qa.py`](src/qa.py)): Added `_beat_pacing_guide(cfg)` deriving word guidance (`10-18 words (~3-5.5s spoken)` at measured `~3.25 wps` / `195-198 wpm`) from `config/channel.yaml` (`beat_min_sec`/`beat_max_sec`), replacing hardcoded `18-26 words` in prompt, batch prompt, expansion prompt, and schema description; updated `check_duration_sanity` to warn above `cfg.channel.video.beat_max_sec` instead of `15.0s`.
  - Updated stale `"maroon context cards"` wording to `"cobalt branded headline & context cards"` in [`README.md`](README.md) and marked Findings #1–#4 fixed in [`docs/CRITICAL_REVIEW.md`](docs/CRITICAL_REVIEW.md).
  - Added/updated regression tests in [`tests/test_gather.py`](tests/test_gather.py), [`tests/test_pipeline.py`](tests/test_pipeline.py), [`tests/test_tts.py`](tests/test_tts.py), [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py), and [`tests/test_qa.py`](tests/test_qa.py) (`42 passed, 10 warnings`, `flake8` & `black --check` clean).
  - Archived `[Entry 60]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py`, `src/pipeline.py`, `src/tts.py`, `src/scriptwriter.py`, `src/qa.py`, `tests/test_gather.py`, `tests/test_pipeline.py`, `tests/test_tts.py`, `tests/test_scriptwriter.py`, `tests/test_qa.py`, `README.md`, `docs/CRITICAL_REVIEW.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `audio/tts_cache.json` entries now carry `cache_version: 2` and hash synthesis settings (invalidating legacy v1 entries on next TTS run); `run_pipeline` rejects upload-only options unless `target == "upload"`; `qa.py` warns when beats exceed `video.beat_max_sec`.
- **Bugs Fixed**: Prevented unuploaded `selected`/`approved` DB rows from suppressing future episodes; fixed dropped same-URL status updates without new numbers; eliminated silent no-op upload CLI flags; prevented mixed-style TTS audio from stale cache reuse; aligned production beat pacing (`2026-12-27` had 48/70 beats > `5.5s` with 0 QA warnings).
- **Breaking Changes**: CLI invocations passing `--schedule-upload`, `--publish-at`, or `--dry-run` with stages other than `upload` now raise `ValueError`.

---

## [Entry 74] - 2026-12-27 (Document Critical Production Review Findings)
- **Feature Added / Modified**:
  - Added [`docs/CRITICAL_REVIEW.md`](docs/CRITICAL_REVIEW.md) with prioritized findings and acceptance criteria for cross-day deduplication, upload CLI semantics, TTS cache invalidation, beat pacing, recovery state, and measured efficiency work.
  - Added the review document to the [`docs/README.md`](docs/README.md) index.
- **Files Affected**: `docs/CRITICAL_REVIEW.md`, `docs/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None.
- **Bugs Fixed**: None; this entry records review findings for future implementation.
- **Breaking Changes**: None.

---

## [Entry 73] - 2026-12-27 (Cross-Day Story Dedup & Tightened Trends Filtering — Tasks 8.1 & 8.2)
- **Feature Added / Modified**:
  - **Task 8.1**: Added `StoryItem.is_update: bool = False` in [`src/schemas.py`](src/schemas.py), `cross_day_dedup_enabled: true` / `cross_day_dedup_days: 5` in [`config/sources.yaml`](config/sources.yaml) and `SourceFiltering` ([`src/config_loader.py`](src/config_loader.py)), plus `load_recent_published_stories` and `apply_cross_day_dedup` in [`src/gather.py`](src/gather.py) to skip unchanged repeats from `logs/run_logs.db` `published_stories` (`episode_date < target_date`, avoiding self-dedup on same-day reruns) while keeping follow-ups with new numbers/status markers flagged `is_update=True`.
  - Updated [`src/uploader.py`](src/uploader.py) to mark `published_stories` rows `status='published'` with `youtube_video_id` after a successful (non-dry-run) upload (wrapped in a safe warning fallback so local SQLite errors never hide an uploaded video). Guarded `ON CONFLICT` in [`src/run_log.py`](src/run_log.py) so later default re-registration cannot downgrade `status='published'` back to `'approved'`.
  - **Task 8.2**: Added `require_latin_script: true`, trend-specific `blocked_keywords` (`dream11`, `fantasy cricket`, `playing xi`, `match prediction`, `happybirthday`, `happy birthday`, etc.), and `blocked_domains` (`panchjanya.com`, `organiser.org`, `khelnow.com`, `dream11.com`, etc.) in [`config/sources.yaml`](config/sources.yaml) / `TrendsConfig` ([`src/config_loader.py`](src/config_loader.py)). Added `_is_mostly_non_latin` and `_is_blocked_domain` (checking both URL host and Google News `source_name` for `news.google.com` redirect links) in [`src/gather.py`](src/gather.py).
  - Added regression tests in [`tests/test_gather.py`](tests/test_gather.py), [`tests/test_uploader.py`](tests/test_uploader.py), and [`tests/test_run_log.py`](tests/test_run_log.py) (`31 passed`, `flake8` & `black --check` clean); smoke-tested against `output/2026-12-27/stories.raw.json` + `logs/run_logs.db`.
  - Archived `[Entry 58]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/sources.yaml`, `src/config_loader.py`, `src/schemas.py`, `src/gather.py`, `src/uploader.py`, `src/run_log.py`, `tests/test_gather.py`, `tests/test_uploader.py`, `tests/test_run_log.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `StoryItem` adds optional `is_update: bool = False`; `SourceFiltering` adds `cross_day_dedup_enabled` / `cross_day_dedup_days`; `TrendsConfig` adds `require_latin_script`, `blocked_keywords`, and `blocked_domains`.
- **Bugs Fixed**: Blocked Devanagari trend/opinion items (`Panchjanya`), `news.google.com` fantasy-sports predictions (`Khel Now` / `Dream11`), and celebrity birthday hashtag false-positive matches (`#HappyBirthdaySalmanKhan` splitting onto `"happy"` + `"birthday"` inside unrelated business stories); prevented `register_episode_stories` from downgrading `published` rows back to `approved`.
- **Breaking Changes**: None.

---

## [Entry 72] - 2026-12-27 (Add `published_stories` Table in `run_logs.db`, CLI & Future Backlog Tasks)
- **Feature Added / Modified**:
  - Added `published_stories` table (+ indexes on `episode_date`, `url`, `status`) in [`src/run_log.py`](src/run_log.py) (`logs/run_logs.db`) to store per-episode published news metadata (`url`, `title`, `source_name`, `category`, `published_at`, `summary_hash`, `key_numbers_json`, `status`, `is_update`, `youtube_video_id`).
  - Added `upsert_published_story`, `register_episode_stories` (auto-called from `register_episode_media` when `script.json` exists), `list_published_stories`, and CLI subcommand `python -m src.run_log stories [--date YYYY-MM-DD] [--days N]`.
  - Added regression test `test_published_stories_recording_and_cli` in [`tests/test_run_log.py`](tests/test_run_log.py) (`5 passed`, `flake8` & `black --check` clean).
  - Backfilled existing episode workspaces (`2026-12-26`, `2026-12-27`) into `published_stories`, marked 9 mislabeled rows `visual_ok=0` in `assets/stock/catalog.db`, and queued **Phase 8** follow-up engineering tasks in [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Archived `[Entry 57]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved; changelog entries track code/schema/structure changes only, never episode news content).
- **Files Affected**: `src/run_log.py`, `tests/test_run_log.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `GUIDE.md`, `AGENTS.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `logs/run_logs.db` adds `published_stories` table (4 normalized tables total); `src/run_log.py` CLI adds `stories` subcommand.
- **Bugs Fixed**: None (data-hygiene/tracking capability added; pipeline-level trends filtering, auto-`english_text`, Hinglish retry, cross-day dedup filtering, and stat-vs-narration QA checks logged in Phase 8 of `docs/ROADMAP.md`).
- **Breaking Changes**: None.

---

## [Entry 71] - 2026-12-27 (Cloudflare Worker R2 Smart Due-Item Check)
- **Feature Added / Modified**:
  - Updated [`infra/cf_cron_worker/worker.js`](infra/cf_cron_worker/worker.js), [`wrangler.toml`](infra/cf_cron_worker/wrangler.toml), and [`README.md`](infra/cf_cron_worker/README.md) so the Worker checks `queues/social_queue.json` via R2 binding `QUEUE_BUCKET` (or optional `QUEUE_PUBLIC_URL` fallback) before calling GitHub Actions.
  - When `0` items are `queued` and due (`scheduled_at_utc <= now`), the Worker skips the `workflow_dispatch` call completely (`0` idle GitHub Actions minutes burned overnight or after the queue finishes); if neither binding nor URL is configured, it falls back to dispatching unconditionally.
  - Verified JavaScript syntax with `node --check infra/cf_cron_worker/worker.js` (`JS syntax OK`).
  - Archived `[Entry 56]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `infra/cf_cron_worker/worker.js`, `infra/cf_cron_worker/wrangler.toml`, `infra/cf_cron_worker/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (Worker skips empty/future ticks when `QUEUE_BUCKET` R2 binding is attached in Cloudflare Dashboard).
- **Bugs Fixed**: Avoided burning idle GitHub Actions minutes on private repos when no Instagram items are due.
- **Breaking Changes**: None.

---

## [Entry 70] - 2026-12-27 (Cloudflare Worker Cron Trigger for Instagram `publish-due`)
- **Feature Added / Modified**:
  - Added zero-dependency Cloudflare Worker cron trigger under [`infra/cf_cron_worker/`](infra/cf_cron_worker/) (`worker.js`, `wrangler.toml`, `README.md`) to fire every 15 minutes (`*/15 * * * *`) and dispatch `.github/workflows/social_publish.yml` via the GitHub Actions `workflow_dispatch` API, bypassing GitHub's unreliable `schedule` cron.
  - Uses minimal-scope fine-grained PAT secret `GITHUB_DISPATCH_TOKEN` (`Actions: Read and write` on `Shubham496/NAFO` only); `/fetch` returns only `{ ok: true, service: "nafo-ig-cron-trigger" }` with no public trigger endpoint or secrets exposed.
  - Archived `[Entry 55]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `infra/cf_cron_worker/worker.js`, `infra/cf_cron_worker/wrangler.toml`, `infra/cf_cron_worker/README.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (deployment helper added; existing `social_publish.yml` unchanged until Worker is verified live).
- **Bugs Fixed**: Addresses dropped/delayed GitHub Actions `*/15` scheduled runs that left Instagram Reels/Carousels overdue while Facebook native scheduling posted on time.
- **Breaking Changes**: None.

---

## [Entry 69] - 2026-12-27 (Meta Queue Per-Item Save Durability & `--max-per-run` Cap)
- **Feature Added / Modified**:
  - Updated `publish_due_items` in [`src/meta_uploader.py`](src/meta_uploader.py) to persist the Cloudflare R2 queue (`r2.save_queue`) immediately after **each** item publishes or fails instead of only once at the end of the batch, so a runner timeout or mid-batch crash never causes already-published Instagram Reels/Carousels to be re-published.
  - Added optional `max_per_run: Optional[int] = None` parameter and `--max-per-run` CLI flag to `publish-due` for paced catch-up runs when recovering from delayed cron triggers.
  - Added `test_publish_due_items_saves_per_item_and_respects_max_per_run` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) (`8 passed`, `flake8` & `black --check` clean).
  - Archived `[Entry 54]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader.py`, `tests/test_meta_uploader.py`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Optional `--max-per-run` CLI flag added to `python -m src.meta_uploader publish-due` (default unlimited).
- **Bugs Fixed**: Prevented potential duplicate Instagram posts when a multi-item `publish-due` batch times out or crashes mid-run before persisting queue state.
- **Breaking Changes**: None.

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

