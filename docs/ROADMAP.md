# TubeProject — Phased Implementation Roadmap (ROADMAP.md)

Execute **1–2 subtasks per turn** following [`AGENTS.md`](../AGENTS.md) and `.agents/skills/slice-workflow/SKILL.md`.
Mark tasks `[x]` when verified and record each completed slice in [`Changes_logs.md`](../Changes_logs.md).

> Completed **Phases 0–7** and **Structure Fixes (Phases A–G)** were removed to keep this file compact; full history lives in git log and [`docs/Changes_logs_old.md`](Changes_logs_old.md).

---

## Phase 8: Cross-Day Story Dedup & Production Quality Hardening
- [x] **Task 8.1**: Wire `src/gather.py` to query `published_stories` (`logs/run_logs.db`) over the past 3–7 days — skip unchanged repeats (same URL or high headline similarity with no new numbers/status), while allowing genuine follow-up updates tagged `is_update: true`. Also update `src/uploader.py` / `src/pipeline.py` to mark rows `status='published'` with `youtube_video_id` after upload.
- [x] **Task 8.2**: Tighten Google News trends filtering in `config/sources.yaml` / `src/gather.py` (block fantasy-sports predictions, non-English/Hindi-only opinion feeds, and non-news domains) so tier-1 news stories are not displaced.
- [x] **Task 8.3**: Generate optional `english_text` directly in `src/scriptwriter.py` (eliminating separate post-hoc backfill) and add bounded single-beat retry when `validate_hinglish_narration` rejects an English hook or stray Devanagari fragment.
- [x] **Task 8.4**: Prefer photo-backed beats (or verified same-story photo reuse) over plain text-only `local_card`/`headline_card`/`quote_card` fallbacks in `src/visuals/` / `src/scriptwriter.py`, keeping full-screen graphics for hero `stat_card` callouts and the outro card.
- [x] **Task 8.5**: Add an automated numeric consistency check in `src/qa.py` that warns whenever a `stat_card` value disagrees with numbers in its beat's `narration`/`english_text`.
- [x] **Task 8.6**: Fix contact-sheet helper timestamping (accumulate `gap_between_beats_sec` and `gap_between_stories_sec` from `config/channel.yaml` or persist `start_sec` per beat in `manifest.json`).

---

## Phase 9: Concurrency, Modularity & Pacing Decisions *(work on branch `dev`, one small slice per turn)*
- [x] **Task 9.1**: Overlap Stage 3 (`tts`) and Stage 4 (`visuals`) concurrently in `src/pipeline.py` using `ThreadPoolExecutor(max_workers=2)` with main-thread-only `RunLogDB` logging and deterministic `("tts", "visuals")` ordering (commit `a9ad77e`; saves ~`93s` avg, up to `230s`).
- [x] **Task 9.2**: Parallelize RSS/full-text HTTP fetches in `src/gather.py` with bounded `ThreadPoolExecutor(4–6)`, returning raw results to the main thread and preserving timeouts, source attribution, 24-hour cutoff, and deterministic ranking *(mirrors [`TASK_efficiency.md`](tasks/TASK_efficiency.md) **E2**; expected `35s` → `~5–8s`)*.
- [x] **Task 9.3**: Touch-to-split remaining `>1,000`-line modules one per slice under `AGENTS.md` Rule 23 (`src/assembler/`, `src/visuals/`, `src/run_log/`, `src/theme/`, `src/scriptwriter/`, `src/tts/`, `src/pipeline/` all split into focused packages with backwards-compatible `__init__.py` re-exports and `__main__.py`).
- [x] **Task 9.4**: Add bounded HTTP concurrency (`3–4` workers) for stock searches/downloads in `src/visuals/`, keeping all `catalog.db` SQLite writes strictly on the main thread *(do after **Task 9.3** / **T-G1**)*.
- [x] **Task 9.5**: Owner decision on `max_beats_per_story` in `config/channel.yaml` — raised from `7` to `8` (`min_beats_per_story: 6`, `target_duration_minutes: 9.0`, `beat_max_sec: 5.5s`).
- [x] **Task 9.6**: Overlap `qa` with `social` (when both are enabled) and benchmark `2` workers for `social` Reels/carousel exports (currently avg `342s`, max `453s`). Keep `script` → approval gate, TTS API calls, SQLite writes, `render` → `qa` → `upload`, and uploads strictly sequential.

---

## Phase 10: `2026-12-28` Production Run & Code Audit Fixes *(consolidated; keep single canonical list here)*

> Baseline metrics (`2026-12-28`, `0bf510a`, `361.63s` / `75` beats / `1,197` words): wall clock `51m 11s` (`24m 30s` Human Gate #1 wait + `26m 41s` active; clean single-pass `~11m 56s`, rework `~14m 45s`). Normalized render time: `0.523 s/s` pass 1 vs `0.673 s/s` on `2026-12-27` (`-22.3%`), `0.540 s/s` pass 2 vs `0.544 s/s` (`-0.7%`). SLA note: starting at `6:00 PM` with `51m` elapsed misses the `6:45 PM` upload target; starting at `3:04 PM` closed the 24h news window ~3h early.

- [x] **Task 10.1 (P0 — Safety)**: Vision QA must fail closed (`src/visual_qa.py`, `src/visuals/resolver.py`, `src/schemas.py`, `src/qa.py`). Today `run_visual_qa()` returns the passing pixel-heuristic verdict on any Gemini error.
  - **Reference draft (external, not yet copied into repo)**: `C:\Users\Hp\Downloads\New folder (2)\` — [`visual_qa.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/visual_qa.py), [`resolver.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/resolver.py), [`test_vision_fail_closed.py`](file:///C:/Users/Hp/Downloads/New%20folder%20(2)/test_vision_fail_closed.py).
  - **Verdict**: add `source="vision_unavailable"` and return `approved=False` on errors. Never reuse `source="heuristic"` for this: `_passes_visual_qa()` permanently bans heuristic rejections in `catalog.db`.
  - **Gate**: a per-run `VisionGate` object, usable as a `vision_checker`, that holds pacing (5 s minimum between calls), a circuit breaker (3 consecutive failed calls, then 30 s cooldown), cache and counters.
  - **Fallback**: try `scripting.model`, then `scripting.fallback_models` (deduplicated, 3 models at most; consider reusing `_scripting_model_chain` from Task 10.6). Add an optional `model` argument to `check_visual_with_gemini()`.
  - **Cache**: `logs/vision_qa_cache.json`, keyed on image SHA-256 + normalized query + normalized `on_screen_text`. Load once per run, save atomically (`os.replace`). Check the cache before the breaker.
  - **Resolver**: `_passes_visual_qa()` returns `None` when unavailable, without banning the asset or adding it to `episode_used_ids`. On `None`, stop Step 1, skip the Step 2 remote fetch and Step 3 re-check, and go to same-story reuse or `local_card`.
  - **Audit**: `audit_stock_catalog()` never bans on unavailable and returns an `unavailable` count; `passed` excludes it. Update the exact-dict assertion in `tests/test_cards_and_qa.py` line 364.
  - **Reporting**: add optional `vision_qa_checked`, `vision_qa_cache_hits` and `vision_qa_unavailable_count` to `VisualsManifest` (`src/schemas.py`); surface them in `qa_report.json` with a warning when unavailable > 0. Log each successful check at `INFO`.
  - **Tests** (`tests/test_visual_qa_fail_closed.py`): `503` falls back to the next model; full outage rejects and stops calling after 3 failures; cache survives a new gate and differs by headline; audit and resolver ban nothing; resolver makes one check per beat during an outage and no remote fetch.
  - **Known limits**: the headline in the cache key means it mainly helps reruns of the same episode. During an outage on a new episode, many photo beats become cards.
  - **Verify on a real run**: Stage 4 duration with pacing against the 7 PM SLA.
  - **Diagnostic**: only failures were logged before, so the 20 logged entries are not the total call count. Check locally why 3 of the 7 bad images were never banned.
  - **Done when**: no unverified stock photo reaches a video while Vision QA is enabled, and an outage bans nothing.

- [x] **Task 10.2 (P0 — Speed/SLA)**: Build social exports only after Human Gate #2.
  - `all` runs `social` only when `--social` is passed (`src/pipeline/__init__.py:188-189`), so no pipeline restructuring is needed.
  - In `.agents/skills/daily-news-runbook/SKILL.md` and `AGENTS.md`: the main run uses `--qa` without `--social`; after visual review and sign-off, run `python -m src.social_export --date YYYY-MM-DD`.
  - Keep the `social` ∥ `qa` pairing and its test in `tests/test_pipeline.py` for callers who pass both flags.
  - **Done when**: the runbook cannot produce social files before sign-off. Expected saving: about `2.5–3 min` per pass.

- [x] **Task 10.3 (P0 — Dedup)**: Stop one event filling multiple episode slots (current cap: **10 stories**).
  - **Diagnose first**: from `output/2026-12-28/stories.json`, label the historically selected `12` stories by event and print pairwise `title_similarity` scores. The threshold is `0.62`, only titles are compared, and each candidate is compared only with a cluster's first story.
  - **Check this suspect**: trend searches add several articles per topic, and Indian trend items get a `+6.0` rank boost (`src/gather.py:444-572`). See how many of the selected stories share a `trending_topic`.
  - **Fix inside `cluster_and_rank_stories()`** (no second layer): try stopword removal, shared names and numbers from title + summary, and comparison with all cluster members. If token rules cannot separate the real cases, replace the matcher with one Gemini call that groups the top 40 candidates by event, falling back to the current matcher on API errors.
  - Do not change `title_similarity()` itself: cross-day dedup (`src/gather.py:644`) also uses it. Lowering the threshold alone is not enough.
  - **Tests** (`tests/test_gather.py`): save the real `2026-12-28` headlines as a fixture; assert each event ends up in one cluster, and similar-sounding different events stay apart.
  - **Done when**: the `2026-12-28` input yields **10 distinct events** (respecting the current 10-story episode cap).
- [x] **Task 10.4 (P1 — Incremental Social)**: Add `--story-ids` (or per-story input-hash caching) to `src/social_export.py` so patching `1–5` stories takes `~30–60s` instead of rebuilding all `12` Shorts + `12` carousels (`167s`).
- [x] **Task 10.5 (P1 — Exact Chapters)**: Recompute `metadata.json` chapter timestamps from persisted `manifest.json` `start_sec` after render (fixes pre-TTS drift: `00:06:14` vs actual `00:06:02`).
- [x] **Task 10.6 (P2 — Commit Resilience Fix)**: Review and commit the existing unstaged `_scripting_model_chain` / `ReadTimeout` fallback patch in `src/scriptwriter/generation.py` + `tests/test_scriptwriter.py` (`17 passed`, `flake8`/`black` clean) with a `Changes_logs.md` entry.
- [ ] **Task 10.7 (P2 — Pacing & Duration Target)**: Decide whether to keep `~5–7 min` episodes or adjust `target_duration_minutes: 9.0` for **10 stories** per episode (`config/channel.yaml` `stories_per_episode`, `src/config_loader.py` `le=10`, and `src/qa.py` `max_stories` cap are now updated to `10`). Enforce or tighten `beat_max_sec: 5.5s` handling (`beat_25` remained `8.03s` after Story 5 re-split; `9` beats warned `> 5.5s`).
- [x] **Task 10.8 (P2 — Patch/Review Helper)**: Add a small reusable CLI/helper for `assets/stock/catalog.db` lookup/ban and `timings.json` beat re-splitting using Pydantic `SpeechWindow` models (eliminates ad-hoc SQLite column guessing and `ValidationError` retries).
- [x] **Task 10.9 (P2 — Doc Consistency)**: (a) Align `AGENTS.md` Lifecycle Step 4 with Rule 11 (targeted `pytest` vs full `pytest -v` before every handoff); (b) update `docs/CURRENT_STATE.md` line 66 from "batch narration per story" to `single_batch` (up to `18` beats / `1,800` chars; `2026-12-28` used `5` API calls, fitting under `10 RPD`); (c) clarify `true_peak_db: -1.0` (QA threshold) vs `-1.5 dBTP` headroom / `-1.2 dB` limiter pre-AAC in `src/assembler/audio.py` and `±3.5 LUFS` QA tolerance in `src/qa.py`.
- [x] **Task 10.10 (P1 — Portable Fonts)**: Make cards and tests independent of Windows fonts.
  - Added OFL-licensed `assets/fonts/JetBrainsMono-Bold.ttf` (`v2.304`) and `assets/fonts/Merriweather-BoldItalic.ttf`, removed all Windows font fallbacks from `config/theme.yaml` active roles/presets, and allowed temp `project_root` callers in `resolve_font_path()` (`src/theme/models.py`) to fall back to bundled repo fonts when `system_font_dirs is None`.
  - **Verification**: Full Windows suite `142 passed, 27 warnings in 23.85s` + `test_all_theme_presets_resolve_bundled_fonts_without_system_dirs` passing with `system_font_dirs=[]` across all 6 presets and temp `project_root` *(re-run on Linux when convenient to confirm zero remaining OS-specific failures)*.
- [x] **Task 10.11 (P2 — Stage 4 Cross-Beat Speed, after 10.1)**: Profiled `2026-12-28` (`75` beats, `287.06s` total): card rendering `0.90s`, local FTS5 + filter `0.37s`, sample remote search `0.50–0.91s`/beat & top-1 download `0.18–0.92s`/beat (`~58s` est. max; Vision QA dominates `~79%` with `VisionGate`'s 5s pacing floor). Added deterministic cross-beat remote search prefetching strictly for local-miss beats in `src/visuals/resolver.py` (keeping `catalog.db`, selection, rate limits, and file writes on the main thread).
  - **Verification**: `test_cross_beat_remote_prefetch_is_concurrent_skips_local_hits_and_deterministic` + 8-beat benchmark (`max_workers=1` `9.347s` → `max_workers=4` `2.665s`, **3.51× faster**, exact deterministic parity).
