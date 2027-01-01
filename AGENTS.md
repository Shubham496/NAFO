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
> 4. **Branching, `P0` Gate & Push Boundary**: Implement all improvements on a dedicated branch first (branched from `dev`), verify, and **merge into `dev` first**. Never merge `dev` into `main` while any `P0` task is pending in `docs/ROADMAP.md`. AI agents may **automatically push `dev`** (`git push origin dev`) after verified commits **without asking**. **NEVER push to `main`** (or force-push) unless explicitly instructed by the project owner.
> 5. **Changelog window**: Record each meaningful slice in `Changes_logs.md` (keep rolling 15 entries; archive older entries to `docs/Changes_logs_old.md`).
> 6. **News & Copyright Safety**: Never scrape copyrighted news-article photos and never auto-publish unverified facts.
> 7. **Mandatory Hinglish/Hindi Audio (Hardline Rule)**: Every generated video MUST use **Hinglish/Hindi voiceover** (`hinglish_audio_en_text`, `Puck`; `hi_audio_en_text` accepted as deprecated alias) unless the owner explicitly instructs otherwise. Never default or fall back to English TTS.
> 8. **Context Window Alert**: Inform the user once the conversation's context window is ~60–70% full and recommend starting a new chat so quality never degrades.
> 9. **Prevent Repeat Issues**: Whenever a system bug or issue is fixed in any chat, preserve the fix with a regression test (when code-testable), record the root cause in `Changes_logs.md`, and note any recurring gotcha in `docs/CURRENT_STATE.md` (or `AGENTS.md`) so future chats never reintroduce it.
> 10. **Mandatory AI Video Review (Lowest-Token Method)**: Before presenting any generated video to the user, review it using **beat-level keyframe contact sheets** (`ffmpeg`: 1 mid-beat frame per beat + transition boundaries) + `thumbnail.png` + `qa_report.json` (plus targeted audio/clip checks when needed) rather than watching full 1 FPS video or all `chapter_*.mp4` clips separately.
> 11. **Efficiency-by-Design for New Code**: Every new feature, stage, or CLI must minimize runtime, API cost, and agent context — emit compact `[SUMMARY]` output (`src/cli_summary.py`), cache/reuse unchanged work, batch multimodal/LLM calls safely, validate offline before spending paid API calls, and offload repeatable ops to CLI helpers (Rule #24).

---

## 1. The Golden Rules for AI Agents

1. **Read `GUIDE.md` before starting development**: Understand the directory map, pipeline contracts, and resource locations before searching or editing files.
2. **Read only the latest 15 entries in `Changes_logs.md`**: Familiarize yourself with recent changes without bloating your context window.
3. **Do not read `docs/Changes_logs_old.md` unless historical context is required**: Only consult the archive when debugging legacy decisions or tracing older implementations.
4. **Inspect actual files before assuming**: Verify existing function signatures, config keys, and schema definitions directly; never guess from memory.
5. **Check Git status before modifying anything**: Run `git status` at the start of a coding session (once git is initialized) to verify a clean working tree.
6. **Execute work in bounded, incremental slices (Max 1–2 subtasks per turn)**: When working through `docs/ROADMAP.md`, implement only **1 or 2 cohesive subtasks**, verify them, update tracking/changelogs, and stop for review. **Every task and subtask added to `docs/ROADMAP.md` must include a priority indicator (`P0`, `P1`, `P2`, `P3`, etc.).**
7. **Keep pipeline stages decoupled**: Respect stage boundaries (`gather` -> `script` -> `tts` -> `visuals` -> `render` -> `qa/upload`) via explicit JSON manifests in `output/YYYY-MM-DD/`.
8. **Avoid unnecessary refactoring**: Do not rename working modules or alter stable manifest schemas unless explicitly requested.
9. **Never delete working functionality without approval**: Preserve working stages, configs, and test coverage.
10. **Keep edits surgical and compact (`<50` lines)**: Read exact line ranges before editing and avoid massive monolithic rewrites.
11. **Targeted test gate**: Run `pytest` **only** for the modules/tests affected by your changes (plus shared callers/contracts if changed). Ignore/skip unrelated test files whose code was not touched. Run the full suite (`python -m pytest -v`) only when shared core configs/schemas change or when explicitly requested.
12. **Never expose credentials or API keys**: Keep secrets strictly in `.env`. Never hardcode, log, or commit `GEMINI_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, or YouTube OAuth tokens.
13. **Never commit rendered media or temp caches**: `output/`, `assets/cache/`, `*.mp4`, `*.wav`, and `*.mp3` stay git-ignored.
14. **Update `Changes_logs.md` after every meaningful change**: Use the standardized entry format (`Feature Added / Modified`, `Files Affected`, `Breaking Changes`, etc.). Record **code, schema, config, and project-structure changes only** — never log daily episode news headlines or story summaries in `Changes_logs.md` (those belong strictly in `logs/run_logs.db` `published_stories`).
15. **Maintain the 15-entry rolling window**: Whenever `Changes_logs.md` exceeds 15 entries, move the oldest entries into `docs/Changes_logs_old.md` preserving full details.
16. **Strict News Fact-Grounding**: Scripts must only state facts present in the fetched source articles for that day's run, with explicit source attribution per beat. Never invent quotes, numbers, dates, or causal claims.
17. **Strict Copyright-Safe Visuals**: Never download or embed photos scraped from news websites (Reuters, AP, Getty, AFP, etc.). Use only licensed stock APIs (Pexels/Pixabay/Unsplash), verified public-domain/CC assets, or locally rendered branded graphics.
18. **Mandatory Hinglish/Hindi Narration (Hardline Rule)**: All generated videos MUST have **Hinglish/Hindi spoken audio** (`language_mode: "hinglish_audio_en_text"`, voice `Puck`, paired with English on-screen cards/headlines/captions; `hi_audio_en_text` is kept as a deprecated alias with a logged warning). Never generate English voiceover or fall back to an English local voice unless the user explicitly asks for English audio in that request.
19. **No Celebrity News & Clean On-Screen Copy**: Filter out celebrity/gossip items during gathering/selection (`config/sources.yaml`); never write meta-exclusion labels (e.g., *"no celeb news"*) in video cards or narration.
20. **Proactive Context Window Warning (60–70% Threshold)**: Monitor session length and proactively inform the user when your context window reaches ~60–70% capacity, advising them to start a new chat (or compact) before continuing long multi-slice work.
21. **Fix Once, Never Regress (Persistent Issue Prevention)**: Whenever a bug, failure mode, or system issue is discovered and fixed during *any* chat, lock the lesson in permanently so it cannot recur in future chats: (a) add or update a regression test in `tests/` when the issue is code-testable, (b) document the root cause and fix under `Bugs Fixed` in `Changes_logs.md`, and (c) record any durable constraint, workaround, or pitfall in `docs/CURRENT_STATE.md` (or as a rule in `AGENTS.md` if it governs agent behavior). Before modifying related modules in later chats, review those recorded fixes and avoid reverting or reintroducing them.
22. **Mandatory Pre-Handoff AI Video Review (Lowest-Token Strategy)**: From now on, every generated video must be visually reviewed by the agent **before** reporting it as ready to the user. Use the lowest-token complete strategy: (a) extract beat-level keyframe **contact sheets** via `ffmpeg` (1 mid-beat frame per beat + key transition boundaries) and inspect them plus `thumbnail.png` and `qa_report.json` via `read_file` (~80–95% fewer visual tokens than 1 FPS full video); (b) **never** watch all `chapter_*.mp4` parts separately for a full first pass (same summed duration as `final.mp4`, extra per-call overhead, and no audio stream — watching `final.mp4` once is cheaper than all parts combined); (c) use an individual `chapter_XX.mp4` clip **only** for targeted re-review after regenerating that single chapter; and (d) spot-check audio (`read_file` on `narration_full.wav` or flagged `beat_XX.wav` files) whenever pronunciation, sync, or clipping needs ear verification.
23. **~500-Line Module Soft Cap & Touch-to-Split**: Keep Python modules focused on one concern (~400–500 lines soft cap). Do **not** append new unrelated features or checks to a `1,000+` line file — when touching a bloated module for non-trivial work, split one module per slice into a sibling package with `__init__.py` re-exports (and `__main__.py` if runnable via `python -m`) so existing imports, CLI commands, and tests stay compatible.
24. **Efficiency-by-Design for New Code (Runtime, API Cost & Agent Context)**: Whenever adding new code, features, stages, or CLIs, design for efficiency following the reusable patterns in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and [`docs/AGENT_EFFICIENCY_PLAN.md`](docs/AGENT_EFFICIENCY_PLAN.md): (a) **offload repeatable ops & deterministic checks** to typed CLI helpers returning compact digests (e.g., `src/review_pack.py`, `src/episode_ops.py`, `src/doctor.py`, `src/script_check.py`) rather than making agents read large raw JSON/logs or run ad-hoc shell scripts; (b) **emit compact `[SUMMARY]` stdout blocks** via `src/cli_summary.py` on new stage/operator CLIs instead of verbose dumps; (c) **cache & support incremental reruns** with atomic content/key-hashed caches (e.g., `logs/vision_qa_cache.json`) and partial-rerun flags (e.g., `--reuse-chapters` / `--only-chapters` in `src/assembler/chapter_cache.py`) so unchanged API or render work is never recomputed; (d) **batch multimodal/LLM calls** where safe (e.g., `2×2` grids in `src/visual_qa_batch.py`) with fail-closed per-item isolation and fast rate-limit skip propagation; and (e) **fail closed offline before paid API calls** (validate inputs, guards, and preconditions locally first, e.g., `_guard_existing_script()`).

---

## 2. Non-Negotiable Git & Publishing Boundaries

> [!CAUTION]
> **REPOSITORY & PUBLISHING GUARDRAILS**:
> 1. **Git Push Policy**: AI agents may **automatically push/publish the `dev` branch** (`git push origin dev`) without asking once verified changes are committed with conventional commit messages (`feat:`, `fix:`, `docs:`, `chore:`). AI agents must **NEVER** push directly to `main` (or force-push any branch) unless explicitly instructed by the project owner.
> 2. **Branching & `P0` Merge Gate**: Keep `main` as the stable, revert-safe anchor and `dev` as the integration branch. **All improvements must be implemented on a separate branch first** (branched from `dev`, e.g. `feat/...`, `fix/...`, `chore/...`), verified, and **merged into `dev` first** before pushing `dev`. **Do NOT merge `dev` into `main` if there are any pending (`[ ]`) `P0` tasks** in `docs/ROADMAP.md` — clear all `P0` tasks and verify before promoting `dev` to `main`.
> 3. **YouTube Publishing Gate**: Automated pipelines may prepare drafts, metadata, thumbnails, or **private/scheduled** uploads (when explicitly configured), but **must never auto-publish publicly** without passing the human QA checkpoint.

---

## 3. Standard Development Lifecycle (Single-Slice Work Unit)

```text
Step 1: Slice Scoping
  ├─ Inspect docs/ROADMAP.md to find the next pending task(s)
  ├─ Select strictly 1–2 pending subtasks and state them explicitly
  └─ Do NOT run ahead to later subtasks in the same turn

Step 2: Context Ingest & Baseline Check
  ├─ Read GUIDE.md Resource Map + latest entries of Changes_logs.md
  ├─ Inspect only the files relevant to the scoped slice
  └─ Check git status and run targeted baseline tests (once tests exist)

Step 3: Surgical Implementation
  ├─ Follow stage boundaries in src/ and schemas in docs/architecture.md
  ├─ Keep edit blocks compact (<50 lines)
  ├─ Apply efficiency-by-design (Rule #24): compact CLI summaries, caching/reuse, batching & offline pre-checks
  └─ Ensure secrets stay in .env and configs stay in config/

Step 4: Verification
  ├─ Run targeted pytest on modified modules/tests (plus shared callers/contracts)
  └─ Run full suite (python -m pytest -v) only for shared core configs/schemas or when requested

Step 5: Documentation & Changelog Maintenance
  ├─ Check off completed subtask(s) in docs/ROADMAP.md ([ ] -> [x])
  ├─ Prepend new entry to Changes_logs.md
  ├─ If Changes_logs.md > 15 entries, move oldest entries to docs/Changes_logs_old.md
  └─ Update GUIDE.md if directory layout, config keys, or manifest schemas changed

Step 6: Merge to `dev`, Push `dev` & Handoff
  ├─ Commit verified work on the dedicated feature/improvement branch (never directly on `main`)
  ├─ Merge the branch into `dev` first and automatically push `dev` (`git push origin dev`) — NEVER push `main`
  ├─ Do NOT merge `dev` into `main` while any `P0` task remains pending (`[ ]`) in `docs/ROADMAP.md`
  └─ Report: (1) completed slice, (2) checks/tests run, (3) next pending subtask
```

---

## 4. Daily Production SLA Invariants (6:00 PM -> 7:00 PM)

1. **Time-Window Cutoff**: News gathering filters strictly for articles published within the **last 24 hours** relative to `config/channel.yaml` timezone.
2. **Audio-First Timing**: TTS audio is always generated *before* video assembly so visual clip durations lock to exact spoken durations (no guessed timers).
3. **Minimum Visual Pacing**: Visuals (stock photo motion, branded headline cards, or stat callouts) must change every **3–6 seconds**—never hold a static image across a long paragraph.
4. **Early Upload Buffer**: Target upload completion by **6:45 PM** (as **Scheduled for 7:00 PM**) so YouTube completes HD processing and checks before viewers click.
5. **Mandatory Hinglish/Hindi Audio**: Spoken narration in every production/sample render is strictly **Hinglish/Hindi** (`hinglish_audio_en_text`, `Puck`).
6. **Story Count Cap**: Publish **10 stories** per daily production episode (no more than 10 stories published per episode).
7. **Post-Gate Social Exports**: Run the main daily pipeline with `--qa` and **without** `--social` (`python -m src.pipeline all --qa --date YYYY-MM-DD`). Only export Reels/Shorts and IG carousels (`python -m src.social_export --date YYYY-MM-DD`) **after** AI visual review and Human Gate #2 sign-off (explicit `--social` remains available for callers who intentionally pass both flags).
