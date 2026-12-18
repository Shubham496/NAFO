# Archived Development History (docs/Changes_logs_old.md)

This archive holds implementation records transferred from [`Changes_logs.md`](../Changes_logs.md) once the rolling log exceeds 15 entries.
Do **not** ingest this file by default; consult it only when historical context is needed.

---

## [Entry 2] - 2026-12-15 (Architecture Alignment, Environment Verification & `@mewsinsta`-Style Sample Prototypes)
- **Feature Added / Modified**: Completed Phase 0 Task 0.1 environment setup (`.venv`, `google-genai`, `imageio-ffmpeg` bundling `ffmpeg 9.0.2`), verified live APIs (`BBC Technology RSS`, `Pixabay`, `Unsplash`, `gemini-3.5-flash-lite`, `gemini-3.8-flash-tts`), generated 6 playable sample videos in `output/samples/` (including `sample6_mews_style_9x16.mp4` modeled on `@mewsinsta`), and updated project documentation & starter config templates for editing before coding:
  - Added `imageio-ffmpeg>=0.6.0` to `requirements.txt`.
  - Updated `README.md`, `GUIDE.md`, `docs/architecture.md`, `docs/ROADMAP.md`, `.agents/skills/safe-visual-sourcing/SKILL.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, and `config/channel.yaml` to codify the **`mews_9x16` 70/30 visual template** (top visual zone + magenta-pill karaoke captions + solid black lower-third with `[BRAND]` badge, white highlight-strip headline, and red-to-purple bottom gradient bar + dark maroon yellow-italic emphasis cards), `wave` stdlib audio-first timing, Pillow-to-`ffmpeg` frame piping, and mockup/green-screen image filtering.
  - Checked off **Task 0.1** in `docs/ROADMAP.md`.
- **Files Affected**: `README.md`, `GUIDE.md`, `requirements.txt`, `config/channel.yaml`, `docs/architecture.md`, `docs/ROADMAP.md`, `.agents/skills/safe-visual-sourcing/SKILL.md`, `.agents/skills/tts-and-audio-mixing/SKILL.md`, `Changes_logs.md`.
- **Important Pipeline / Schema Changes**: Default `config/channel.yaml` switched to `style_preset: "mews_9x16"` (`1080x1920`, `gemini-3.5-flash-lite`, `Puck`, `pixabay`/`unsplash`).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 1] - 2026-11-30 (Project Foundation: Governance, Skills, Resource Layout Guide, Config Scaffolds & Roadmap)
- **Feature Added / Modified**: Initialized the complete non-code governance, documentation, skill, and configuration scaffolding for the daily 6:00 PM -> 7:00 PM stock-visual + AI-voiceover YouTube news pipeline:
  - Authored [`AGENTS.md`](../AGENTS.md) and [`agent.md`](../agent.md) establishing the Golden Rules, local-only git commit policy, incremental 1–2 subtask slicing protocol, news fact-grounding invariant, and strict prohibition on scraping copyrighted news photos.
  - Authored [`GUIDE.md`](../GUIDE.md) as the single-source-of-truth Resource & Directory Map so AI agents jump directly to exact locations without scanning the workspace.
  - Created four workspace-discoverable Antigravity skills under `.agents/skills/`: `daily-news-runbook`, `safe-visual-sourcing`, `tts-and-audio-mixing`, and `slice-workflow`.
  - Created [`README.md`](../README.md), [`Changes_logs.md`](../Changes_logs.md), [`Changes_logs_old.md`](../Changes_logs_old.md), [`docs/Changes_logs_old.md`](Changes_logs_old.md), [`task_new.md`](../task_new.md), [`docs/ROADMAP.md`](ROADMAP.md), [`docs/README.md`](README.md), [`docs/architecture.md`](architecture.md), and [`docs/copyright_and_policy.md`](copyright_and_policy.md).
  - Created repo hygiene and starter configuration templates: `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt`, `config/channel.yaml`, `config/sources.yaml`, `config/pronunciation.json`, and directory placeholders for `assets/`, `output/`, `src/`, and `tests/`.
- **Files Affected**: `AGENTS.md`, `agent.md`, `GUIDE.md`, `README.md`, `Changes_logs.md`, `Changes_logs_old.md`, `task_new.md`, `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt`, `.agents/skills/*`, `config/*`, `docs/*`, `assets/*/.gitkeep`, `output/.gitkeep`, `src/.gitkeep`, `tests/.gitkeep`.
- **Important Pipeline / Schema Changes**: Defined `stories.json`, `script.json`, and `manifest.json` stage contracts in `docs/architecture.md`.
- **Bugs Fixed**: None (initial repository scaffolding).
- **Breaking Changes**: None.
