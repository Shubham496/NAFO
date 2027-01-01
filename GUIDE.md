# TubeProject — Resource Layout & Technical Guide (GUIDE.md)

> **PRIMARY DIRECTIVE FOR DEVELOPERS & AI AGENTS**:
> This document is the **definitive single-source-of-truth resource map** for `TubeProject`.
> Read this **before** scanning directories so you know exactly where every file, config, asset, skill, and output lives.
>
> *Scope*: This document describes **what the system is & where every resource lives**.
> For **how AI agents work** (Golden Rules, git boundaries, copyright/fact-grounding rules), see [`AGENTS.md`](AGENTS.md).
> For recent implementation history, see [`Changes_logs.md`](Changes_logs.md).
>
> *Roadmap & Task Status*: See [`docs/ROADMAP.md`](docs/ROADMAP.md) | Runtime: Python `3.10.11` + `imageio-ffmpeg` (`9.0.2`)

---

## 1. Project Purpose & Daily Schedule

**TubeProject** powers a daily automated YouTube briefing & Instagram Reels/Shorts news channel using the active **`nafo_cobalt_redesign`** identity (`#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `Archivo` fonts — copyright-safe stock visuals, fail-closed branded local cards, hard-cut overlays, and mandatory Hinglish/Hindi voiceover):
- **6:00 PM**: Gather & deduplicate last-24h news from curated RSS/API feeds (`config/sources.yaml`).
- **6:05–6:15 PM**: Generate fact-grounded batched beat script (`10` stories, `skip_intro_card: true` cold open, optional `english_text` per beat) + human verification checkpoint.
- **6:15–6:35 PM**: Synthesize TTS narration (`gemini-3.8-flash-tts`), fetch copyright-safe stock images (strict relevance + Vision QA, fail-closed to `local_card`), render branded cards, and assemble `final.mp4` + captions + thumbnail via Pillow + `ffmpeg` (`-1.2 dB` true-peak limiter) while indexing run/media metadata into `logs/run_logs.db`.
- **6:35–6:45 PM**: Mandatory AI pre-handoff review (lowest-token contact sheets + `thumbnail.png` + `qa_report.json`) -> Human QA sign-off.
- **6:45–7:00 PM**: Upload early and schedule for **7:00 PM** release so YouTube HD processing finishes on time.

---

## 2. Technology Stack & Dependencies

- **Language / Runtime**: Python `3.10.11` (virtual environment in `.venv/`)
- **LLM & TTS SDK**: `google-genai` (`gemini-3.5-flash-lite` for fast JSON scripting & relevance filtering; `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview` fallback for narration & Voice Design)
- **Video & Audio Engine**: `imageio-ffmpeg` (`ffmpeg 9.0.2`) + Python `wave` stdlib (audio-first exact timing, Pillow-to-`ffmpeg` rawvideo frame piping for Ken Burns + karaoke captions, `-14 LUFS` `loudnorm`, music ducking)
- **Language Modes**: Configured in [`config/channel.yaml`](config/channel.yaml); mandatory default and override rules live in [`AGENTS.md`](AGENTS.md).
- **News & HTTP**: `feedparser`, `httpx`, `beautifulsoup4` (text extraction only—never scraping article photos), `pyyaml`, `python-dotenv`, `pydantic`
- **Graphics, Alignment & Logging**: `Pillow` (cobalt/navy/yellow cards, left-panel overlays, lower-thirds, karaoke pills, thumbnails), `sqlite3` stdlib (`assets/stock/catalog.db` + `logs/run_logs.db`), optional `faster-whisper` (word-level timestamps)
- **Testing**: `pytest`

---

## 3. Master Resource & Directory Map (Read This Instead of Scanning)

```text
TubeProject/
│
├── GUIDE.md                         # THIS FILE — single-source-of-truth resource layout & specs
├── AGENTS.md                        # Authoritative AI Golden Rules, slicing protocol & safety invariants
├── README.md                        # Top-level project overview, setup & quick navigation
├── Changes_logs.md                  # Active rolling changelog (latest 15 entries ONLY)
├── requirements.txt                 # Production Python dependencies
├── requirements-dev.txt             # Dev & test Python dependencies
├── pyproject.toml                   # Black & pytest tool configuration
├── .flake8                          # Flake8 linting rules (88-char max line length)
├── .env.example                     # Template for API keys & channel secrets
├── .env                             # Local secrets [GIT-IGNORED — never read/commit secrets]
├── .gitignore                       # Excludes .env, .venv/, output/, assets/cache/, media files
│
├── .github/                         # GitHub Actions automation
│   └── workflows/
│       └── social_publish.yml       # Scheduled Instagram queue publisher (every 15 min)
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
│   ├── CURRENT_STATE.md             # Verified commands, technical patterns & session-start protocol
│   ├── ROADMAP.md                   # Prioritized implementation checklist (canonical task status)
│   ├── Changes_logs_old.md          # Archived changelog entries (Entry 16+ oldest records)
│   ├── tasks/                       # Focused task lists (Reels, efficiency, Hinglish fixes)
│   ├── research/                    # Competitor reviews & strategy notes
│   └── archive/                     # Archived root pointer stubs
│
├── src/                             # Application source code (21 modules/packages + __init__.py)
│   ├── __init__.py                  # Package marker
│   ├── config_loader.py             # Loads & validates .env + config/*.yaml|json
│   ├── theme/                         # Theme palettes, font stack resolver & NAFO brand asset package
│   │   ├── __init__.py              # Facade: public/test re-exports & CLI main()
│   │   ├── __main__.py              # `python -m src.theme` CLI entrypoint
│   │   ├── models.py                # Palette/font models, WCAG helpers & config loading
│   │   ├── brand.py                 # Logos, badges, 16:9/9:16 frames & generate_brand_assets
│   │   ├── preview_card.py          # Single-preset swatch preview card renderer
│   │   └── samples.py               # Multi-preset sample frames & comparison grid
│   ├── schemas.py                   # Core Pydantic stage contracts (stories, script + english_text, manifest)
│   ├── stock_catalog.py             # SQLite + FTS5 reusable stock media catalog & nomenclature
│   ├── patch_helper.py              # CLI helper: catalog lookup/ban, beat re-split, digest, swap & audio anomalies
│   ├── episode_ops.py               # Episode digest, audio CPS anomaly scan & atomic visual-swap helpers
│   ├── doctor.py                    # Preflight health check for `python -m src.pipeline doctor`
│   ├── script_check.py              # Pre-Gate #1 claim-to-source pairing & Hinglish/hook checks
│   ├── review_pack.py               # Automated beat-level ffmpeg contact sheets & review_digest.md (Rule #22)
│   ├── cli_summary.py               # Shared 5-6 line [SUMMARY] stdout formatter for all 7 stage CLIs
│   ├── gather/                      # Stage 1 package: RSS/API fetch (last 24h), dedup & ranking
│   │   ├── __init__.py              # Facade: public/test re-exports
│   │   ├── __main__.py              # `python -m src.gather` CLI entrypoint
│   │   ├── fetching.py              # HTTP fetch, timezone/timestamp parsing, HTML & filters
│   │   ├── trends.py                # Trending topic parsers, matching & news search
│   │   ├── clustering.py            # Similarity/Gemini event grouping & ranking
│   │   ├── dedup.py                 # Cross-day run_logs.db dedup & update detection
│   │   └── cli.py                   # gather_news() orchestrator & CLI main()
│   ├── scriptwriter/                  # Stage 2 package: fact-grounded script & metadata generation
│   │   ├── __init__.py              # Facade: public/test re-exports & CLI main()
│   │   ├── __main__.py              # `python -m src.scriptwriter` CLI entrypoint
│   │   ├── models.py                # Draft/metadata models & Hinglish regex constants
│   │   ├── prompts.py               # Pronunciation, story selection, pacing & prompt builders
│   │   ├── validation.py            # Hinglish/hook validators, assembly & metadata builder
│   │   ├── generation.py            # Gemini structured calls, batching & Hinglish retry
│   │   └── review.py                # Human QA verification, editing & approval gate
│   ├── tts/                           # Stage 3 package: pronunciation, Gemini TTS & DP splitting
│   │   ├── __init__.py              # Facade: generate_tts_for_episode, main & re-exports
│   │   ├── __main__.py              # `python -m src.tts` CLI entrypoint
│   │   ├── models.py                # Timing models, voice resolution & model fallback chain
│   │   ├── synthesis.py             # Gemini TTS client, PCM/WAV helpers & fallback synthesis
│   │   ├── splitting.py             # RMS windows, DP silence splitting & beat concat
│   │   └── cache.py                 # Versioned per-beat TTS audio fingerprint cache
│   ├── visuals/                       # Stage 4 package: strict relevance stock resolver & fail-closed cards
│   │   ├── __init__.py              # Facade: public/test re-exports & CLI main()
│   │   ├── __main__.py              # `python -m src.visuals` CLI entrypoint
│   │   ├── relevance.py             # Anti-noise, subtype conflicts, category & PD license/query heuristics
│   │   ├── wikimedia.py             # Wikipedia pageimages, Commons bitmap fallback, busy retry & legal guards
│   │   ├── providers.py             # Pixabay, Unsplash, Pexels, Openverse & image validation (re-exports Wikimedia)
│   │   └── resolver.py              # Local-first resolution, Vision QA gating, card fallback & visuals.json
│   ├── cards.py                     # Stage 4: Pillow cobalt/navy cards (adaptive compact sizing with english_text)
│   ├── visual_qa.py                 # Stage 4: Pixel heuristic & Gemini Vision QA filter for stock
│   ├── visual_qa_batch.py           # Stage 4: Batched 2x2 grid Vision QA helper (2-4 candidates/call)
│   ├── caption_timing.py            # Optional faster-whisper Hinglish karaoke alignment + fallback
│   ├── assembler/                   # Stage 5 package: ffmpeg Ken Burns, overlays, ducking, SRT & final.mp4
│   │   ├── __init__.py              # Facade: merge_stage_manifests, assemble_episode, main & re-exports
│   │   ├── __main__.py              # `python -m src.assembler` CLI entrypoint
│   │   ├── captions.py              # BeatSlot, chapter grouping, SRT & English line chunking
│   │   ├── audio.py                 # Background music lookup, ducking & -14 LUFS loudnorm
│   │   ├── overlays.py              # Pillow lower-thirds, split panels & English caption strips
│   │   ├── chapter_cache.py         # Content-hashed chapter cache & --only-chapters/--reuse-chapters
│   │   └── render.py                # Encoder probe, motion filters, chapter render & concat
│   ├── thumbnail.py                 # Stage 6: 1280x720 thumbnail generator
│   ├── social_export/                 # Stage 6 package: per-story 9:16 Reels/Shorts & 4:5 IG carousels
│   │   ├── __init__.py              # Facade: public/test re-exports
│   │   ├── __main__.py              # `python -m src.social_export` CLI entrypoint
│   │   ├── models.py                # Export schemas, story grouping, captions & merge helpers
│   │   ├── shorts.py                # 9:16 Shorts cap, silence padding, outro & MP4 export
│   │   ├── carousel.py              # 4:5 photo, stat & source PNG carousel slide renderer
│   │   └── cli.py                   # Concurrent episode exporter & CLI main()
│   ├── qa/                            # Stage 6 package: automated pre-publish QA checks
│   │   ├── __init__.py              # Facade: public/test re-exports
│   │   ├── __main__.py              # `python -m src.qa` CLI entrypoint
│   │   ├── models.py                # QA probe, loudness, check & report schemas
│   │   ├── media.py                 # Stream probing, ebur128 loudness & companion artifacts
│   │   ├── content.py               # Duration parity, stat-card numbers & citation checks
│   │   ├── image_gaps.py            # Zero-AI image-gap QA gate & fallback tracking (F42/F43)
│   │   └── cli.py                   # QA report runner, formatter & CLI main()
│   ├── video_review.py              # Stage 6: Human Gate #2 video_review.json sign-off & QA gate
│   ├── run_log/                       # SQLite run, timing & media_files log package (logs/run_logs.db)
│   │   ├── __init__.py              # Facade: RunLogDB, CLI & schema re-exports
│   │   ├── __main__.py              # `python -m src.run_log` CLI entrypoint
│   │   ├── schema.py                # DDL, constants & media metadata probing helpers
│   │   ├── media.py                 # media_files upsert & episode indexing mixin
│   │   ├── stories.py               # published_stories dedup & attribution query mixin
│   │   ├── db.py                    # Core RunLogDB runs & activity_logs wrapper
│   │   └── cli.py                   # CLI parser & subcommands
│   ├── run_state.py                 # Per-episode run.json state, failure policy, resume & cleanup
│   ├── uploader.py                  # Stage 6: YouTube Data API v3 private/scheduled uploader
│   ├── meta_uploader/                 # Stage 6 package: Meta Graph API FB/IG scheduler & R2 worker
│   │   ├── __init__.py              # Facade: public & helper re-exports
│   │   ├── __main__.py              # `python -m src.meta_uploader` CLI entrypoint
│   │   ├── models.py                # Schemas, constants, timezone/redaction helpers & env loaders
│   │   ├── r2.py                    # SigV4 signer, R2Client & media staging
│   │   ├── graph.py                 # Facebook scheduling & Instagram container publish calls
│   │   ├── queue.py                 # Queue builder, idempotent scheduler, publish-due & pruning
│   │   └── cli.py                   # CLI parser & main()
│   └── pipeline/                      # Stage 6 package: CLI orchestrator & stage runner
│       ├── __init__.py              # Facade: run_pipeline & public/test re-exports
│       ├── __main__.py              # `python -m src.pipeline` CLI entrypoint
│       ├── stages.py                # Stage runners & concurrent pair execution
│       └── cli.py                   # Argument parser, cleanup & main()
│
├── logs/                            # Local SQLite execution & media index [GIT-IGNORED]
│   └── run_logs.db                  # pipeline_runs, activity_logs, media_files, published_stories + summary views
│
├── output/                          # Daily generated episode folders [GIT-IGNORED]
│   ├── design_kit/                  # Exported brand kit, frames & sample renders
│   └── YYYY-MM-DD/                  # Isolated workspace per daily run
│       ├── stories.json             # Raw deduplicated news items from Stage 1
│       ├── script.json              # Approved beat-by-beat script & source URLs
│       ├── audio/                   # Per-beat WAVs (beat_01.wav ...), narration_full.wav & timings.json
│       ├── visuals/                 # Episode-only rendered cards & visuals.json (stock stays in assets/stock/)
│       ├── manifest.json            # Merged Stage 5 asset attribution & beat timings
│       ├── captions.srt             # Synced subtitles
│       ├── thumbnail.png            # 1280x720 thumbnail
│       ├── metadata.json            # YouTube title, description, chapters & tags
│       ├── run.json                 # Per-stage status, timestamps, input hashes & resume state
│       ├── social/                  # Per-story Reels/Shorts MP4s & 4:5 IG carousels
│       └── final.mp4                # Ready-to-upload master render
│
└── tests/                           # Automated pytest suite (30 test files)
    ├── test_caption_timing.py       # Unit tests for faster-whisper Hinglish karaoke alignment & fallback
    ├── test_chapter_cache.py        # Unit tests for content-hashed chapter caching & --only-chapters
    ├── test_cli_summary.py          # Unit tests for compact [SUMMARY] blocks across stage CLIs
    ├── test_doctor.py               # Unit tests for `python -m src.pipeline doctor` preflight checks
    ├── test_script_check.py         # Unit tests for `patch_helper script check` claim pairing & Hinglish
    ├── test_visual_qa_batch.py      # Unit tests for batched 2x2 grid Vision QA & resolver batching
    ├── test_config_loader.py        # Unit tests for config validation & env settings
    ├── test_config_and_schemas.py   # Unit tests for core pipeline schemas & config defaults
    ├── test_gather.py               # Unit tests for 24h RSS filtering, clustering & ranking
    ├── test_meta_uploader.py        # Unit tests for Meta Graph API IG scheduler & retry logic
    ├── test_patch_helper.py         # Unit tests for catalog.db lookup/ban & timings.json beat re-split
    ├── test_pipeline.py             # Unit tests for Stage 6 CLI orchestrator & human gate
    ├── test_qa.py                   # Unit & ffmpeg tests for Stage 6 pre-publish QA checks
    ├── test_run_log.py              # Unit tests for SQLite run logs, media_files & credits CLI
    ├── test_scriptwriter.py         # Unit tests for Stage 2 scriptwriter, pronunciation & metadata
    ├── test_social_export.py        # Unit & ffmpeg tests for per-story Shorts & IG carousels
    ├── test_stock_catalog.py        # Unit tests for SQLite FTS5 stock catalog & nomenclature
    ├── test_theme.py                # Unit tests for NAFO themes, fonts, contrast & brand assets
    ├── test_thumbnail.py            # Unit tests for 1280x720 collage/hero thumbnails & gating
    ├── test_tts.py                  # Unit tests for Gemini TTS fallback, DP silence split & timings
    ├── test_uploader.py             # Unit tests for YouTube OAuth, QA gates & scheduled upload
    ├── test_video_review.py         # Unit tests for Human Gate #2 video_review.json sign-off
    ├── test_visual_qa_fail_closed.py # Unit tests for fail-closed Vision QA & circuit breaker
    ├── test_visual_entities.py      # Unit tests for Indian entity library & foreign-country guard (F44)
    ├── test_visuals.py              # Unit tests for stock pool diversity, subtype matching & PD/CC visuals
    ├── test_visuals_wikimedia.py    # Unit tests for pageimages, CirrusSearch retry & native-size/legal guards
    ├── test_cards_and_qa.py         # Unit tests for Pillow branded cards & automated visual QA filter
    ├── test_episode_ops.py          # Unit tests for episode digest, audio anomalies & atomic visual swap
    ├── test_review_pack.py          # Unit tests for contact-sheet tile specs & review_digest.md
    └── test_assembler.py            # Unit & ffmpeg integration tests for Stage 5 assembly, ducking & SRT
```

---

## 4. Quick Lookup: "Where Do I Go For...?"

| Task / Question | Go Directly To |
| :--- | :--- |
| Agent rules, git limits, or invariants | [`AGENTS.md`](AGENTS.md) |
| Verified commands & technical patterns | [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) |
| Current pending development task | [`docs/ROADMAP.md`](docs/ROADMAP.md) |
| Recent changes (latest 15) | [`Changes_logs.md`](Changes_logs.md) |
| Older implementation history | [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) |
| Pipeline stages & JSON schemas | [`docs/architecture.md`](docs/architecture.md) |
| Copyright & YouTube monetization rules | [`docs/copyright_and_policy.md`](docs/copyright_and_policy.md) |
| Official visual design guide (active) | [`docs/DESIGN_GUIDE.md`](docs/DESIGN_GUIDE.md) |
| Run timings, episode media index & credits | [`src/run_log/`](src/run_log/__init__.py) (`logs/run_logs.db`) |
| Changing news feeds or trust tiers | [`config/sources.yaml`](config/sources.yaml) |
| Fixing TTS acronym pronunciation | [`config/pronunciation.json`](config/pronunciation.json) |
| Changing resolution, FPS, LUFS, or schedule | [`config/channel.yaml`](config/channel.yaml) |

---

## 5. System Invariants

All non-negotiable operational, copyright-safety, fact-grounding, audio-first timing, human-gate, secrets-hygiene, and language-mode invariants are maintained authoritatively in [`AGENTS.md`](AGENTS.md).
