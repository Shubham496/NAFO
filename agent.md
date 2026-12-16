# AI Agent Operating Guide (`agent.md`)

> **Scope & Authority**:
> This document is the concise, project-grounded operating guide for AI coding assistants working on **TubeProject**.
> It complements [`AGENTS.md`](AGENTS.md) (the authoritative governance ruleset) with the current verified codebase state, Windows `.venv` tooling commands, and pipeline patterns discovered during prototyping.
> For the complete directory and file map, read [`GUIDE.md`](GUIDE.md) before scanning folders.

---

## 1. Project Snapshot & Current Build State

**TubeProject** is an automated, human-reviewed daily news video pipeline targeting a **6:00 PM gather -> 7:00 PM scheduled publish** cadence (`Asia/Kolkata`, configurable in [`config/channel.yaml`](config/channel.yaml)).

- **Supported Video Formats**:
  - `mews_9x16` (`1080x1920`, `30 fps`): Top ~65% visual zone (`1080x1240` Ken Burns stock photos + `#2C060E` maroon emphasis cards), active-word magenta-pill (`#D926AA`) karaoke captions, solid black lower-third with `[BRAND]` badge, white highlight-strip headlines, and a red-magenta-purple bottom bar.
  - `briefing_16x9` (`1920x1080`, `30 fps`): Multi-story evening roundup / `@PowerTrain` (2017)-inspired highlights format (intro card -> 3–5 curated non-celebrity stories with black chapter divider cards, slow Ken Burns stock photos, maroon stat callouts, lower-third source bars -> outro, `.srt` captions, and `1280x720` 4-panel collage thumbnail).
- **Mandatory Voice & Language Mode (Hardline Rule)**:
  - `hi_audio_en_text` *(MANDATORY DEFAULT)*: **Hindi narration (`Puck`)** paired with English on-screen headlines, chapter cards, stat cards, and captions. **Never generate English audio** (or fall back to English local TTS) unless the user explicitly asks for English in that prompt.
  - `en_audio_en_text` (`Kore`): Permitted **only** when explicitly requested by the user.
- **Implemented vs. Pending (`docs/ROADMAP.md`)**:
  - **Done (Phase 0, Task 4.0 & Phase 1 Complete)**: `.venv` (Python `3.10.11`, `imageio-ffmpeg` bundling `ffmpeg 9.0.2`), [`pyproject.toml`](pyproject.toml), [`.flake8`](.flake8), [`src/__init__.py`](src/__init__.py), [`src/config_loader.py`](src/config_loader.py), [`src/schemas.py`](src/schemas.py), [`src/stock_catalog.py`](src/stock_catalog.py) (SQLite FTS5 media catalog), [`src/gather.py`](src/gather.py) (24h RSS gatherer, clustering, ranking -> `stories.json`), 21 unit tests (`tests/test_config_loader.py`, `tests/test_config_and_schemas.py`, `tests/test_stock_catalog.py`, `tests/test_gather.py`), 15 sample prototypes in `output/samples/` (including `sample15_10min_hindi_16x9.mp4`), and the verified `output/2026-12-15/final.mp4` live briefing.
  - **Next Pending Slice**: **Task 2.1** (`src/scriptwriter.py` fact-grounded Hindi script + English cards generator via `gemini-3.5-flash-lite` structured JSON), followed by Tasks 2.2–6.3.

---

## 2. Start-of-Session Context Protocol

1. **Read [`GUIDE.md`](GUIDE.md)** to jump directly to exact file paths instead of scanning the repo.
2. **Read only the top 15 entries of [`Changes_logs.md`](Changes_logs.md)**; ignore [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) unless tracing legacy decisions.
3. **Check [`docs/ROADMAP.md`](docs/ROADMAP.md)** (via [`task_new.md`](task_new.md)) and select strictly **1–2 pending `[ ]` subtasks** per turn.
4. **Check Git status** (`git status`) and inspect only the files relevant to your scoped slice before editing.
5. **Consult workspace skills** under `.agents/skills/` when relevant:
   - [`slice-workflow`](.agents/skills/slice-workflow/SKILL.md) — bounded 1–2 subtask coding & changelog discipline
   - [`daily-news-runbook`](.agents/skills/daily-news-runbook/SKILL.md) — 6:00 PM -> 7:00 PM production workflow & QA checks
   - [`safe-visual-sourcing`](.agents/skills/safe-visual-sourcing/SKILL.md) — stock API rules, resolution/orientation filters & branded cards
   - [`tts-and-audio-mixing`](.agents/skills/tts-and-audio-mixing/SKILL.md) — Gemini TTS fallback, pronunciation pass & `-14 LUFS` mixing

---

## 3. Environment, Commands & Quality Gates (Windows PowerShell)

All Python tooling runs inside `.venv/` (do not assume global PATH binaries).

```powershell
# Run full unit test suite (pytest config in pyproject.toml)
.\.venv\Scripts\python.exe -m pytest -v

# Lint and formatting checks (max line length 88, py310)
.\.venv\Scripts\flake8.exe src tests
.\.venv\Scripts\black.exe --check src tests
```

- **Two-tier test gate**: Run targeted `pytest` tests while iterating, then run full `pytest -v`, `flake8`, and `black --check` before completing a slice.
- **Keep edits surgical**: Prefer compact edit blocks (`<50` lines), reuse [`src/config_loader.py`](src/config_loader.py) (`load_config`, `AppConfig`, `EnvSettings`, `ChannelConfig`, `SourcesConfig`, `PronunciationConfig`), and do not refactor working code or change manifest schemas unless requested.

---

## 4. Pipeline Architecture & Verified Patterns

Respect decoupled stage boundaries via JSON artifacts in `output/YYYY-MM-DD/`:

`gather.py` (`stories.json`) -> `scriptwriter.py` (`script.json` + `metadata.json`) -> `tts.py` (`audio/*.wav` + timings) -> `visuals.py` (`visuals/*` + `manifest.json`) -> `assembler.py` (`final.mp4` + `captions.srt`) -> `thumbnail.py` (`thumbnail.png`) + QA/Upload.

Key verified technical constraints from prototype runs:
- **News Filtering (`config/sources.yaml`)**: 5 enabled tier-1 RSS feeds (`The Hindu - National`, `Indian Express - India`, `Economic Times - Tech`, `Livemint - News`, `BBC News - Technology`). Enforce strict **24-hour lookback** (`max_age_hours <= 24`).
- **Scripting (`gemini-3.5-flash-lite`)**: Generate structured JSON beats grounded strictly in that run's `stories.json` with source attribution per beat. Never invent facts, quotes, or numbers.
- **TTS (`src/tts.py` & `config/pronunciation.json`)**:
  - Apply `exact_replacements` from `config/pronunciation.json` before synthesis.
  - Call `models.generate_content` with `httpx.Client(timeout=30.0)` and `HttpRetryOptions(attempts=1)` so `429` quota limits fail fast (do **not** use `interactions.create`, which can hang on `429`).
  - Fall back across `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview`; wrap raw `s16le` `24kHz` PCM responses in a RIFF WAV header when needed, and batch narration per story to conserve `10 RPD` free-tier quotas.
  - **Mandatory Hindi Narration**: Always synthesize **Hindi** spoken audio (`Puck`, `hi_audio_en_text`). Never substitute English TTS (cloud or local) unless explicitly instructed.
- **Audio-First Assembly (`ffmpeg 9.0.2` via `imageio-ffmpeg`, 100% Local Python)**:
  - All video rendering/editing runs locally on CPU—never call AI video-generation APIs. Pre-fit stock photos once (`1.10x`) before Ken Burns cropping, measure WAV durations via `wave` stdlib/`ffprobe`, pipe Pillow `RGB` frames directly into `ffmpeg` (`-f rawvideo -pix_fmt rgb24 -i pipe:0`), duck background music (`assets/music/`) at `-22 dB`, and normalize with `loudnorm=I=-14:TP=-1.0:LRA=7,aresample=44100`.
  - For Devanagari text overlays on Windows where Pillow lacks `raqm`, use headless Microsoft Edge (`--headless=new --default-background-color=00000000`).

---

## 5. Non-Negotiable Guardrails & Handoff Rules

1. **Zero Scraped News Photos**: `visuals.allow_scraped_news_images` must stay `False` (enforced by `VisualsConfig` in [`src/config_loader.py`](src/config_loader.py)). Use only Pixabay, Unsplash, Pexels, verified CC/public-domain sources, or local branded cards; reject watermarks and green-screen mockups, and log every asset license in `manifest.json`.
2. **Strict Secrets & Media Hygiene**: Never read, print, hardcode, or commit `.env`, API keys (`GEMINI_API_KEY`, `PIXABAY_API_KEY`, `PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY`), or generated media (`output/`, `assets/cache/`, `*.mp4`, `*.wav`, `*.mp3`).
3. **Human QA Gate**: Never auto-publish publicly to YouTube; scripts (`script.json`) and final renders (`final.mp4` + `thumbnail.png`) require human sign-off.
4. **Local Git Commits Only**: **NEVER run `git push`** unless explicitly instructed by the owner. Stage and commit verified slices locally with conventional messages (`feat:`, `fix:`, `docs:`, `chore:`).
5. **Rolling Changelog Maintenance**: After every meaningful slice, check off completed items in [`docs/ROADMAP.md`](docs/ROADMAP.md), prepend a structured entry to [`Changes_logs.md`](Changes_logs.md), and archive entries beyond the latest 15 into [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md).
6. **Mandatory Hindi Audio & Clean Content Filtering**: Spoken narration MUST be **Hindi** (`hi_audio_en_text`, `Puck`). Exclude celebrity/gossip news at the filter/selection layer (`config/sources.yaml`); never write meta-exclusion labels (e.g., *"no celeb news"*) onto video cards or scripts.
