# TubeProject — Daily Stock-Visual & Voiceover News Channel Engine

An automated, human-reviewed daily YouTube Shorts / Reels & news briefing pipeline built in Python.  
Designed around a **6:00 PM gather -> 7:00 PM publish** daily cadence using a **`@mewsinsta`-inspired 70/30 visual template**, **copyright-safe stock images, locally rendered branded graphics, `ffmpeg` motion/mixing, and expressive Gemini TTS voiceover**.

> **Status**: Git initialized on `master`; Phase 0 **Task 0.2** (`src/config_loader.py`, Pydantic config validation, `pytest`/`flake8`/`black`) is complete. `output/samples/` contains 13 verified prototypes (including `@PowerTrain`-style cross-category highlights in [`output/samples/sample13_powertrain_style_hindi_16x9.mp4`](output/samples/sample13_powertrain_style_hindi_16x9.mp4)) and [`output/2026-12-15/final.mp4`](output/2026-12-15/final.mp4) (`briefing_16x9`, `hi_audio_en_text`) is rendered and verified. Next roadmap step: **Task 0.3**.

---

## Core Formats & Audio Modes

### 1. `mews_9x16` Shorts / Reels (`1080×1920`, Single-Story Bite)
* **Top ~65% Visual Zone (`1080×1240`)**: Fast 3–4s visual cuts cycling between topic-matched stock photos (Ken Burns pan/zoom), optional AI editorial hooks, and **dark maroon text-story cards** with bold white + yellow italic emphasis.
* **Synced Captions**: Centered bold white captions where the active word is highlighted in a **magenta pill**.
* **Bottom ~35% Black Lower-Third**: Crisp white-bordered **`[BRAND]`** badge, per-line tight **white highlight-strip headline** (black bold sans-serif), and a **red → magenta → purple** bottom gradient bar.

### 2. `briefing_16x9` Long-Form Evening Briefing (`1920×1080`, Multi-Story Roundup)
* **Complete Daily Episode (`@PowerTrain`-inspired clean structure)**: Intro card → **3–5 curated non-celebrity stories** separated by bold black chapter divider cards → Ken Burns stock photos + lower-third source bars + maroon stat callouts → outro + synced `.srt` captions + `1280×720` 4-panel collage thumbnail.

### Mandatory Voice & Text Mode
* **Mandatory Default (`hi_audio_en_text`)**: **Hindi narration (`Puck`, `gemini-3.8-flash-tts`)** paired with **English on-screen headlines, chapter cards, stat cards, and captions**. All videos must use Hindi audio unless explicitly overridden.
* **English Override (`en_audio_en_text`)**: **`Kore`** (`gemini-3.8-flash-tts`) crisp Indian English narration — used only when explicitly requested.

---

## Quick Navigation & Documentation

| Document | Purpose |
| :--- | :--- |
| **[`GUIDE.md`](GUIDE.md)** | **Resource Layout & Technical Guide** — exact folder/file map so AI agents & developers jump straight to the right resource |
| **[`AGENTS.md`](AGENTS.md)** / **[`agent.md`](agent.md)** | **AI Agent Directives** — Golden Rules, incremental slicing workflow, copyright & fact-grounding invariants |
| **[`Changes_logs.md`](Changes_logs.md)** | **Recent Change Log** — active rolling log of the latest 15 implemented changes |
| **[`Changes_logs_old.md`](Changes_logs_old.md)** / **[`docs/Changes_logs_old.md`](docs/Changes_logs_old.md)** | **Archived Change Logs** — older implementation records kept out of default AI context |
| **[`docs/ROADMAP.md`](docs/ROADMAP.md)** / **[`task_new.md`](task_new.md)** | **Implementation Roadmap** — phased build plan (Phases 0–6) broken into bounded slices |
| **[`docs/architecture.md`](docs/architecture.md)** | **Pipeline Architecture** — stage contracts, JSON schemas & Pillow-to-`ffmpeg` assembly flow |
| **[`docs/copyright_and_policy.md`](docs/copyright_and_policy.md)** | **Copyright & YouTube Policy Guide** — safe image sourcing, Reused Content prevention & disclosure rules |
| **[`docs/README.md`](docs/README.md)** | **Documentation Index** — central hub for all project docs |

---

## Daily Production Workflow (6:00 PM -> 7:00 PM)

1. **6:00 – 6:05 PM (`gather`)**: Fetch last-24h news from curated feeds in [`config/sources.yaml`](config/sources.yaml), deduplicate, and rank top stories.
2. **6:05 – 6:15 PM (`script` + Fact Check)**: Draft beat-by-beat narration (`gemini-3.5-flash-lite`) with inline source citations; human verifies facts and story selection.
3. **6:15 – 6:35 PM (`tts` + `visuals` + `render`)**:
   - Normalize acronyms via [`config/pronunciation.json`](config/pronunciation.json) and synthesize consistent narrator audio (`gemini-3.8-flash-tts`).
   - Fetch licensed stock photos (Pixabay / Unsplash / Pexels), filter out mockups/mismatches, and render branded headline & maroon context cards.
   - Assemble `final.mp4` (Ken Burns motion, karaoke captions, `-14 LUFS` audio mix) + `thumbnail.png`.
4. **6:35 – 6:45 PM (QA)**: Quick watch-through and thumbnail check.
5. **6:45 – 7:00 PM (Publish)**: Upload by 6:45 PM scheduled for **7:00 PM** so YouTube finishes HD processing before launch.

---

## Environment Setup

1. **Python 3.10+** (verified `3.10.11` in `.venv/`):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt -r requirements-dev.txt
   ```
   *(Includes `imageio-ffmpeg`, which bundles `ffmpeg 9.0.2` directly inside `.venv`—no manual PATH setup required.)*
2. **Configure Secrets (`.env`)**:
   Copy [`.env.example`](.env.example) to `.env` and set `GEMINI_API_KEY` and stock API keys (`PIXABAY_API_KEY`, `UNSPLASH_ACCESS_KEY`, or `PEXELS_API_KEY`).
3. **Customize Channel, Feeds & Pronunciation**:
   Edit [`config/channel.yaml`](config/channel.yaml), [`config/sources.yaml`](config/sources.yaml), and [`config/pronunciation.json`](config/pronunciation.json).
4. **Verify Config & Tests**:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   .\.venv\Scripts\flake8.exe src tests
   .\.venv\Scripts\black.exe --check src tests
   ```
