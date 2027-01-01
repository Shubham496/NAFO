# Daily Production Efficiency Plan (`docs/AGENT_EFFICIENCY_PLAN.md`)

> **Goal**: Stop AI agents from drowning in raw JSON, ad-hoc shell commands, bloated docs, and multi-minute reruns during daily video production (`6:00 PM → 7:00 PM`).  
> **Approach**: Combine **(1) deterministic CLI scripts** that eliminate manual agent work, **(2) scoped subagent delegation** that isolates heavy context, **(3) codebase/doc hygiene** that shrinks what needs to be read, and **(4) pipeline speedups** targeting the real wall-clock bottlenecks.

---

## 1. Diagnosis: What *Actually* Overwhelms Daily Runs

The codebase is large now, **but raw Python line count is only part of the problem**. Verified directly against the repo and `logs/run_logs.db` on `2027-01-01`:

### A. Codebase & Artifact Footprint

| Surface | Size | Why It Hurts Daily Production Runs |
| :--- | :--- | :--- |
| `src/` Python code | **81 files · 23,342 lines · 805.4 KB** | Debugging even one stage pulls thousands of lines across packages (`resolver.py` `942`, `cards.py` `942`, `relevance.py` `710`, `providers.py` `648`, `thumbnail.py` `630`). |
| `tests/` Python code | **22 files · 14,089 lines · 513.5 KB** | `test_visuals.py` alone is **2,664 lines (`100.3 KB`)**; `test_meta_uploader.py` is `1,706` lines. |
| `output/2027-01-01/stories.json` | **407.7 KB** | Reading raw `stories.json` dumps ~`100K+` tokens into context just to verify headlines/facts. |
| `output/2027-01-01/script.json` | **82.6 KB** | Full beat script + URLs + metadata balloons context during Human Gate #1 & visual fixes. |
| `output/2027-01-01/manifest.json` | **56.3 KB** | Only needed for a few fields (`beat_id`, `start_sec`, `duration_sec`, `provider`, `source_url`). |
| `docs/CURRENT_STATE.md` | **85 lines · 17.7 KB** | Line 73 alone is a single **2,945-char** wall of dense gotchas loaded even when irrelevant. |
| `docs/Changes_logs_old.md` | **1,456 lines · 236.8 KB** | Already excluded by rule, reinforcing why production runs should not ingest dev history. |

### B. Verified Pipeline Runtime & Failure Data (`logs/run_logs.db`)

| Stage | Runs (OK / Fail) | Avg Time | Max Time | Primary Friction |
| :--- | ---: | ---: | ---: | :--- |
| **`visuals`** | `10` (`10` / `0`) | **`437.2s`** (7.3 min) | **`1,092.8s`** (18.2 min, `2026-12-30`) | Sequential `5.0s` Gemini Vision QA pacing (`113` calls on `2027-01-01` → `565s` forced sleep floor). |
| **`social`** (post-gate) | `5` (`5` / `0`) | `274.8s` (4.6 min) | `452.5s` (7.5 min) | Exporting 10 Reels + 10 carousels. |
| **`render`** | `19` (`16` / `3`) | **`195.2s`** (3.3 min) | `349.3s` (5.8 min) | **No single-chapter re-render** — `2027-01-01` ran `render` **3 times** (`172.5s` + `153.6s` + `229.6s` = **`555.7s`**). |
| **`tts`** | `10` (`8` / `2`) | `118.3s` (2.0 min) | `230.0s` | Hidden behind `visuals` thanks to `E0` concurrency; occasional tail-duplication/split anomalies. |
| **`script`** | `15` (`7` / **`7`**) | `56.2s` | `206.0s` | **47% historical failure rate** (Devanagari, English hooks, blank/malformed Gemini JSON). |
| **`gather`** | `7` (`7` / `0`) | `23.6s` | `36.0s` | Fast and reliable. |
| **`qa`** | `16` (`16` / `0`) | `13.7s` | `27.7s` | Fast; `2027-01-01` surfaced `17` long-hold warnings (`> 5.5s`). |

### C. The Hidden Killer: The 29-Minute Agent/Manual Gap (`2027-01-01`)

From `output/2027-01-01/run.json`:
- `gather` + `script`: `09:05:20` → `09:06:28` (**1 min**)
- `tts` + `visuals`: `09:08:39` → `09:21:11` (**12.5 min**, dominated by `visuals`)
- **Gap before `render`**: `09:21:11` → `09:50:02` (**28 min 51 sec**) — and `script.json`'s SHA-256 changed (`7427ed25...` → `4c32c0d2...`), meaning manual/agent inspection, patching, ad-hoc `ffmpeg` contact sheets, and full re-renders dominated wall-clock time and context usage.

---

## 2. Five High-Leverage Improvement Pillars

```mermaid
flowchart LR
    subgraph Today["Today: Monolithic Single-Chat Production Run"]
        A1["1 Chat reads GUIDE + CURRENT_STATE\n+ Changes_logs + 408KB stories.json\n+ 83KB script.json"] --> A2["Runs full pipeline\n(visuals 12-18 min)"]
        A2 --> A3["Agent writes ad-hoc ffmpeg\ncontact-sheet commands + SQLite queries"]
        A3 --> A4["Fixes 1 beat -> re-renders\nALL 14 chapters (~3.3 min each)"]
        A4 --> A5["Context hits 60-70%\nbefore upload!"]
    end

    subgraph Target["Target: Lean Coordinator + Operator Scripts + Subagents"]
        B1["Production Chat\n(Runbook Quick Card ONLY)"] --> B2["doctor + gather/script\n+ episode digest (~2 KB)"]
        B2 --> B3["Subagent: Fact-Check\n(reads digest, not 408KB JSON)"]
        B2 --> B4["tts || visuals\n(two-tier/batched Vision QA)"]
        B4 --> B5["review_pack script\n(auto contact sheets + anomalies)"]
        B5 --> B6["Subagent: Visual QA\n(images only -> JSON fix list)"]
        B6 --> B7["patch_helper swap/resplit\n+ render --only-chapters ch_03"]
    end
```

### Pillar 1: Deterministic Scripts That Remove Work From the Agent Completely

Move repeatable episode chores out of ad-hoc shell/Python commands into typed, tested CLI helpers:

1. **`src/review_pack.py`** *(automates `AGENTS.md` Rule #22)*:
   ```powershell
   python -m src.review_pack --date 2027-01-01
   python -m src.review_pack --date 2027-01-01 --only-chapters ch_03
   ```
   - Reads `manifest.json` (using gap-aware `start_sec` when present, legacy gap accumulation only as fallback).
   - Extracts 1 mid-beat frame per beat + card-boundary transition frames, burns compact `beat_id | dur | provider | story` labels onto each tile, and stitches ~`4–6` contact sheets (`output/YYYY-MM-DD/review/sheet_01.png ...`) plus a compact `review_digest.md` (`< 3 KB`) listing fallbacks, `stat_card` numbers, long visual holds (`> 5.5s`), CPS audio outliers, and flagged `beat_XX.wav` paths.

2. **Extend [`src/patch_helper.py`](../src/patch_helper.py)** *(beyond existing `stock lookup`/`ban` and `audio resplit`)*:
   - `episode digest --date YYYY-MM-DD --stage script|visuals|qa|all` — compact Markdown table (~`80–120` lines) replacing raw reads of `stories.json` (`408 KB`), `script.json` (`83 KB`), and `manifest.json` (`56 KB`).
   - `visual swap --date YYYY-MM-DD --beat beat_12 --ban-current --reason "..." --replace-with card|<provider_key>|entity:<slug>` — atomically updates `visuals.json`, optionally marks old asset rejected in `catalog.db`, re-renders card PNG if needed, checks image-gap thresholds, and prints the exact chapter ID to re-render.
   - `script check --date YYYY-MM-DD` — pairs every number/currency/date/proper-noun claim in `script.json` with matched source snippets from `stories.json`, plus Hinglish/Devanagari/hook/pacing/blank-field checks (pairs with `F18` / `F31` / `F38`).
   - `audio anomalies --date YYYY-MM-DD` — reports only beats outside `0.66–1.65×` median CPS, suspicious trailing silence/clipping, or beats `> 5.5s`.

3. **Incremental Chapter Re-Render** (`src/assembler/render.py`, `src/pipeline/cli.py`):
   - Content-hashed chapter cache under `output/YYYY-MM-DD/render/chapters/` (hash of chapter beats, WAVs, visuals, overlays, and preset config).
   - Add `--only-chapters ch_03,ch_07` (or auto-skip unchanged chapters with `--reuse-chapters`), stream-copy `concat`, rebuild final audio mix, and run QA.
   - Turns a `3.3 min` (`195s`) full re-render into **`~15–30s`** per patch.

4. **Preflight Health Check** (`python -m src.pipeline doctor`):
   - `< 3s` check before starting 6:00 PM runs: `.env` keys (redacted), Gemini/stock provider reachability, Meta token health, stale `logs/run_logs.db` `running` rows (hinting `reconcile`), `output/` disk usage & old folders, and `run.json` resume state.

### Pillar 2: Subagent Delegation Patterns (Isolating Heavy Context)

Keep the main production coordinator chat `< 20–30%` context by delegating token-heavy inspections to short-lived subagents:

| Subagent Role | Model Tier | Exact Inputs | Returns to Coordinator | Parallelizable? |
| :--- | :--- | :--- | :--- | :--- |
| **Fact-Check Reviewer** | `research` / `flash` | `patch_helper script check` digest + matched snippets (never full `stories.json`). | Compact table of ungrounded claims, mismatched numbers, or awkward Hinglish lines. | Yes (with metadata review). |
| **Visual QA Inspector** | `flash` (or `inherit` for subtle India/civic checks) | `review/sheet_01..06.png` + `thumbnail.png` + `review_digest.md`. | Strict list: `[{beat_id, chapter, problem, suggested_action: ban|card|swap}]`. | Yes (with Audio Spot-Checker). |
| **Audio Spot-Checker** | `flash` | Only flagged `beat_XX.wav` files from `audio anomalies` (typically 0–4 clips). | Per-beat verdict (`ok` / `cut` / `repeat` / `pronunciation` + timestamp). | Yes (with Visual QA Inspector). |
| **Failure Debugger** | `inherit` | Failing stage traceback + single module path (never whole repo). | Root cause (3 lines), minimal patch proposal, or verified fix on a branch. | On-demand when a stage fails. |

> **Serialization rule**: Never let two subagents write concurrently to `run.json`, `assets/stock/catalog.db`, `logs/run_logs.db`, or `visuals.json`. Keep **reads/reviews parallel** in subagents and **mutations serialized** in the coordinator via `patch_helper`.

### Pillar 3: Slimming the Codebase & Context Surface for Agents

1. **Separate Production Chat Mode vs. Development Slice Mode** in [`.agents/skills/daily-news-runbook/SKILL.md`](../.agents/skills/daily-news-runbook/SKILL.md):
   - *Production Chat Mode*: skip `GUIDE.md`, `Changes_logs.md`, `docs/CURRENT_STATE.md`, and `src/*.py` unless a stage crashes; use only the Runbook Quick Card + CLI scripts.
   - *Development Slice Mode*: keep the existing `slice-workflow` protocol.
2. **Standard `[SUMMARY]` Stdout Blocks** across all 7 stage CLIs (`gather`, `script`, `tts`, `visuals`, `render`, `qa`, `social_export`): 5–8 lines with counts, duration, warnings count, and next command.
3. **Break Up [`docs/CURRENT_STATE.md`](CURRENT_STATE.md) Line 73 (`2,945 chars`)** into compact per-stage bullet sections so agents only read relevant gotchas.
4. **Finish Pending Modularity Splits** (`ROADMAP.md` Task `12.6b` / `12.6d`): prioritize `src/visuals/resolver.py` (`942` lines), `src/cards.py` (`942` lines), and `tests/test_visuals.py` (`2,664` lines / `100.3 KB`).

### Pillar 4: Cutting Pipeline Wall-Clock Time

Building on [`docs/tasks/TASK_efficiency.md`](tasks/TASK_efficiency.md) and [`docs/visuals_workflow.md`](visuals_workflow.md):

1. **Two-Tier Vision QA Cache** (`src/visual_qa.py`): split *intrinsic* defect verdict (`sha256(img)`: watermark/mockup/cartoon, cached forever) from *topic* verdict (`sha256(img)|norm_query`, dropping `on_screen_text` from the key so reused photos stop burning `5.0s` calls).
2. **Batched 2×2 Vision QA** (`src/visual_qa.py`, `src/visuals/resolver.py`): send `2–4` candidate thumbnails in a single labeled grid image per Gemini call — cutting `113` calls (`565s` floor) down to ~`30–40` calls (`150–200s`).
3. **Expand Curated Indian Entity Library (`F44`)**: populate `config/visual_entities.yaml` for the top ~25–30 recurring Indian institutions/landmarks to bypass stock search + Vision QA entirely.
4. **Harden `script` (47% historical failure rate)**: finish pending `F38` (`P1`), `F30` (`P2`), `F31` (`P3`), `F32` (`P2`), and `F39` (`P2`).
5. **Existing `TASK_efficiency.md` items**: `E1` (benchmark 2× Ken Burns scaling) and `E2` (concurrent RSS feed fetching).

### Pillar 5: Operational Hygiene Rules for Daily Production Chats

- Run **one fresh chat per episode** (never produce a daily video inside a long coding/debugging chat).
- **Never call `read_file` on raw `stories.json`, `script.json`, or `manifest.json`** — use `patch_helper episode digest` or targeted extraction.
- Keep the main pipeline run `--qa` without `--social`, inspect `review_pack` via a subagent, patch via `patch_helper` + `--only-chapters`, approve Gate #2, then run `social_export`.
- Chain post-patch commands (`swap` → `render --only-chapters` → `qa` → `review_pack --only-chapters`) in one turn.

---

## 3. Prioritized Implementation Matrix *(Tracked in `docs/ROADMAP.md` Phase 14)*

| Priority | Proposed Slice | Effort | Main Payoff |
| :---: | :--- | :---: | :--- |
| **`P1`** | `src/review_pack.py` (contact sheets + transition strips + `review_digest.md`) | Low–Med | Eliminates ad-hoc `ffmpeg` commands; enables Visual QA subagent. |
| **`P1`** | `patch_helper episode digest` + `visual swap` + `audio anomalies` | Low–Med | Eliminates reading `408 KB` JSONs & manual `visuals.json` edits. |
| **`P1`** | Incremental `--only-chapters` render cache (`src/assembler/render.py`) | Med | Turns `3.3 min` full re-renders into `~15–30s` patches. |
| **`P1`** | Two-tier Vision QA cache (`src/visual_qa.py`) | Low | Cuts repeated `5.0s` Vision QA calls on reused stock photos. |
| **`P2`** | Batched 2×2 Vision QA (`src/visual_qa.py`, `src/visuals/resolver.py`) | Med | Cuts `visuals` runtime ~60–70% without dropping stories. |
| **`P2`** | Production Chat Mode runbook + `CURRENT_STATE.md` line 73 split | Low | Keeps production chats lean; codifies subagent delegation. |
| **`P2`** | `python -m src.pipeline doctor` preflight check | Low | Catches missing keys, stale DB rows & disk bloat in `< 3s`. |
| **`P2`** | `patch_helper script check` (claim/number grounding digest) | Med | Replaces manual fact-check scripts before Gate #1 (`F18`/`F38`). |
| **`P3`** | Standard `[SUMMARY]` stdout blocks across all 7 stage CLIs | Low | Removes need to open JSON outputs after each stage. |
| **`P3`** | Finish `TASK 12.6b/12.6d` splits (`resolver.py`, `cards.py`, `test_visuals.py`) | Med | Cuts read/edit token cost during debugging and refactors. |
