# AI Agent Directives & Operational Rules (AGENTS.md)

> **PRIMARY DIRECTIVE FOR ALL AI AGENTS & CODING ASSISTANTS**:
> You are working on the **TubeProject** repository (an automated daily news video pipeline: gather at 6:00 PM -> QA -> publish by 7:00 PM using copyright-safe stock visuals, branded graphics, and AI voiceover).
> You must strictly observe the non-negotiable operational rules below on every task.
>
> *Scope*: This document governs **how AI agents work** (process, boundaries, lifecycle, git hygiene, content safety).
> For **what the system is** (directory/resource layout, pipeline stages, schemas, config), see [`GUIDE.md`](GUIDE.md). For verified commands and technical patterns, see [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md).

> [!TIP]
> **TL;DR Operational Quick-Reference**:
> 1. **Read `GUIDE.md` first**: Use its Resource Map to jump straight to relevant files instead of scanning the entire repo.
> 2. **Bound your scope**: Implement strictly **1–2 subtasks per prompt** from `docs/ROADMAP.md`. Never run ahead unprompted.
> 3. **Surgical edits**: Keep edit blocks compact (`<50` lines) and match whitespace exactly.
> 4. **Push boundary**: **NEVER run `git push`** unless explicitly instructed by the project owner. Stage and commit locally only.
> 5. **Changelog window**: Record each meaningful slice in `Changes_logs.md` (keep rolling 15 entries; archive older entries to `docs/Changes_logs_old.md`).
> 6. **News & Copyright Safety**: Never scrape copyrighted news-article photos and never auto-publish unverified facts.
> 7. **Mandatory Hinglish/Hindi Audio (Hardline Rule)**: Every generated video MUST use **Hinglish/Hindi voiceover** (`hinglish_audio_en_text`, `Puck`; `hi_audio_en_text` accepted as deprecated alias) unless the owner explicitly instructs otherwise. Never default or fall back to English TTS.
> 8. **Context Window Alert**: Inform the user once the conversation's context window is ~60–70% full and recommend starting a new chat so quality never degrades.

---

## 1. The Golden Rules for AI Agents

1. **Read `GUIDE.md` before starting development**: Understand the directory map, pipeline contracts, and resource locations before searching or editing files.
2. **Read only the latest 15 entries in `Changes_logs.md`**: Familiarize yourself with recent changes without bloating your context window.
3. **Do not read `docs/Changes_logs_old.md` unless historical context is required**: Only consult the archive when debugging legacy decisions or tracing older implementations.
4. **Inspect actual files before assuming**: Verify existing function signatures, config keys, and schema definitions directly; never guess from memory.
5. **Check Git status before modifying anything**: Run `git status` at the start of a coding session (once git is initialized) to verify a clean working tree.
6. **Execute work in bounded, incremental slices (Max 1–2 subtasks per turn)**: When working through `docs/ROADMAP.md`, implement only **1 or 2 cohesive subtasks**, verify them, update tracking/changelogs, and stop for review.
7. **Keep pipeline stages decoupled**: Respect stage boundaries (`gather` -> `script` -> `tts` -> `visuals` -> `render` -> `qa/upload`) via explicit JSON manifests in `output/YYYY-MM-DD/`.
8. **Avoid unnecessary refactoring**: Do not rename working modules or alter stable manifest schemas unless explicitly requested.
9. **Never delete working functionality without approval**: Preserve working stages, configs, and test coverage.
10. **Keep edits surgical and compact (`<50` lines)**: Read exact line ranges before editing and avoid massive monolithic rewrites.
11. **Two-tier test gate**: Run targeted `pytest` tests during iteration and the full test suite (`python -m pytest -v`) as the final gate before completing a slice.
12. **Never expose credentials or API keys**: Keep secrets strictly in `.env`. Never hardcode, log, or commit `GEMINI_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, or YouTube OAuth tokens.
13. **Never commit rendered media or temp caches**: `output/`, `assets/cache/`, `*.mp4`, `*.wav`, and `*.mp3` stay git-ignored.
14. **Update `Changes_logs.md` after every meaningful change**: Use the standardized entry format (`Feature Added / Modified`, `Files Affected`, `Breaking Changes`, etc.).
15. **Maintain the 15-entry rolling window**: Whenever `Changes_logs.md` exceeds 15 entries, move the oldest entries into `docs/Changes_logs_old.md` preserving full details.
16. **Strict News Fact-Grounding**: Scripts must only state facts present in the fetched source articles for that day's run, with explicit source attribution per beat. Never invent quotes, numbers, dates, or causal claims.
17. **Strict Copyright-Safe Visuals**: Never download or embed photos scraped from news websites (Reuters, AP, Getty, AFP, etc.). Use only licensed stock APIs (Pexels/Pixabay/Unsplash), verified public-domain/CC assets, or locally rendered branded graphics.
18. **Mandatory Hinglish/Hindi Narration (Hardline Rule)**: All generated videos MUST have **Hinglish/Hindi spoken audio** (`language_mode: "hinglish_audio_en_text"`, voice `Puck`, paired with English on-screen cards/headlines/captions; `hi_audio_en_text` is kept as a deprecated alias with a logged warning). Never generate English voiceover or fall back to an English local voice unless the user explicitly asks for English audio in that request.
19. **No Celebrity News & Clean On-Screen Copy**: Filter out celebrity/gossip items during gathering/selection (`config/sources.yaml`); never write meta-exclusion labels (e.g., *"no celeb news"*) in video cards or narration.
20. **Proactive Context Window Warning (60–70% Threshold)**: Monitor session length and proactively inform the user when your context window reaches ~60–70% capacity, advising them to start a new chat (or compact) before continuing long multi-slice work.

---

## 2. Non-Negotiable Git & Publishing Boundaries

> [!CAUTION]
> **REPOSITORY & PUBLISHING GUARDRAILS**:
> 1. **Git Push Restriction**: AI agents must **NEVER** execute `git push` automatically. Stage and commit locally with conventional commit messages (`feat:`, `fix:`, `docs:`, `chore:`) when code/docs slices are verified, leaving pushes to the human owner.
> 2. **YouTube Publishing Gate**: Automated pipelines may prepare drafts, metadata, thumbnails, or **private/scheduled** uploads (when explicitly configured), but **must never auto-publish publicly** without passing the human QA checkpoint.

---

## 3. Standard Development Lifecycle (Single-Slice Work Unit)

```text
Step 1: Slice Scoping
  ├─ Inspect docs/ROADMAP.md (via task_new.md pointer) to find the next pending task(s)
  ├─ Select strictly 1–2 pending subtasks and state them explicitly
  └─ Do NOT run ahead to later subtasks in the same turn

Step 2: Context Ingest & Baseline Check
  ├─ Read GUIDE.md Resource Map + latest entries of Changes_logs.md
  ├─ Inspect only the files relevant to the scoped slice
  └─ Check git status and run targeted baseline tests (once tests exist)

Step 3: Surgical Implementation
  ├─ Follow stage boundaries in src/ and schemas in docs/architecture.md
  ├─ Keep edit blocks compact (<50 lines)
  └─ Ensure secrets stay in .env and configs stay in config/

Step 4: Verification
  ├─ Run targeted pytest on the modified module
  └─ Run full suite (python -m pytest -v) before handoff

Step 5: Documentation & Changelog Maintenance
  ├─ Check off completed subtask(s) in docs/ROADMAP.md ([ ] -> [x])
  ├─ Prepend new entry to Changes_logs.md
  ├─ If Changes_logs.md > 15 entries, move oldest entries to docs/Changes_logs_old.md
  └─ Update GUIDE.md if directory layout, config keys, or manifest schemas changed

Step 6: Local Commit & Handoff
  ├─ Stage and commit locally (if git repo is initialized) — DO NOT git push
  └─ Report: (1) completed slice, (2) checks/tests run, (3) next pending subtask
```

---

## 4. Daily Production SLA Invariants (6:00 PM -> 7:00 PM)

1. **Time-Window Cutoff**: News gathering filters strictly for articles published within the **last 24 hours** relative to `config/channel.yaml` timezone.
2. **Audio-First Timing**: TTS audio is always generated *before* video assembly so visual clip durations lock to exact spoken durations (no guessed timers).
3. **Minimum Visual Pacing**: Visuals (stock photo motion, branded headline cards, or stat callouts) must change every **3–6 seconds**—never hold a static image across a long paragraph.
4. **Early Upload Buffer**: Target upload completion by **6:45 PM** (as **Scheduled for 7:00 PM**) so YouTube completes HD processing and checks before viewers click.
5. **Mandatory Hinglish/Hindi Audio**: Spoken narration in every production/sample render is strictly **Hinglish/Hindi** (`hinglish_audio_en_text`, `Puck`).
