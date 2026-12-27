# Efficiency Improvement Tasks

These tasks come from a static review of the pipeline. Measure baseline runtime
before changing performance-sensitive code. Complete at most 1–2 subtasks per
turn and record results in the project changelog.

## High priority

- [x] **E0 — Overlap `tts` and `visuals` stages**
  - Implemented `_run_tts_and_visuals_concurrent` in `src/pipeline.py` (commit `a9ad77e`, branch `dev`) with `ThreadPoolExecutor(max_workers=2)` and main-thread-only `RunLogDB` writes. Saves ~`93s` avg (up to `230s`) on full daily runs.

- [ ] **E1 — Benchmark render scaling**
  - Measure chapter render time and peak memory for the 2× zoom input scaling in
    `src/assembler/render.py` (split from `src/assembler.py` in commit `3935040`). Compare smaller intermediate sizes on representative
    16:9 and 9:16 chapters.
  - Keep a change only if visual quality, motion, timing and output dimensions
    remain acceptable. Record hardware, encoder and timings.

- [ ] **E2 — Fetch feeds concurrently** *(tracked in `docs/ROADMAP.md` Task 9.2)*
  - Add bounded concurrency to feed fetching in `src/gather.py`, retaining
    timeouts, source attribution, the 24-hour cutoff and deterministic ranking.
  - Test slow and failing feeds with mocked responses. Compare gather time and
    resulting stories against the sequential baseline.

- [ ] **E3 — Reduce repeated stock searches** *(pair with `docs/ROADMAP.md` Task 9.3/9.4)*
  - Inspect provider and query fallback requests in `src/visuals.py`. Cache
    equivalent searches within a run and stop when sufficient relevant
    candidates are available.
  - Test request counts, relevance, rate-limit handling, asset diversity and
    visual QA. Preserve local-first selection and attribution.

## Medium priority

- [ ] **E4 — Reuse validated speech timings**
  - Avoid recalculating speech windows for unchanged cached WAVs in `src/tts.py`.
  - Invalidate timings when audio or detection settings change. Test cache hits,
    changed audio and missing or invalid cache data.

- [ ] **E5 — Reduce duplicate-story comparisons**
  - Cache normalized titles and evaluate a candidate index before expensive
    similarity checks in `src/gather.py`.
  - Compare clusters and ranking with the existing implementation on fixed
    fixtures, including near-duplicate titles. Measure comparison counts.

- [ ] **E6 — Profile silence splitting**
  - Measure the nested dynamic-programming loops in `src/tts.py` on realistic
    long narration batches. Correct the complexity description if needed.
  - Optimize only if profiling shows a material bottleneck. Verify cut positions,
    speech preservation and short-buffer behavior against existing tests.

## Verification

Run targeted tests during each slice, then `python -m pytest -v` using the
project virtual environment. Preserve Hinglish narration, human approval,
stage contracts and copyright-safe visual sourcing. Record measured gains and
any quality trade-offs before checking off a task.
