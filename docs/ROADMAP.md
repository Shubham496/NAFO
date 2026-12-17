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
- [ ] **Task 2.3**: Add interactive/CLI human review gate (`approve_script`) saving human-verified `script.json` before rendering proceeds.

## Phase 3: Expressive TTS Voiceover & Timing (Audio-First Stage)
- [ ] **Task 3.1**: Implement TTS helper in `src/tts.py` using `gemini-3.8-flash-tts` (mandatory `hi_audio_en_text` `Puck` default, 3-tier fallback, `single_batch` + DP silence splitting, optional `GEMINI_TTS_VOICE_ID`, strict HTTP timeouts, and `429` fail-fast).
- [ ] **Task 3.2**: Generate per-beat/per-story WAV audio files, measure exact durations + speech envelopes via `wave` / `ffmpeg`, and write timing metadata into `manifest.json` + tests.

## Phase 4: Copyright-Safe Visuals, Stock Catalog & Branded Templates
- [x] **Task 4.0**: Implement `src/stock_catalog.py` (SQLite + FTS5 searchable library `assets/stock/catalog.db`, category folders, `<category>__<slug>__<aspect>__<provider>_<id>.ext` nomenclature, LRU reuse) + `assets/templates/briefing_16x9.yaml` + unit tests in `tests/test_stock_catalog.py`.
- [ ] **Task 4.1**: Implement `src/visuals.py` local-first stock image resolver (query `StockCatalog` FTS5 first, then Pixabay / Unsplash / Pexels) enforcing orientation (`9:16` or `16:9`), minimum resolution, caching, and license logging.
- [ ] **Task 4.2**: Add Pillow-based branded card & reusable template renderer (`assets/brand/frames/`, `assets/templates/`, `mews_9x16` + `briefing_16x9` chapter cards, maroon stat cards, timeline/split cards).
- [ ] **Task 4.3**: Add automated visual QA filter (rejecting green-screen mockups, watermarks, cartoons, or off-topic stock photos via heuristics / `gemini-3.5-flash-lite` and marking rejected items in `catalog.db`).

## Phase 5: `ffmpeg`-Native GPU Assembler, Animations & Audio Mix
- [ ] **Task 5.1**: Implement `src/assembler.py` with per-chapter `ffmpeg` segment rendering (C-level `zoompan`/`crop` Ken Burns, `xfade` transitions, slide-in overlays, animated stat counters, `h264_amf` GPU encoding) + fast `-c copy` concat for 10–15 min targets.
- [ ] **Task 5.2**: Add audio mixer (background music bed ducked `-22 dB` under speech + `-14 LUFS` `loudnorm`) and `.srt` export.
- [ ] **Task 5.3**: Implement `src/thumbnail.py` generating `1280x720` high-contrast episode thumbnails.

## Phase 6: Orchestrator, QA Gate & Scheduled Upload
- [ ] **Task 6.1**: Implement `src/pipeline.py` CLI supporting single-stage runs (`gather`, `script`, `tts`, `visuals`, `render`) and full daily runs (`--date YYYY-MM-DD`).
- [ ] **Task 6.2**: Add automated pre-publish QA checks (stream integrity, loudness range, duration sanity, missing source citations).
- [ ] **Task 6.3**: *(Optional)* Add YouTube Data API v3 draft/scheduled uploader (`status: private`, `publishAt: 19:00`) + `/schedule` 6:00 PM automation setup.
