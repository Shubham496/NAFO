# TubeProject — Resource Layout & Technical Guide (GUIDE.md)

> **PRIMARY DIRECTIVE FOR DEVELOPERS & AI AGENTS**:
> This document is the **definitive single-source-of-truth resource map** for `TubeProject`.
> Read this **before** scanning directories so you know exactly where every file, config, asset, skill, and output lives.
>
> *Scope*: This document describes **what the system is & where every resource lives**.
> For **how AI agents work** (Golden Rules, git boundaries, copyright/fact-grounding rules), see [`AGENTS.md`](AGENTS.md).
> For recent implementation history, see [`Changes_logs.md`](Changes_logs.md).
>
> *Status*: Phase 6 complete (`Task 6.3` complete: `src/uploader.py` + `src/qa.py` + `src/pipeline.py` + `src/thumbnail.py` + `src/assembler.py` + `src/visuals.py` + `src/cards.py` + `src/visual_qa.py` + `src/tts.py` + `src/scriptwriter.py` + `src/theme.py` + `src/gather.py` + `src/stock_catalog.py` + `src/schemas.py` + `src/config_loader.py`) | Runtime: Python `3.10.11` + `imageio-ffmpeg` (`9.0.2`)

---

## 1. Project Purpose & Daily Schedule

**TubeProject** powers a daily automated YouTube Shorts / Reels & news briefing channel built around a **`@mewsinsta`-inspired 70/30 template** (**copyright-safe stock visuals + locally rendered branded/maroon cards + magenta-pill karaoke captions + expressive AI voiceover**):
- **6:00 PM**: Gather & deduplicate last-24h news from curated RSS/API feeds (`config/sources.yaml`).
- **6:05–6:15 PM**: Generate fact-grounded beat script + human verification checkpoint.
- **6:15–6:35 PM**: Synthesize TTS narration (`gemini-3.8-flash-tts`), fetch copyright-safe stock images, render branded headline & maroon context cards, and assemble `final.mp4` + captions + thumbnail via Pillow + `ffmpeg`.
- **6:35–6:45 PM**: Human QA watch-through.
- **6:45–7:00 PM**: Upload early and schedule for **7:00 PM** release so YouTube HD processing finishes on time.

---

## 2. Technology Stack & Dependencies

- **Language / Runtime**: Python `3.10.11` (virtual environment in `.venv/`)
- **LLM & TTS SDK**: `google-genai` (`gemini-3.5-flash-lite` for fast JSON scripting & relevance filtering; `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview` fallback for narration & Voice Design)
- **Video & Audio Engine**: `imageio-ffmpeg` (`ffmpeg 9.0.2`) + Python `wave` stdlib (audio-first exact timing, Pillow-to-`ffmpeg` rawvideo frame piping for Ken Burns + karaoke captions, `-14 LUFS` `loudnorm`, music ducking)
- **HTML/CSS Overlay Renderer *(optional)*:** Microsoft Edge headless (`--headless=new --default-background-color=00000000`) for multi-script/CSS sprite sheets when complex text shaping is needed
- **Language Modes**: `hi_audio_en_text` (`Puck` Hindi audio + English on-screen headlines/cards/captions) is the **mandatory default**; `en_audio_en_text` (`Kore`) is only for explicit English overrides.
- **News & HTTP**: `feedparser`, `httpx`, `beautifulsoup4` (text extraction only—never scraping article photos), `pyyaml`, `python-dotenv`, `pydantic`
- **Graphics & Alignment**: `Pillow` (70/30 lower-thirds, white-strip headlines, maroon emphasis cards, karaoke pills, thumbnails), optional `faster-whisper` (word-level timestamps)
- **Testing**: `pytest`

---

## 3. Master Resource & Directory Map (Read This Instead of Scanning)

```text
TubeProject/
│
├── GUIDE.md                         # THIS FILE — single-source-of-truth resource layout & specs
├── AGENTS.md                        # Authoritative AI Golden Rules, slicing protocol & safety invariants
├── agent.md                         # Project-grounded AI agent operating guide (complements AGENTS.md)
├── README.md                        # Top-level project overview, setup & quick navigation
├── Changes_logs.md                  # Active rolling changelog (latest 15 entries ONLY)
├── Changes_logs_old.md              # Pointer to docs/Changes_logs_old.md
├── task_new.md                      # Quick pointer to docs/ROADMAP.md
├── requirements.txt                 # Production Python dependencies
├── requirements-dev.txt             # Dev & test Python dependencies
├── pyproject.toml                   # Black & pytest tool configuration
├── .flake8                          # Flake8 linting rules (88-char max line length)
├── .env.example                     # Template for API keys & channel secrets
├── .env                             # Local secrets [GIT-IGNORED — never read/commit secrets]
├── .gitignore                       # Excludes .env, .venv/, output/, assets/cache/, media files
│
├── .agents/                         # Antigravity workspace customizations (auto-discovered)
│   └── skills/
│       ├── daily-news-runbook/      # 6:00 PM -> 7:00 PM daily production runbook
│       ├── safe-visual-sourcing/    # Copyright-safe stock & branded card rules
│       ├── tts-and-audio-mixing/    # Gemini TTS Voice Design, pronunciation & -14 LUFS mixing
│       └── slice-workflow/          # Bounded 1-2 subtask coding & changelog workflow
│
├── config/                          # Human-editable pipeline configuration (no code edits needed)
│   ├── channel.yaml                 # Channel format (16:9 / 9:16), timezone, 6pm/7pm SLA, audio targets
│   ├── theme.yaml                   # NAFO - NewsAndFactsOnly color palettes, font stacks & scale
│   ├── sources.yaml                 # Curated trusted RSS/news API feeds & category weights
│   └── pronunciation.json           # Acronym, ticker & proper-noun phonetic map for TTS
│
├── assets/                          # Static reusable channel assets
│   ├── brand/                       # Intro/outro bumpers, watermark/logo, reusable frames/
│   ├── templates/                   # Declarative layout & animation specs (briefing_16x9.yaml)
│   ├── fonts/                       # Bundled TTF/OTF fonts for cards, thumbnails & captions
│   ├── music/                       # Royalty-free background news beds (e.g. YouTube Audio Library)
│   ├── stock/                       # Categorized stock library + SQLite FTS5 catalog.db [GIT-IGNORED media]
│   └── cache/                       # Temporary download scratch cache [GIT-IGNORED]
│
├── docs/                            # Deep-dive documentation & archives
│   ├── README.md                    # Central documentation index
│   ├── architecture.md              # Pipeline stages, Python module layout & JSON data contracts
│   ├── copyright_and_policy.md      # Safe visuals, Fair Use risks, YouTube Reused/Synthetic policies
│   ├── ROADMAP.md                   # Phased implementation checklist (Phases 0–6)
│   └── Changes_logs_old.md          # Archived changelog entries (Entry 16+ oldest records)
│
├── src/                             # Application source code (to be implemented per docs/ROADMAP.md)
│   ├── __init__.py                  # Package marker
│   ├── config_loader.py             # Loads & validates .env + config/*.yaml|json
│   ├── theme.py                     # Theme palettes, font stack resolver & NAFO brand asset generator
│   ├── schemas.py                   # Core Pydantic stage contracts (stories, script, manifest)
│   ├── stock_catalog.py             # SQLite + FTS5 reusable stock media catalog & nomenclature
│   ├── gather.py                    # Stage 1: RSS/API fetch (last 24h), dedup & ranking
│   ├── scriptwriter.py              # Stage 2: Fact-grounded beat script & metadata generation
│   ├── tts.py                       # Stage 3: Pronunciation pass + Gemini TTS + ffprobe durations
│   ├── visuals.py                   # Stage 4: Local-first diversity stock resolver & PD/CC lookup
│   ├── cards.py                     # Stage 4: Pillow branded chapter, maroon stat, quote & split cards
│   ├── visual_qa.py                 # Stage 4: Pixel heuristic & Gemini Vision QA filter for stock
│   ├── assembler.py                 # Stage 5: ffmpeg Ken Burns, ducked audio, captions & final.mp4
│   ├── thumbnail.py                 # Stage 6: 1280x720 thumbnail generator
│   ├── qa.py                        # Stage 6: Automated pre-publish QA checks
│   ├── uploader.py                  # Stage 6: YouTube Data API v3 private/scheduled uploader
│   └── pipeline.py                  # CLI orchestrator & stage runner
│
├── output/                          # Daily generated episode folders [GIT-IGNORED]
│   ├── samples/                     # 15 verified style/format/voice prototypes (sample1..sample15)
│   └── YYYY-MM-DD/                  # Isolated workspace per daily run
│       ├── stories.json             # Raw deduplicated news items from Stage 1
│       ├── script.json              # Approved beat-by-beat script & source URLs
│       ├── audio/                   # Per-beat WAVs (beat_01.wav ...), narration_full.wav & timings.json
│       ├── visuals/                 # Sourced stock photos & rendered headline cards
│       ├── manifest.json            # Asset attribution, licenses & exact beat timings
│       ├── captions.srt             # Synced subtitles
│       ├── thumbnail.png            # 1280x720 thumbnail
│       ├── metadata.json            # YouTube title, description, chapters & tags
│       └── final.mp4                # Ready-to-upload master render
│
└── tests/                           # Automated pytest suite
    ├── test_config_loader.py        # Unit tests for config validation & env settings
    ├── test_config_and_schemas.py   # Unit tests for core pipeline schemas & config defaults
    ├── test_gather.py               # Unit tests for 24h RSS filtering, clustering & ranking
    ├── test_pipeline.py             # Unit tests for Stage 6 CLI orchestrator & human gate
    ├── test_qa.py                   # Unit & ffmpeg tests for Stage 6 pre-publish QA checks
    ├── test_scriptwriter.py         # Unit tests for Stage 2 scriptwriter, pronunciation & metadata
    ├── test_stock_catalog.py        # Unit tests for SQLite FTS5 stock catalog & nomenclature
    ├── test_theme.py                # Unit tests for NAFO themes, fonts, contrast & brand assets
    ├── test_thumbnail.py            # Unit tests for 1280x720 collage/hero thumbnails & gating
    ├── test_tts.py                  # Unit tests for Gemini TTS fallback, DP silence split & timings
    ├── test_uploader.py             # Unit tests for YouTube OAuth, QA gates & scheduled upload
    ├── test_visuals.py              # Unit tests for stock pool diversity, subtype matching & PD/CC visuals
    ├── test_cards_and_qa.py         # Unit tests for Pillow branded cards & automated visual QA filter
    └── test_assembler.py            # Unit & ffmpeg integration tests for Stage 5 assembly, ducking & SRT
```

---

## 4. Quick Lookup: "Where Do I Go For...?"

| Task / Question | Go Directly To |
| :--- | :--- |
| Agent rules, git limits, or slice size | [`AGENTS.md`](AGENTS.md) |
| Current pending development task | [`docs/ROADMAP.md`](docs/ROADMAP.md) (via [`task_new.md`](task_new.md)) |
| Recent changes (latest 15) | [`Changes_logs.md`](Changes_logs.md) |
| Older implementation history | [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) |
| Pipeline stages & JSON schemas | [`docs/architecture.md`](docs/architecture.md) |
| Copyright & YouTube monetization rules | [`docs/copyright_and_policy.md`](docs/copyright_and_policy.md) |
| Changing news feeds or trust tiers | [`config/sources.yaml`](config/sources.yaml) |
| Fixing TTS acronym pronunciation | [`config/pronunciation.json`](config/pronunciation.json) |
| Changing resolution, FPS, LUFS, or schedule | [`config/channel.yaml`](config/channel.yaml) |

---

## 5. Non-Negotiable System Invariants

1. **Zero Scraped News Photos**: Visuals come **only** from licensed stock APIs, verified public-domain/CC portals, or local branded graphic rendering. Never download article `og:image` thumbnails from news sites for video assembly.
2. **Source-Grounded Scripts**: Every factual claim in `script.json` must trace back to a fetched item in `stories.json` from the last 24 hours.
3. **Audio-First Assembly**: Exact visual segment durations are derived from `ffprobe` measurements of generated TTS files, never hardcoded.
4. **Human Gate Before Public Release**: Scripts (fact check) and final renders (QA watch) require human sign-off before public YouTube release.
5. **Strict Secrets Hygiene**: All API keys and tokens live in `.env` (git-ignored) and are documented without values in `.env.example`.
6. **Mandatory Hindi Voiceover**: All generated videos must use **Hindi audio** (`hi_audio_en_text`, `Puck`) unless the owner explicitly overrides it; celebrity/gossip items are filtered out silently via `config/sources.yaml`.
