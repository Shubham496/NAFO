# TubeProject — Daily Stock-Visual & Voiceover News Channel Engine

An automated, human-reviewed daily YouTube Shorts / Reels & news briefing pipeline built in Python.  
Designed around a **6:00 PM gather -> 7:00 PM publish** daily cadence using the active **`nafo_cobalt_redesign`** identity (`#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `Archivo` fonts), **copyright-safe stock images, fail-closed branded graphics, `ffmpeg` motion/mixing, and expressive Gemini TTS voiceover**.

> **Roadmap & Status**: See [`docs/ROADMAP.md`](docs/ROADMAP.md) for prioritized task status (`P0`–`P3`) and [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) for verified commands and technical patterns.

---

## Core Formats & Audio Modes

### 1. `mews_9x16` Shorts / Reels (`1080×1920`, Single-Story Bite)
* **Top Visual Zone**: Fast 3–6s cuts cycling between topic-matched stock photos (Ken Burns motion) and **`nafo_cobalt_redesign` branded cards** (hero stat, before-vs-after, 3 key points, quote/headline) with optional complete-sentence `english_text` reading strip.
* **Lower-Third & Branding**: Deep navy/cobalt layout with flat **`NAFO ■`** wordmark, crisp `#FFFFFF` source strip inside the Instagram Reel safe zone (`220px 80px 380px`), and synced captions.

### 2. `briefing_16x9` Long-Form Evening Briefing (`1920×1080`, Multi-Story Roundup)
* **Complete Daily Episode (`skip_intro_card: true` cold open)**: Opens directly on Story 1 → 10 curated non-celebrity stories with hard-cut branded chapter/stat/quote cards, Ken Burns stock photos, full-sentence `english_text` overlay box, white source bar → outro + synced `.srt` captions + `1280×720` thumbnail.
* **Ops & Social Distribution**: Execution timings & media/attribution index live in `logs/run_logs.db` ([`src/run_log/`](src/run_log/__init__.py)); Instagram/Facebook scheduling uses [`src/meta_uploader.py`](src/meta_uploader.py) + [`.github/workflows/social_publish.yml`](.github/workflows/social_publish.yml).

### Voice & Text Mode
See [`AGENTS.md`](AGENTS.md) for the mandatory default audio/text language rule and [`config/channel.yaml`](config/channel.yaml) for configuration.

---

## Quick Navigation & Documentation

| Document | Purpose |
| :--- | :--- |
| **[`GUIDE.md`](GUIDE.md)** | **Resource Layout & Technical Guide** — exact folder/file map so AI agents & developers jump straight to the right resource |
| **[`AGENTS.md`](AGENTS.md)** | **AI Agent Directives** — Golden Rules, incremental slicing workflow, copyright & fact-grounding invariants |
| **[`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md)** | **Current Technical State** — verified `.venv` commands, technical patterns & session-start protocol |
| **[`Changes_logs.md`](Changes_logs.md)** | **Recent Change Log** — active rolling log of the latest 15 implemented changes |
| **[`docs/Changes_logs_old.md`](docs/Changes_logs_old.md)** | **Archived Change Logs** — older implementation records kept out of default AI context |
| **[`docs/ROADMAP.md`](docs/ROADMAP.md)** | **Implementation Roadmap** — priority-grouped tasks (`P0`–`P3`) broken into bounded slices |
| **[`docs/architecture.md`](docs/architecture.md)** | **Pipeline Architecture** — stage contracts, JSON schemas & Pillow-to-`ffmpeg` assembly flow |
| **[`docs/copyright_and_policy.md`](docs/copyright_and_policy.md)** | **Copyright & YouTube Policy Guide** — safe image sourcing, Reused Content prevention & disclosure rules |
| **[`docs/README.md`](docs/README.md)** | **Documentation Index** — central hub for all project docs |

---

## Daily Production Workflow (6:00 PM -> 7:00 PM)

1. **6:00 – 6:05 PM (`gather`)**: Fetch last-24h news from curated feeds in [`config/sources.yaml`](config/sources.yaml), deduplicate, and rank top 10 stories.
2. **6:05 – 6:15 PM (`script` + Fact Check)**: Draft beat-by-beat narration (`gemini-3.5-flash-lite`) with inline source citations; human verifies facts and story selection.
3. **6:15 – 6:35 PM (`tts` + `visuals` + `render`)**:
   - Normalize acronyms via [`config/pronunciation.json`](config/pronunciation.json) and synthesize consistent narrator audio (`gemini-3.8-flash-tts`).
   - Fetch licensed stock photos (Pixabay / Unsplash / Pexels), filter out mockups/mismatches, and render cobalt branded headline & context cards.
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
