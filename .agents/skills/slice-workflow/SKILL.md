---
name: slice-workflow
description: >-
  Use this skill when implementing features, fixes, or refactors on TubeProject to ensure
  bounded 1-2 subtask execution, test verification, and synchronized Changes_logs.md updates.
---

# TubeProject Incremental Slice Workflow

1. **Read First**: Inspect [`GUIDE.md`](../../../GUIDE.md) (for exact file locations) and the top of [`Changes_logs.md`](../../../Changes_logs.md) (latest 15 entries only).
2. **Pick 1–2 Subtasks**: Open [`docs/ROADMAP.md`](../../../docs/ROADMAP.md), select the next 1–2 unchecked `[ ]` subtasks, and state the slice scope explicitly.
3. **Edit Surgically**: Implement cleanly in `src/` with `<50`-line edit blocks and keep modules focused (~500-line soft cap, `AGENTS.md` Rule #23). Keep secrets in `.env` and tuning parameters in `config/`.
   - **Efficiency check (`AGENTS.md` Rule #24)**: Before finishing a new feature/CLI, confirm it emits compact `[SUMMARY]` output (`src/cli_summary.py`), offloads repeatable ops/digests instead of dumping large JSON, caches or supports incremental reruns where work is expensive, batches multimodal/LLM calls safely, and validates offline before spending paid API calls.
4. **Verify**: Run targeted `pytest` tests **only** for the modified modules/contracts; ignore unrelated tests whose code was not touched. Run the full suite (`python -m pytest -v`) only for shared core changes or when explicitly requested.
5. **Document & Roll Logs**:
   - Mark completed items `[x]` in `docs/ROADMAP.md`.
   - Prepend a structured entry to `Changes_logs.md`.
   - If `Changes_logs.md` has more than 15 entries, move the oldest entry to `docs/Changes_logs_old.md`.
   - Update `GUIDE.md` if file paths, schemas, or configs changed.
6. **Commit & Branch Push Policy**: Commit locally with a conventional message (`feat:`, `fix:`, `docs:`) and automatically push `dev` (`git push origin dev`) without asking once checks pass; never push `main` unless explicitly instructed.
