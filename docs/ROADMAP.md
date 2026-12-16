# TubeProject — Phased Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

---

## Phase 0: Environment, Config & Core Schemas
- [x] **Task 0.1**: Initialize Python `.venv`, install `requirements.txt` & `requirements-dev.txt`, verify `imageio-ffmpeg` (`ffmpeg 9.0.2`) and `.env` loading.
- [x] **Task 0.2**: Implement `src/config_loader.py` with Pydantic/dataclass validation for `.env`, `config/channel.yaml`, `config/sources.yaml`, and `config/pronunciation.json`.
- [x] **Task 0.3**: Define core typed data models (`StoryItem`, `ScriptBeat`, `EpisodeScript`, `VisualAsset`, `EpisodeManifest`) and unit tests in `tests/test_config_and_schemas.py`.

## Phase 1: News Gatherer & Deduplication (6:00 – 6:05 PM Stage)
- [ ] **Task 1.1**: Implement RSS & news feed fetcher in `src/gather.py` with strict **last-24-hours** timestamp filtering (timezone-aware).
- [ ] **Task 1.2**: Add story clustering/deduplication across sources, keyword/source-tier ranking, and output `output/YYYY-MM-DD/stories.json` with tests.

## Phase 2: Fact-Grounded Scriptwriter & Human Review Gate (6:05 – 6:15 PM Stage)
- [ ] **Task 2.1**: Implement `src/scriptwriter.py` using `google-genai` (`gemini-3.5-flash-lite` structured JSON schema) to generate beat-by-beat scripts strictly grounded in `stories.json` with source URLs per beat.
- [ ] **Task 2.2**: Add pronunciation normalizer (`config/pronunciation.json`) and generate `metadata.json` (title, description with source credits, hashtags/keywords, CTA) + unit tests.
- [ ] **Task 2.3**: Add interactive/CLI human review gate (`approve_script`) saving human-verified `script.json` before rendering proceeds.

## Phase 3: Expressive TTS Voiceover & Timing (Audio-First Stage)
- [ ] **Task 3.1**: Implement TTS helper in `src/tts.py` using `gemini-3.8-flash-tts` supporting `en_audio_en_text` (`Kore`), `hi_audio_en_text` (`Puck` Hindi audio + English visuals), optional `GEMINI_TTS_VOICE_ID`, strict HTTP timeouts, and `429` retry-with-backoff.
- [ ] **Task 3.2**: Generate per-beat/per-story WAV audio files, measure exact durations + speech envelopes via `wave` / `ffmpeg`, and write timing metadata into `manifest.json` + tests.

## Phase 4: Copyright-Safe Visuals & Branded Cards
- [ ] **Task 4.1**: Implement `src/visuals.py` stock image fetcher (Pixabay / Unsplash / Pexels) enforcing orientation (`9:16` or `16:9`), minimum resolution, caching, and license logging.
- [ ] **Task 4.2**: Add Pillow-based branded card & template renderer (`mews_9x16` 70/30 black lower-third, `[BRAND]` badge, white-strip headlines, maroon yellow-italic emphasis cards, bottom gradient bar).
- [ ] **Task 4.3**: Add automated visual QA filter (rejecting green-screen mockups, watermarks, or off-topic stock photos via `gemini-3.5-flash-lite` / heuristics before render).

## Phase 5: Frame-Piped `ffmpeg` Assembler, Karaoke Captions & Audio Mix
- [ ] **Task 5.1**: Implement `src/assembler.py` piping Pillow Ken Burns frames + magenta-pill word-by-word karaoke captions directly into `ffmpeg` locked to exact WAV durations.
- [ ] **Task 5.2**: Add audio mixer (background music bed ducked `-22 dB` under speech + `-14 LUFS` `loudnorm`) and `.srt` export.
- [ ] **Task 5.3**: Implement `src/thumbnail.py` generating `1280x720` high-contrast episode thumbnails.

## Phase 6: Orchestrator, QA Gate & Scheduled Upload
- [ ] **Task 6.1**: Implement `src/pipeline.py` CLI supporting single-stage runs (`gather`, `script`, `tts`, `visuals`, `render`) and full daily runs (`--date YYYY-MM-DD`).
- [ ] **Task 6.2**: Add automated pre-publish QA checks (stream integrity, loudness range, duration sanity, missing source citations).
- [ ] **Task 6.3**: *(Optional)* Add YouTube Data API v3 draft/scheduled uploader (`status: private`, `publishAt: 19:00`) + `/schedule` 6:00 PM automation setup.
