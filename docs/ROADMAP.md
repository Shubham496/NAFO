# TubeProject — Phased Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

---

## Phase 0: Environment, Config & Core Schemas
- [x] **Task 0.1**: Initialize Python `.venv`, install `requirements.txt` & `requirements-dev.txt`, verify `imageio-ffmpeg` (`ffmpeg 9.0.2`) and `.env` loading.
- [x] **Task 0.2**: Implement `src/config_loader.py` with Pydantic/dataclass validation for `.env`, `config/channel.yaml`, `config/sources.yaml`, and `config/pronunciation.json`.
- [x] **Task 0.3**: Define core typed data models (`StoryItem`, `ScriptBeat`, `EpisodeScript`, `VisualAsset`, `EpisodeManifest`) and unit tests in `tests/test_config_and_schemas.py`.

## Phase 1: News Gatherer & Deduplication (6:00 – 6:05 PM Stage)
- [x] **Task 1.1**: Implement RSS & news feed fetcher in `src/gather.py` with strict **last-24-hours** timestamp filtering (timezone-aware).
- [x] **Task 1.2**: Add story clustering/deduplication across sources, keyword/source-tier ranking, and output `output/YYYY-MM-DD/stories.json` with tests.

## Phase 2: Fact-Grounded Scriptwriter & Human Review Gate (6:05 – 6:15 PM Stage)
- [x] **Task 2.1**: Implement `src/scriptwriter.py` using `google-genai` (`gemini-3.5-flash-lite` structured JSON schema) to generate beat-by-beat scripts strictly grounded in `stories.json` with source URLs per beat.
- [x] **Task 2.2**: Add pronunciation normalizer (`config/pronunciation.json`) and generate `metadata.json` (title, description with source credits, hashtags/keywords, CTA) + unit tests.
- [x] **Task 2.3**: Add interactive/CLI human review gate (`approve_script`) saving human-verified `script.json` before rendering proceeds.

## Phase 3: Expressive TTS Voiceover & Timing (Audio-First Stage)
- [x] **Task 3.1**: Implement TTS helper in `src/tts.py` using `gemini-3.8-flash-tts` (mandatory `hi_audio_en_text` `Puck` default, 3-tier fallback, `single_batch` + DP silence splitting, optional `GEMINI_TTS_VOICE_ID`, strict HTTP timeouts, and `429` fail-fast).
- [x] **Task 3.2**: Generate per-beat/per-story WAV audio files, measure exact durations + speech envelopes via `wave` / `ffmpeg`, and write timing metadata into `manifest.json` + tests.

## Phase 4: Copyright-Safe Visuals, Stock Catalog & Branded Templates
- [x] **Task 4.0**: Implement `src/stock_catalog.py` (SQLite + FTS5 searchable library `assets/stock/catalog.db`, category folders, `<category>__<slug>__<aspect>__<provider>_<id>.ext` nomenclature, LRU reuse) + `assets/templates/briefing_16x9.yaml` + unit tests in `tests/test_stock_catalog.py`.
- [x] **Task 4.1**: Implement `src/visuals.py` local-first stock image resolver (query `StockCatalog` FTS5 first, then Pixabay / Unsplash / Pexels) enforcing orientation (`9:16` or `16:9`), minimum resolution, caching, and license logging.
- [x] **Task 4.2**: Add Pillow-based branded card & reusable template renderer (`assets/brand/frames/`, `assets/templates/`, `mews_9x16` + `briefing_16x9` chapter cards, maroon stat cards, timeline/split cards).
- [x] **Task 4.3**: Add automated visual QA filter (rejecting green-screen mockups, watermarks, cartoons, or off-topic stock photos via heuristics / `gemini-3.5-flash-lite` and marking rejected items in `catalog.db`).

## Phase 5: `ffmpeg`-Native GPU Assembler, Animations & Audio Mix
- [x] **Task 5.1**: Implement `src/assembler.py` with per-chapter `ffmpeg` segment rendering (C-level `zoompan`/`crop` Ken Burns, `xfade` transitions, slide-in overlays, animated stat counters, `h264_amf` GPU encoding) + fast `-c copy` concat for 10–15 min targets.
- [x] **Task 5.2**: Add audio mixer (background music bed ducked `-22 dB` under speech + `-14 LUFS` `loudnorm`) and `.srt` export.
- [x] **Task 5.3**: Implement `src/thumbnail.py` generating `1280x720` high-contrast episode thumbnails.

## Phase 6: Orchestrator, QA Gate & Scheduled Upload
- [x] **Task 6.1**: Implement `src/pipeline.py` CLI supporting single-stage runs (`gather`, `script`, `tts`, `visuals`, `render`) and full daily runs (`--date YYYY-MM-DD`).
- [x] **Task 6.2**: Add automated pre-publish QA checks (stream integrity, loudness range, duration sanity, missing source citations).
- [x] **Task 6.3**: *(Optional)* Add YouTube Data API v3 draft/scheduled uploader (`status: private`, `publishAt: 19:00`) + `/schedule` 6:00 PM automation setup.

---

## Structure Fixes & Hinglish Audio Migration (see `docs/tasks/TASK_structure_and_hinglish_fixes.md`)

### Phase A: Documentation Consistency
- [x] **T-A1**: Reconcile project status across docs so `docs/ROADMAP.md` is the single status source and test/file counts match reality.
- [x] **T-A2**: Consolidate invariants into `AGENTS.md` and rename `agent.md` -> `docs/CURRENT_STATE.md` with updated links.
- [x] **T-A3**: Document the real Stage 3 contract (`timings.json`, `narration_full.wav`, per-story synthesis + DP silence split) in `docs/architecture.md` *(do after T-C1)*.

### Phase B: Hinglish Language Mode
- [x] **T-B1**: Add `hinglish_audio_en_text` default in `config/channel.yaml`, `src/config_loader.py`, `src/schemas.py`, and `AGENTS.md`, keeping `hi_audio_en_text` as a deprecated alias with warning.
- [x] **T-B2**: Update `src/scriptwriter.py` to generate Roman-script Hinglish narration + `caption_text` with English on-screen fields and Hinglish validation tests.
- [x] **T-B3**: Extend `config/pronunciation.json` (`exact_replacements`) for Hinglish acronyms, units, and tech terms.
- [x] **T-B4**: Add Hinglish news-anchor TTS style prompt in `src/tts.py` (uses `speech_metadata.style` on Gemini 3.8; optional live `sample16_hinglish.wav` pending owner quota approval).
- [x] **T-B5**: Audit and remove or justify the Devanagari/headless-Edge rendering dependency.

### Phase C: Schema & Artifact Contract Fixes
- [x] **T-C1**: Separate Stage 3 (`audio/timings.json`) and Stage 4 (`visuals/visuals.json`) outputs and merge them in Stage 5 (`manifest.json`), with legacy read-compat.
- [x] **T-C2**: Split polymorphic `visual_query` into explicit `stock_query` and `card` fields (Pydantic discriminated union + legacy loader).
- [x] **T-C3**: Add `caption_text`, `on_screen_headline`, `schema_version=2`, document `metadata.json`, and clarify `voice_id` / `voice_style_prompt`.
- [x] **T-C4**: Update `docs/architecture.md` schemas and flow diagram after C1–C3.

### Phase D: Caption Sync
- [ ] **T-D1**: Implement `faster-whisper` word-timestamp alignment (with proportional speech-window fallback) for Hinglish karaoke captions.

### Phase E: Config & Test Infrastructure
- [x] **T-E1**: Move model names into config (`config/channel.yaml` or `config/models.yaml`) and replace hardcoded strings.
- [ ] **T-E2**: Add committed `tests/fixtures/` (<200 KB) and switch `test_assembler.py`, `test_qa.py`, and `test_pipeline.py` to use them.

### Phase F: Operations
- [x] **T-F1**: Define and implement quota-exhaustion failure policy and `--resume-from` in `src/pipeline.py` + runbook.
- [x] **T-F2**: Write and use `output/YYYY-MM-DD/run.json` stage state in `src/pipeline.py`.
- [ ] **T-F3**: Add `pipeline.py cleanup --keep-days N` (dry-run by default, never deletes `output/samples/`).

### Phase G: Optional Layout Refactor
- [x] **T-G1**: Group Stage 4 resolver into `src/visuals/` package (`relevance.py`, `providers.py`, `resolver.py`, `__init__.py`, `__main__.py`) with backwards-compatible re-exports *(completed alongside **Task 9.3**; `cards.py`, `visual_qa.py`, and `stock_catalog.py` stay standalone unless owner requests moving them)*.

---

## Phase 7: Trends, Audio Reuse & Per-Story Social Formats
- [x] **Task 7.1**: Add per-beat TTS audio fingerprint caching (`audio/tts_cache.json`) in `src/tts.py` and `--reuse-script` / `--force-tts` flags in `src/pipeline.py` so video regenerations reuse existing `Puck` WAVs unless script narration/voice changed.
- [x] **Task 7.2**: Fetch public Indian trending topics (Google Trends India RSS + trend feeds) in `src/gather.py` / `config/sources.yaml`, silently filter celebrity/gossip keywords, and boost matching fact-grounded stories.
- [x] **Task 7.3**: Add per-story `mews_9x16` (`1080x1920`, `<= 60s`) Reels/Shorts exporter in `src/social_export.py` + `src/pipeline.py` reusing existing beat WAVs and visuals.
- [x] **Task 7.4**: Add per-story `1080x1350` (4:5) Instagram carousel PNG generator (cover headline + stat/context + source slides) in `src/social_export.py` + `src/pipeline.py`.

---

## Phase 8: Cross-Day Story Dedup & Production Quality Hardening
- [x] **Task 8.1**: Wire `src/gather.py` to query `published_stories` (`logs/run_logs.db`) over the past 3–7 days — skip unchanged repeats (same URL or high headline similarity with no new numbers/status), while allowing genuine follow-up updates tagged `is_update: true`. Also update `src/uploader.py` / `src/pipeline.py` to mark rows `status='published'` with `youtube_video_id` after upload.
- [x] **Task 8.2**: Tighten Google News trends filtering in `config/sources.yaml` / `src/gather.py` (block fantasy-sports predictions, non-English/Hindi-only opinion feeds, and non-news domains) so tier-1 news stories are not displaced.
- [x] **Task 8.3**: Generate optional `english_text` directly in `src/scriptwriter.py` (eliminating separate post-hoc backfill) and add bounded single-beat retry when `validate_hinglish_narration` rejects an English hook or stray Devanagari fragment.
- [ ] **Task 8.4**: Prefer photo-backed beats (or verified same-story photo reuse) over plain text-only `local_card`/`headline_card`/`quote_card` fallbacks in `src/visuals.py` / `src/scriptwriter.py`, keeping full-screen graphics for hero `stat_card` callouts and the outro card.
- [x] **Task 8.5**: Add an automated numeric consistency check in `src/qa.py` that warns whenever a `stat_card` value disagrees with numbers in its beat's `narration`/`english_text`.
- [ ] **Task 8.6**: Fix contact-sheet helper timestamping (accumulate `gap_between_beats_sec` and `gap_between_stories_sec` from `config/channel.yaml` or persist `start_sec` per beat in `manifest.json`).

---

## Phase 9: Concurrency, Modularity & Pacing Decisions *(work on branch `dev`, one small slice per turn)*
- [x] **Task 9.1**: Overlap Stage 3 (`tts`) and Stage 4 (`visuals`) concurrently in `src/pipeline.py` using `ThreadPoolExecutor(max_workers=2)` with main-thread-only `RunLogDB` logging and deterministic `("tts", "visuals")` ordering (commit `a9ad77e`; saves ~`93s` avg, up to `230s`).
- [x] **Task 9.2**: Parallelize RSS/full-text HTTP fetches in `src/gather.py` with bounded `ThreadPoolExecutor(4–6)`, returning raw results to the main thread and preserving timeouts, source attribution, 24-hour cutoff, and deterministic ranking *(mirrors [`TASK_efficiency.md`](tasks/TASK_efficiency.md) **E2**; expected `35s` → `~5–8s`)*.
- [ ] **Task 9.3**: Touch-to-split remaining `>1,000`-line modules one per slice under `AGENTS.md` Rule 23 (`src/assembler.py` completed in commit `3935040`, `src/visuals.py` completed into `src/visuals/`: `relevance.py`, `providers.py`, `resolver.py`): remaining `src/run_log.py` (`1,372`), `src/theme.py` (`1,283`), `src/scriptwriter.py` (`~1,330`), `src/tts.py` (`1,083`), `src/pipeline.py` (`~1,100`).
- [ ] **Task 9.4**: Add bounded HTTP concurrency (`3–4` workers) for stock searches/downloads in `src/visuals/`, keeping all `catalog.db` SQLite writes strictly on the main thread *(do after **Task 9.3** / **T-G1**)*.
- [ ] **Task 9.5**: Owner decision on `max_beats_per_story` in `config/channel.yaml` (e.g., raise to `8–9` so `10–18 word` beats at measured `~3.25–3.30 wps` still hit `8–10 min` runtime while staying under `beat_max_sec: 5.5s`).
- [ ] **Task 9.6**: Overlap `qa` with `social` (when both are enabled) and benchmark `2` workers for `social` Reels/carousel exports (currently avg `342s`, max `453s`). Keep `script` → approval gate, TTS API calls, SQLite writes, `render` → `qa` → `upload`, and uploads strictly sequential.
