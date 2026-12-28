# Production Run Performance & Delay Review — `2026-12-28`

> **Source Conversation**: [`Start Today's Production Video`](conversation://bbc76c72-4f88-47cd-a751-6130a5d8efbc)
> **Git Anchor**: `0bf510a` (`dev`) · **Preset**: `briefing_16x9` · **Mode**: `production` (`hinglish_audio_en_text`, voice `Puck`, encoder `h264_amf`)
> **Evidence**: `transcript.jsonl`, `task-*.log`, `logs/run_logs.db`, `output/2026-12-28/run.json`, `audio/timings.json`, `visuals/visuals.json`, `qa_report.json`

---

## 1. Executive Summary

- **Total wall-clock time**: **51m 11s** (`15:04:49` → `15:56:00 IST`)
- **Human Gate #1 wait (idle)**: **24m 30s** (**47.9%** of total wall clock)
- **Active execution + AI review**: **26m 41s**
  - Clean single-pass pipeline (`gather` + `script` + `all`) would have taken **~11m 56s**
  - **Extra overhead / rework**: **~14m 45s** (**55%** of active time)
- **Final episode output**: `361.63s` (`6m 02s`), `75` beats, `12` stories, `122.8 MB`, `-15.2 LUFS` / `TP -1.3 dBFS` / `LRA 3.0 LU`, `qa_report.json`: `passed: true` (`0` errors, `9` long-hold warnings `5.54s–8.03s`).

---

## 2. Phase-by-Phase Timeline (`IST`)

| Phase | Window | Duration | Notes |
| :--- | :--- | ---: | :--- |
| Session ingest + `gather` | 15:04:49 – 15:05:25 | **0m 36s** | `gather`: `13.7s` (`126` stories) |
| `script` fail ×2 + code fix + retry | 15:05:30 – 15:08:49 | **3m 19s** | #1 `ReadTimeout` (`62.8s`), #2 `503 UNAVAILABLE` (`41.7s`), patch (`~27s`), #3 success (`44.9s`, `76` beats) |
| Audit + Human Gate #1 prep | 15:08:49 – 15:09:44 | **0m 55s** | Caught duplicate topic clustering (`4–5` distinct events across `12` slots) + `3` `stat_card` mismatches |
| **Human Gate #1 wait** | 15:09:44 – 15:34:14 | **24m 30s** | Idle waiting for owner confirmation of replacement story list |
| Curated `script` regen | 15:34:14 – 15:35:36 | **1m 22s** | Rebuilt `75` beats / `1,197` words across `12` distinct tier-1 stories (1 inline-command error) |
| **Main pipeline (`all`)** | 15:35:39 – 15:46:37 | **10m 58s** | `tts` (`155.8s`) ∥ `visuals` (`287.1s`), `render` (`189.3s`, `h264_amf`), `social` (`179.2s`) ∥ `qa` (`25.5s`) |
| AI review + DB queries + patch | 15:46:37 – 15:49:11 | **2m 34s** | 5 contact sheets + audio spot-checks; caught `7` bad visuals + Story 5 audio split |
| **Re-render + QA + full social** | 15:49:11 – 15:55:30 | **6m 19s** | `render` (`195.2s`) + `qa` (`9.4s`) + `social` (`167.3s`, all `12` stories rebuilt sequentially after QA) |
| Final verify + handoff | 15:55:30 – 15:56:00 | **0m 30s** | Verified patched sheet, `thumbnail.png`, `qa_report.json` |

---

## 3. Stage Performance vs `2026-12-27`

| Metric | `2026-12-27` (`70` beats, `7m 35s`) | `2026-12-28` (`75` beats, `6m 02s`) | Change |
| :--- | ---: | ---: | ---: |
| `gather` | `34.1s` | `13.7s` | **-60%** |
| `tts` | `225.9s` | `155.8s` | **-31%** (all `75` beats on `gemini-3.8-flash-tts`) |
| `visuals` | `462.8s` | `287.1s` | **-38%** (Task 9.4 HTTP concurrency) |
| `render` | `306.1s` (pass 1) / `247.2s` (pass 2) | `189.3s` / `195.2s` | **-38% / -21%** |
| Stage overlap saved | Sequential | `tts ∥ visuals` + `social ∥ qa` | **~3m 01s saved** |

*(Caveat: part of the `tts`/`render` reduction reflects the shorter runtime: `361.63s` vs `454.73s`.)*

### Visual Provider Breakdown (`visuals.json`)

- `pixabay`: `40`
- `unsplash`: `22`
- `local_card`: `13`

---

## 4. Root Causes of Delay & Quality Defects

1. **Duplicate event clustering in `gather` / `script` (`~25m 52s` indirect cost)**
   Auto-selection populated `12` slots from only **4–5 underlying news events** (`5×`, `3×`, `2×`, `1×`, `1×` clusters), triggering manual curation, a Human Gate #1 delay, and full script regeneration.
2. **Gemini Vision QA `503` / `429` storm (`~6m 19s` rework + `7` bad visuals)**
   All **20 of 20 logged Vision QA calls** in `task-87.log` failed:
   - `14×` `503 UNAVAILABLE`
   - `6×` `429 RESOURCE_EXHAUSTED` (hitting the `15 RPM` free-tier cap on `gemini-3.5-flash-lite`)
   Every failure fell back silently to pixel heuristics, letting `7` mislabeled/off-topic photos slip into `final.mp4` (`beat_05`, `beat_06` + `thumbnail.png`, `beat_43`, `beat_61`, `beat_65`, `beat_67`, `beat_73`). Four mislabeled assets were subsequently banned (`visual_ok = 0`) in `assets/stock/catalog.db` (`pixabay_3274777`, `pixabay_5180750`, `unsplash_AniWhid1Gu0`, `pixabay_1140760`).
3. **Full episode + all-12-story `social` rebuild on surgical patches (`6m 19s`)**
   Only `7` beat visuals and Story 5's audio split (`beat_25`–`beat_28`) changed, yet `render` re-encoded the full video (`195.2s`) and `social` rebuilt all `12` Shorts + `12` carousels (`167.3s`) sequentially after QA.
4. **Missing fallback on `ReadTimeout` / `503` in `_rewrite_hinglish_beat` (`~2m 12s`)**
   Two script attempts failed (`62.8s` + `41.7s`) before the session patched `src/scriptwriter/generation.py` inline. *(Ensure the uncommitted edits in `src/scriptwriter/generation.py` and `tests/test_scriptwriter.py` are reviewed and committed.)*
5. **Ad-hoc inline Python/SQLite errors (`~1m 30s`)**
   Four failed inline queries inspecting `catalog.db` columns and two failed `timings.json` patches (`speech_windows` written as `[start, end]` lists instead of Pydantic objects, triggering a `ValidationError` on the first re-render attempt).
6. **Duration undershoot, pacing warnings & stale chapter timestamps**
   - Runtime was **`6m 02s`** (`361.63s`, `1,197` words) vs `target_duration_minutes: 9.0` (`~540s`).
   - `9` beats exceeded `beat_max_sec: 5.5s` (`beat_16` `5.73s`, `beat_18` `6.00s`, `beat_20` `5.89s`, `beat_21` `5.54s`, `beat_25` `8.03s`, `beat_26` `5.75s`, `beat_29` `5.96s`, `beat_30` `5.54s`, `beat_32` `5.76s`).
   - `metadata.json` chapter timestamps remained pre-TTS estimates (ending `00:06:14` vs actual `00:06:02`).

---

## 5. Prioritized Recommendations

| Priority | Action | Target Files | Expected Impact |
| :--- | :--- | :--- | :--- |
| **P0** | Pace Vision QA to `≤ 12 RPM`, batch candidate thumbnails (`1` call/story), cache `visual_ok` per `(asset_id, query_tokens)`, and record `vision_qa_fallback_count` in `qa_report.json` | `src/visual_qa.py`, `src/visuals/resolver.py`, `src/qa.py` | Cuts Vision QA calls by **~80%**, avoids `429` storms, and flags heuristic fallbacks before rendering |
| **P0** | Add entity/topic-level clustering (max `1` story per core event cluster) before script selection | `src/gather.py`, `src/scriptwriter/prompts.py` | Eliminates duplicate-topic Human Gate #1 round-trips and full script regens |
| **P1** | Add `--story-ids` (or per-story input-hash cache) for incremental social export | `src/social_export.py` | Cuts single-story/few-story patch exports from `~167s` to `~30–60s` |
| **P1** | Recompute `metadata.json` chapter timestamps from actual `manifest.json` `start_sec` after render | `src/assembler/`, `src/pipeline/` | Keeps YouTube chapter links exact to the second |
| **P2** | Review & commit the inline `_scripting_model_chain` / `ReadTimeout` fallback patch (`17 passed`, `flake8` & `black --check` clean) | `src/scriptwriter/generation.py`, `tests/test_scriptwriter.py` | Locks in `503`/`ReadTimeout` resilience for future runs |
| **P2** | Add a small helper CLI/script for `catalog.db` lookup & `timings.json` beat re-split (using Pydantic models); tune per-story word target if `8–9 min` runtime is desired | `scripts/` or `src/`, `config/channel.yaml` | Eliminates ad-hoc schema errors and brings episode length closer to `target_duration_minutes: 9.0` |
