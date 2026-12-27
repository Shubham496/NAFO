# Critical Engineering Review

This document records the highest-impact issues found in a static review of the
pipeline structure, stage flow, reliability, and efficiency. It proposes work;
it does not claim these fixes have been implemented.

Review limits: no `.env` files were opened, no tests were run, and no runtime
benchmarks were collected.

## Must address for reliable production runs

### 1. Exclude unuploaded stories from cross-day deduplication *(Fixed in Entry 75)*

`gather.py` loads all prior `published_stories` statuses. `run_log.py` also
registers rendered stories as `approved` or `selected`, before YouTube upload.
Those rows can suppress coverage even when the prior episode was never uploaded.

**Required:** exclude `selected` and `approved` rows. Define whether an uploaded
but future-scheduled row counts as coverage, and preserve same-URL follow-ups
when an article changes status without adding a numeric figure.

**Acceptance:** tests prove that `selected` and `approved` rows do not suppress
stories, uploaded unchanged stories do, and same-URL status updates survive.

### 2. Make upload options explicit in the pipeline CLI *(Fixed in Entry 75)*

The default `all` target ends at render. `--schedule-upload` and `--publish-at`
are passed to the upload stage but do not add that stage, so they can succeed as
CLI inputs without scheduling an upload.

**Required:** either reject upload options unless `upload` is selected, or make
an explicit upload option append upload after QA and approval checks.

**Acceptance:** CLI tests cover default `all`, `--stage upload`, and upload
options, with no silent no-op and no path around QA or script approval.

### 3. Include synthesis settings in the TTS cache identity *(Fixed in Entry 75)*

The per-beat fingerprint includes text, voice, and language, but not the active
style prompt. Changing the configured prompt can silently reuse old audio and
mix delivery styles in one episode.

**Required:** include the resolved style prompt and relevant synthesis settings
in a versioned cache fingerprint so old entries invalidate predictably.

**Acceptance:** a changed style prompt causes synthesis again; unchanged inputs
reuse valid WAVs; forced synthesis still works.

### 4. Use one source of truth for beat pacing *(Fixed in Entry 75)*

The configured beat range is 3–5.5 seconds, the production prompt requests
6–8-second narration, the model schema describes 10–18 words, and QA only warns
above 15 seconds. The configured range currently does not drive generation.

**Required:** align the production prompt, schema guidance, config, and QA
thresholds with the project’s 3–6-second visual-change rule.

**Acceptance:** generation guidance and QA use the same configured range, and a
long card or photo hold produces a clear report warning or failure.

### 5. Persist per-stage state and support safe resume *(Fixed in Entry 78)*

Run logging records invocations and timings, but there is no durable stage state
or `--resume-from`. After a failure, operators must choose a stage manually.

**Required:** implement the pending Phase F run-state and resume work, recording
stage status and the artifact inputs needed to decide whether reuse is valid.

**Acceptance:** a failed stage can resume from the last valid checkpoint, changed
inputs invalidate downstream artifacts, and approval gates remain enforced.

## Should address after correctness

- Benchmark feed gathering, stock search, and rendering before optimizing. Feed
  requests and per-beat visual resolution are sequential; existing efficiency
  tasks E1–E3 already cover the relevant measurement and request-reuse work.
- Keep future module splits responsibility-based. `assembler.py`, `visuals.py`,
  and `run_log.py` each combine several concerns and exceed 1,000 lines; avoid a
  broad refactor until a focused change gives a clear boundary.
- Keep docs aligned with active behavior. *(Fixed the stale "maroon context cards" wording in `README.md` in Entry 75.)*

## Suggested order

1. Fix dedup eligibility and same-URL update detection.
2. Remove the CLI upload-option ambiguity.
3. Correct TTS cache invalidation and pacing control.
4. Add durable resume state.
5. Measure and then address the network and render bottlenecks.
