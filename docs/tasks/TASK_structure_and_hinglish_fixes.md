# TubeProject — Structure Fixes & Hinglish Audio Migration

> **For the AI agent (Gemini / Antigravity)**: This file is a task list. Follow `AGENTS.md` and `agent.md` rules throughout:
> 1–2 subtasks per slice, commit locally (`dev` may be pushed; never push `main`), never read or print `.env`, run tests before finishing each slice,
> update `docs/ROADMAP.md` and prepend an entry to `Changes_logs.md` after each slice.
>
> **Schema authorization**: The owner explicitly authorizes the schema and doc changes listed below. Outside this file, do not change manifest schemas or refactor working code.
>
> **Verify before editing**: Docs disagree about project state (see T-A1). Inspect the real repo (`git status`, `git log -15`, file existence, `pytest -v`) and trust the code over the docs.

---

## 0. Owner Decisions (apply everywhere)

1. **Audio language is Hinglish, not pure Hindi.**
   - Hinglish = everyday spoken Hindi grammar and sentence flow, written in **Roman (Latin) script**, with common English words kept in English (e.g. *"Aaj RBI ne repo rate ko 6.5 percent par unchanged rakha hai, aur market ne positive react kiya."*).
   - No formal/Sanskritized Hindi ("shuddh Hindi") and no fully English narration.
   - Voice stays `Puck`. Fully English audio (`Kore`) is still allowed **only** when the owner explicitly asks for it in that prompt.
2. **On-screen headlines, chapter cards, stat cards and source tags stay English.**
3. **Captions show the spoken Hinglish text (Roman script)**, so words on screen match the voice. *(Assumed default. If the owner wants English captions instead, only `caption_text` generation in T-B2 changes.)*
4. New language mode name: **`hinglish_audio_en_text`** (replaces `hi_audio_en_text`). Keep `hi_audio_en_text` as a deprecated alias that maps to `hinglish_audio_en_text` with a logged warning, so old configs and old `script.json` files still load.
5. Celebrity/gossip filtering stays silent at the `config/sources.yaml` layer. Never write meta-exclusion labels onto cards or scripts.

---

## Phase A — Documentation Consistency (docs only, no code risk)

- [x] **T-A1 — Reconcile project status**
  - `GUIDE.md` says Phase 6 is complete; `agent.md` says Phase 1 is complete and Task 2.1 (`scriptwriter.py`) is next; `GUIDE.md`'s `src/` tree comment still says "to be implemented".
  - Determine the true state from the repo (which `src/*.py` and `tests/test_*.py` files exist, `pytest` count, `docs/ROADMAP.md` checkboxes).
  - Make `docs/ROADMAP.md` the **only** place that states phase/task status. Replace the long "Status:" header in `GUIDE.md` and the "Implemented vs. Pending" block in `agent.md` with a one-line pointer to the ROADMAP. Remove stale comments in the `GUIDE.md` tree.
  - **Done when**: no doc other than `docs/ROADMAP.md` claims a phase/task status; test-file counts in docs match reality.

- [x] **T-A2 — Remove duplicated invariants; fix confusing doc names**
  - Keep the invariants (zero scraped photos, source-grounded scripts, audio-first timing, human gate, secrets hygiene, language mode) **only in `AGENTS.md`**. `GUIDE.md` §5, `agent.md` §5 and `docs/architecture.md` link to it instead of restating them (a one-line summary is fine).
  - Rename `agent.md` → `docs/CURRENT_STATE.md` (commands, verified technical patterns, session-start protocol only). Update every link and the "Where do I go" table in `GUIDE.md`. Use `git mv` to keep history.
  - **Done when**: the language-mode rule is written in full in exactly one place; `grep -r "agent.md"` finds no dead links.

- [x] **T-A3 — Document the real Stage 3 contract** *(do after T-C1)*
  - `docs/architecture.md` currently says Stage 3 outputs `audio/beat_*.wav`, but the briefing preset synthesizes **per story** (to save the 10 RPD quota) and then splits into beats (the "DP silence split" in `tests/test_tts.py`).
  - Describe: per-story synthesis → silence-based split into beat WAVs → measured durations in `audio/timings.json`. State split tolerances and what happens if the number of detected segments ≠ number of beats.
  - Add `timings.json` and `narration_full.wav` to the schemas section.

---

## Phase B — Hinglish Language Mode

- [x] **T-B1 — Config, schema and constants**
  - Add `hinglish_audio_en_text` as the default language mode in `config/channel.yaml`, `src/config_loader.py` (`ChannelConfig`) and `src/schemas.py`. Implement the `hi_audio_en_text` deprecated alias (see §0.4).
  - Update the mode description everywhere it appears in code docstrings and `docs/` (after T-A2 this should mostly be one place).
  - Tests: config loads with the new default; the old value loads with a warning; unknown values still fail validation.

- [x] **T-B2 — Scriptwriter produces Hinglish narration**
  - In `src/scriptwriter.py`, update the Gemini prompt/system instruction so each beat's `narration` is natural **Roman-script Hinglish** per §0.1, still strictly grounded in `stories.json` (no invented facts, quotes or numbers; keep per-beat source attribution).
  - Include 2–3 short few-shot Hinglish examples in the prompt. Instruct: keep numbers, names, organizations and technical terms in English; keep sentences short (a beat is 3–6 seconds, roughly 10–18 words).
  - Keep on-screen fields (`visual_query`/card text, headlines, `on_screen_source`) in English.
  - Add `caption_text` per beat (see T-C3), defaulting to the Hinglish narration.
  - Tests: mocked Gemini response is validated; a validator rejects beats whose narration contains Devanagari characters (`[\u0900-\u097F]`) or is entirely English (heuristic: no common Hindi function words such as *hai, ke, ki, ka, ne, par, aur, se, mein*).

- [x] **T-B3 — Pronunciation map for Hinglish**
  - Extend `config/pronunciation.json` (`exact_replacements`) for Hinglish: acronyms (RBI, ISRO, SEBI, GDP, IPO), tickers, rupee/percent/crore/lakh phrasing, and English tech terms as the voice should say them.
  - Rule: `tts_text` is derived from `narration` via these replacements; `narration`/`caption_text` stay human-readable.
  - Tests: representative sentences map to the expected `tts_text`.

- [x] **T-B4 — TTS style prompt**
  - In `src/tts.py`, prefix synthesis requests with a style instruction such as: *"Read in a natural Indian English-Hindi (Hinglish) news-anchor style, clear, confident, moderate pace; pronounce English words in English."* Keep `Puck`, the existing `httpx.Client(timeout=30.0)` + `HttpRetryOptions(attempts=1)` fast-fail behavior, and the model fallback chain (move model names to config in T-E1).
  - Do **not** add any English-TTS fallback. If all models fail, follow the failure policy in T-F1.
  - Run **one** manually triggered real-synthesis sample (owner approval needed because of the 10 RPD quota) and save to `output/samples/sample16_hinglish.wav` for the owner to listen to. Unit tests use mocks only.

- [x] **T-B5 — Remove or justify the Devanagari rendering dependency**
  - Hinglish narration is Roman-script and on-screen text is English, so check whether any code path still renders Devanagari (headless Edge overlay). If none, remove the Edge code path and its doc mentions. If something still needs it, keep it and document exactly what; first check `PIL.features.check("raqm")` as an alternative.

---

## Phase C — Schema & Artifact Contract Fixes

- [x] **T-C1 — Per-stage output files instead of a shared `manifest.json`**
  - Stages 3 and 4 may run in parallel and must not write the same file. New outputs: `audio/timings.json` (Stage 3), `visuals/visuals.json` (Stage 4). `assembler.py` merges them into the final `manifest.json` (Stage 5) with the same fields as today.
  - Provide a read-compat path so existing `output/YYYY-MM-DD/manifest.json` runs still render.
  - Tests: running Stage 3 and Stage 4 in either order yields identical merged manifests; no stage writes another stage's file.

- [x] **T-C2 — Split polymorphic `visual_query`**
  - Replace the string-or-object `visual_query` with two explicit fields: `stock_query` (str, only for `visual_type="stock_photo"`) and `card` (object with `headline`, `stat_value`, `source_label`, only for card types). Use a Pydantic discriminated union on `visual_type`.
  - Loader accepts the old shape and converts it.

- [x] **T-C3 — Caption and on-screen text fields; schema versions**
  - Add to each beat: `caption_text` (spoken Hinglish, what karaoke captions display) and `on_screen_headline` (English, for lower-third / cards).
  - Add `schema_version` (int, start at 2) to `stories.json`, `script.json`, `timings.json`, `visuals.json`, `manifest.json`, `metadata.json`. Loaders handle version 1 (missing field) as legacy.
  - Document the `metadata.json` schema in `docs/architecture.md` (title, description, chapters, tags, language mode) — it is currently undocumented.
  - Clarify `voice_id`: it holds the prebuilt voice name (`Puck`). Rename the architecture doc's "Voice Design ID" wording accordingly, or add a separate `voice_style_prompt` field if Voice Design is truly used.

- [ ] **T-C4 — Update `docs/architecture.md` with the new contracts** *(after C1–C3)*
  - Rewrite §3 schemas and §2 flow diagram to match T-C1–C3 and T-A3. Add a "Compatibility" subsection (legacy loaders).

---

## Phase D — Caption Sync That Matches the Audio

- [ ] **T-D1 — Karaoke timing from the real speech**
  - Problem: the current RMS-envelope sync only finds speech windows, not which word is spoken when. With Hinglish `caption_text` matching the audio, timing can now be derived properly.
  - Implement in `src/assembler.py` (or a small `src/caption_timing.py`): primary method = `faster-whisper` word timestamps aligned to `caption_text` words (language `hi`, Roman output is fine; align by fuzzy matching), fallback = proportional word timing across the beat's measured speech window.
  - Keep `faster-whisper` optional (the pipeline must work without it). Highlight 2–4 word chunks as today.
  - Tests: deterministic tests for the fallback on a fixture WAV; alignment function tested with a hand-written fake word-timestamp list.

---

## Phase E — Config & Test Infrastructure

- [ ] **T-E1 — Move model names into config**
  - Add a `models:` block (script model, TTS fallback chain, optional vision model) to `config/channel.yaml` or a new `config/models.yaml`, loaded by `config_loader.py`. Replace hard-coded model strings in `scriptwriter.py`, `tts.py`, `visual_qa.py`. Update docs to say "see config" instead of repeating names.
  - Note for owner: verify model IDs against current Gemini docs; the agent must not invent or "fix" model names without checking.

- [ ] **T-E2 — Test fixtures**
  - Create `tests/fixtures/` with a tiny `stories.json`, a `script.json` (Hinglish beats), a ~1 s WAV and a couple of small PNGs. Switch `test_assembler.py`, `test_qa.py` and `test_pipeline.py` to use fixtures instead of the real, git-ignored `output/` folders. Keep fixtures small (<200 KB total) and **committed**.

---

## Phase F — Operations

- [x] **T-F1 — Failure policy for quota exhaustion**
  - Define and implement in `src/pipeline.py` + document in `.agents/skills/daily-news-runbook/SKILL.md`: when all TTS models return 429 (or any stage fails), the pipeline **stops that run cleanly**, records the failed stage and reason, prints a clear next-step message (retry after quota reset / owner decision), and never falls back to English audio. Optionally support `--resume-from <stage>`.

- [x] **T-F2 — Run-state file**
  - Write `output/YYYY-MM-DD/run.json`: per-stage status (`pending|done|failed`), start/end timestamps, artifact paths, language mode, config hash. `pipeline.py` uses it to skip completed stages and to implement "re-run `render` only".
  - Tests for resume/skip behavior with fake stage functions.

- [ ] **T-F3 — Output cleanup command**
  - Add `pipeline.py cleanup --keep-days N` (default 14) that deletes old `output/YYYY-MM-DD/` folders but **never** `output/samples/`, and requires `--yes` (dry-run by default).

---

## Phase G — Optional Layout Refactor (do last, only if the owner confirms)

- [x] **T-G1 — Group Stage 4 modules** *(split `src/visuals.py` into `src/visuals/` package: `relevance.py`, `providers.py`, `resolver.py`, `__init__.py`, `__main__.py` with full re-exports keeping `from src.visuals import ...` and `python -m src.visuals` compatible; `cards.py`, `visual_qa.py`, and `stock_catalog.py` kept standalone pending any owner request to move them)*.

---

## Suggested Slice Order

| Slice | Tasks |
| :--- | :--- |
| 1 | T-A1, T-A2 |
| 2 | T-B1, T-B3 |
| 3 | T-C2, T-C3 |
| 4 | T-B2 (scriptwriter Hinglish + `caption_text`) |
| 5 | T-C1, T-A3 |
| 6 | T-B4 (+ owner approval for 1 real TTS sample), T-B5 |
| 7 | T-D1 |
| 8 | T-E1, T-E2 |
| 9 | T-F1, T-F2 |
| 10 | T-F3, T-C4, T-G1 (if approved) |

## Per-Slice Quality Gate (Windows PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\flake8.exe src tests
.\.venv\Scripts\black.exe --check src tests
```

After each slice: tick the boxes in `docs/ROADMAP.md`, prepend a structured entry to `Changes_logs.md` (archive entries beyond 15 to `docs/Changes_logs_old.md`), and commit with a conventional message (`feat:`, `fix:`, `docs:`, `chore:`). **Pushing `dev` (`git push origin dev`) is permitted; never push `main`.**
