# Recent Development History (Changes_logs.md)

This file contains the **latest 15 meaningful development entries** for **TubeProject**.
Older entries beyond the latest 15 are moved to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) so AI agents do not fill their context window reading legacy history.

---

## [Entry 131] - 2027-01-01 (Close Phase 13 Task 13.1 `P0`: Verified Account Recovery & Cleared `P0` Gate)
- **Feature Added / Modified**:
  - Closed **Task 13.1 (`P0`)** in [`docs/ROADMAP.md`](docs/ROADMAP.md) after confirming the `2026-12-31` outage was a temporary Meta account pause (no `META_PAGE_ACCESS_TOKEN` regeneration required).
  - Read-only live verification passed (`GET /content_publishing_limit` HTTP `200`, `quota_usage=20/100`, `IG_ME` HTTP `200`, R2 media HTTP `200`, `2027-01-01` publishing resumed cleanly through `17:00 UTC`). Per owner decision, left all 13 failed `2026-12-31` items untouched on R2 to age out under automatic retention (`7d` media / `30d` record).
  - Archived `[Entry 116]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved). Zero pending `P0` tasks remain in `docs/ROADMAP.md`.
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (docs/roadmap closure only).
- **Bugs Fixed**: None (live recovery confirmed; code fix shipped in `[Entry 130]`).
- **Breaking Changes**: None (note: `main` still awaits explicit owner approval to merge `dev` → `main` so GitHub Actions picks up `[Entry 128]` and `[Entry 130]`).

---

## [Entry 130] - 2027-01-01 (Phase 13 Task 13.1 Code Fix: Log Redacted Meta Graph API Error Bodies)
- **Feature Added / Modified**:
  - Added `_MAX_ERROR_BODY_CHARS = 1000` and `_format_error_detail(exc, secret="")` in [`src/meta_uploader/models.py`](src/meta_uploader/models.py) to redact secrets and append collapsed HTTP response bodies (`| response=...`) for `httpx.HTTPStatusError` without duplicating when already attached.
  - Added `_raise_for_graph_status(resp, secret="")` in [`src/meta_uploader/graph.py`](src/meta_uploader/graph.py) (replacing all 10 raw `resp.raise_for_status()` calls across Facebook and Instagram API calls) using `from None` so tracebacks never expose unredacted token URLs while preserving `httpx.HTTPStatusError`, `.request`, and `.response`.
  - Switched the Graph API / scheduling / publishing `except` handlers in [`src/meta_uploader/queue.py`](src/meta_uploader/queue.py) from `_redact_secret(str(exc), ...)` to `_format_error_detail(exc, ...)` so even raw `HTTPStatusError` exceptions from outside `graph.py` surface redacted response bodies in logs and `social_queue.json`.
  - Added regression tests `test_graph_api_http_error_includes_redacted_response_body` and `test_format_error_detail_appends_body_for_raw_http_status_error` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py).
  - Checked off the code-fix sub-item of **Task 13.1 (`P0`)** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (owner `META_PAGE_ACCESS_TOKEN` regeneration and R2 recovery remain `[ ]`), noted the gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 115]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/models.py`, `src/meta_uploader/graph.py`, `src/meta_uploader/queue.py`, `tests/test_meta_uploader.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Internal helpers `_format_error_detail()` (`models.py`) and `_raise_for_graph_status()` (`graph.py`); `models.py` now imports `httpx` (already part of minimal CI deps in `.github/workflows/social_publish.yml`).
- **Bugs Fixed**:
  - Generic `httpx.HTTPStatusError` messages (e.g., `400 Bad Request`) previously hid Meta Graph API JSON error payloads (`error.type`, `error.code`, `error.message`, `fbtrace_id`) during CI failures like `OAuthException` code `190`.
- **Breaking Changes**: None (note: `dev` → `main` remains blocked until Task 13.1's owner token refresh and R2 recovery sub-items are completed).

---

## [Entry 129] - 2026-12-31 (Roadmap: Add Phase 13 Task 13.1 `P0` for Meta Token `OAuthException` 190 & Error Logging)
- **Feature Added / Modified**:
  - Added **Phase 13 / Task 13.1 (`P0`)** to [`docs/ROADMAP.md`](docs/ROADMAP.md) tracking the active `Instagram Scheduled Publisher` outage (`OAuthException` code `190` on `META_PAGE_ACCESS_TOKEN`), redacted Graph API error-body logging in `src/meta_uploader/`, and R2 recovery for the 7 failed `2026-12-31` items.
  - Because **Task 13.1** is a pending `P0`, `dev` → `main` merges are now blocked per `AGENTS.md` until resolved.
  - Archived `[Entry 114]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (roadmap/tracking update only).
- **Bugs Fixed**: None (root cause diagnosed and tracked as `P0`: Meta `OAuthException` code `190` missing Page permissions; R2 media verified HTTP `200`).
- **Breaking Changes**: None.

---

## [Entry 128] - 2026-12-31 (Fix CI `publish-due` Crash: Lazy-Import `src.video_review` in `src/meta_uploader/cli.py`)
- **Feature Added / Modified**:
  - Moved `from src.video_review import require_video_review_signoff` from module top level into the `schedule` branch of [`src/meta_uploader/cli.py`](src/meta_uploader/cli.py) (matching the existing lazy `from src.social_export import SocialExportReport`).
  - Added regression test `test_meta_uploader_import_stays_within_minimal_ci_deps()` in [`tests/test_meta_uploader.py`](tests/test_meta_uploader.py) verifying in a fresh subprocess that importing `src.meta_uploader` and parsing `publish-due --dry-run` never imports `feedparser`, `bs4`, `google.genai`, `imageio_ffmpeg`, `src.gather`, `src.qa`, `src.video_review`, or `src.social_export`.
  - Recorded the durable minimal-CI-dependency constraint in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 113]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/meta_uploader/cli.py`, `tests/test_meta_uploader.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: None (`publish-due` now stays strictly within `.github/workflows/social_publish.yml`'s 6 minimal packages; `schedule` still enforces Gate #2 unchanged).
- **Bugs Fixed**:
  - GitHub Actions **Instagram Scheduled Publisher** (`publish-due`) crashed with `ModuleNotFoundError: No module named 'feedparser'` because `src/meta_uploader/cli.py` eagerly imported `src.video_review` -> `src.gather` (`feedparser`, `bs4`, `google-genai`) and `src.qa` (`imageio-ffmpeg`) at module load time, even though `publish-due` never calls `require_video_review_signoff()`.
- **Breaking Changes**: None (note: GitHub Actions runs from `main`, so `dev` must be merged to `main` for scheduled runs to pick up the fix).

---

## [Entry 127] - 2026-12-31 (Phase 12 Task 12.6a: Split `src/gather.py` into `src/gather/` Package)
- **Feature Added / Modified**:
  - Split [`src/gather.py`](src/gather/) (`1,185` lines) into a cohesive sibling package following `AGENTS.md` Rule 23 (all submodules `<360` lines):
    - `src/gather/fetching.py` (`237` lines): HTTP fetch helper, timezone/timestamp parsing, HTML cleanup, article text extraction, similarity scoring, and keyword/domain/script filters.
    - `src/gather/trends.py` (`353` lines): `TrendingTopic`, trends24 HTML & Google Trends RSS parsers, `fetch_trending_topics()`, story matching, and trend news search.
    - `src/gather/clustering.py` (`260` lines): `_EventClusterGroup`, `_EventGroupingResponse`, Gemini event grouper, and `cluster_and_rank_stories()`.
    - `src/gather/dedup.py` (`124` lines): `load_recent_published_stories()` and `apply_cross_day_dedup()`.
    - `src/gather/cli.py` (`289` lines): `gather_news()` orchestrator and CLI `main()`.
    - `src/gather/__init__.py` (`106` lines) & `src/gather/__main__.py` (`8` lines): full backwards-compatible facade re-exports (`__all__`) and `python -m src.gather` entrypoint.
  - Checked off `src/gather.py` under **Task 12.6a** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated [`GUIDE.md`](GUIDE.md) Resource Map, and archived `[Entry 112]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/gather.py` (deleted), `src/gather/{__init__,__main__,fetching,trends,clustering,dedup,cli}.py`, `GUIDE.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Pure structural refactor; all existing imports (`from src.gather import ...`) and `python -m src.gather` CLI usage remain unchanged.
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 126] - 2026-12-31 (Phase 12 Task 12.4: Add Openverse Flickr CC Provider with Mandatory Vision QA)
- **Feature Added / Modified**:
  - Added `"openverse"` to `AssetProvider` in [`src/schemas.py`](src/schemas.py) and to `VisualsConfig` (`primary_provider`, `fallback_provider`, `low_priority_providers`) plus `enable_openverse_search: bool = True` and optional `OPENVERSE_API_TOKEN: Optional[SecretStr] = None` in [`src/config_loader.py`](src/config_loader.py).
  - Enabled `enable_openverse_search: true` in [`config/channel.yaml`](config/channel.yaml) (keeping `unsplash` primary and `pixabay` fallback) and documented optional `OPENVERSE_API_TOKEN=` in [`.env.example`](.env.example).
  - Added `_format_openverse_license()` and `_search_openverse()` in [`src/visuals/providers.py`](src/visuals/providers.py) calling `https://api.openverse.org/v1/images/` restricted strictly to `source=flickr`, `license_type=commercial`, `license=cc0,by,by-sa`, and `aspect_ratio=wide` (`tall` for `9x16`), sending `Authorization: Bearer <token>` when `OPENVERSE_API_TOKEN` is configured, double-checking `source == "flickr"` and `license in {"cc0", "by", "by-sa"}` client-side, and storing full CC attribution (`Openverse Flickr (CC ...) — by <creator>`) plus `foreign_landing_url` as `source_url`. Ordered `"openverse"` after `"unsplash"`/`"pixabay"` in `_provider_order()`, wired anonymous HTTP `429` skip handling, and added `allow_openverse: bool = True` on `fetch_remote_candidates()` (skipping anonymous broadened retries to save rate-limit quota).
  - Enforced mandatory Vision QA on Openverse hits in [`src/visuals/resolver.py`](src/visuals/resolver.py): added `_can_run_vision_qa()` and `require_vision: bool = False` on `_passes_visual_qa()`, rejecting/skipping Openverse whenever Vision QA is disabled, unavailable, or returns `source="heuristic"` instead of `"gemini_vision"` (while allowing non-Openverse fallbacks to proceed when Vision QA was simply disabled).
  - Added `test_openverse_flickr_cc_filters_preserves_attribution_and_uses_token` and `test_openverse_requires_vision_qa_and_skips_429` in [`tests/test_visuals.py`](tests/test_visuals.py), and extended `test_load_repo_configs_with_isolated_env` in [`tests/test_config_loader.py`](tests/test_config_loader.py).
  - Checked off **Task 12.4** in [`docs/ROADMAP.md`](docs/ROADMAP.md), recorded the durable gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 111]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/schemas.py`, `src/config_loader.py`, `config/channel.yaml`, `.env.example`, `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_config_loader.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `AssetProvider` adds `"openverse"`; `VisualsConfig` adds `enable_openverse_search: bool = True`; `EnvSettings` adds optional `OPENVERSE_API_TOKEN`; `fetch_remote_candidates()` adds `allow_openverse: bool = True`; `_passes_visual_qa()` adds `require_vision: bool = False`.
- **Bugs Fixed**: None (new provider expansion with fail-closed Vision QA gating).
- **Breaking Changes**: None (anonymous Openverse hits may hit HTTP `429` limits; set `OPENVERSE_API_TOKEN` in `.env` to raise limits).

---

## [Entry 125] - 2026-12-31 (Phase 12 Tasks 12.2 & 12.3: India Visual Query Localization, PD Guards & Reuse Cap)
- **Feature Added / Modified**:
  - **Task 12.2 (P1)**:
    - Documented keeping `unsplash` as `visuals.primary_provider` in [`config/channel.yaml`](config/channel.yaml) (general B-roll remains on Unsplash, not `public_domain`).
    - Updated rule 4 in `build_scriptwriter_prompt()` ([`src/scriptwriter/prompts.py`](src/scriptwriter/prompts.py)) to localize `visual_query` values for Indian stories (e.g., `'New Delhi Parliament'`, `'Mumbai skyline'`, `'Indian metro'`, `'Supreme Court of India'`) instead of generic prompts like `'government office building'` or `'voting ballot box'`.
  - **Task 12.3 (P1)**:
    - Hardened [`src/visuals/relevance.py`](src/visuals/relevance.py): (a) added `_WHITE_HOUSE_RE` requiring exact `"white house"` phrase match when queried (stops *Longfellow House* matching via `house`+`facade`+`exterior`); (b) added `Rep\.?` to `_PD_OFFICIAL_NAME_RE` (stops US *Rep. Hixson* press-conference mismatches); (c) added `_PD_INDIA_CONTEXT_TERMS`, `_PD_INDIA_CIVIC_TERMS`, and `_PD_INDIA_CANDIDATE_MARKERS` requiring an India/Indian marker (`india`, `indian`, `new delhi`, `sansad`, `lok sabha`, `rajya sabha`, `rashtrapati bhavan`) on `public_domain` civic/parliament queries in Indian story context (ordered after museum/official checks so specific reasons stay intact); and (d) added `"court"` to `_NAMED_INFRA_HINTS` and scoped `should_try_public_domain()` strictly to landmark/entity beats with an infra/civic hint (dropping the overly broad `proper[0]` and generic `q_words[-1]` fallbacks).
    - Added `MAX_SAME_STORY_ASSET_USES = 2` in [`src/visuals/resolver.py`](src/visuals/resolver.py) so Step 3.5 alternates verified assets by least-used (avoiding the immediately preceding beat when possible) and caps every asset at 2 appearances per story (1 original + 1 reuse) instead of repeating across 3+ beats.
  - Added regression tests `test_prompt_localizes_india_visual_queries` ([`tests/test_scriptwriter.py`](tests/test_scriptwriter.py)), `test_task_12_3_pd_guards_white_house_rep_india_civic_and_scoping`, and `test_task_12_3_step_3_5_reuse_alternates_and_caps_at_two` ([`tests/test_visuals.py`](tests/test_visuals.py)); updated `test_prefers_same_story_verified_photo_over_text_cards_keeps_stat_and_outro` for the 2-use cap.
  - Checked off **Tasks 12.2** and **12.3** in [`docs/ROADMAP.md`](docs/ROADMAP.md), updated durable gotchas in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 110]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/scriptwriter/prompts.py`, `src/visuals/relevance.py`, `src/visuals/resolver.py`, `tests/test_scriptwriter.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New constant `MAX_SAME_STORY_ASSET_USES = 2` in `src/visuals/resolver.py`; `should_try_public_domain()` now returns `None` unless the beat contains a `_NAMED_INFRA_HINTS` term.
- **Bugs Fixed**:
  - `public_domain` queries could match *Longfellow House* for `"white house"`, US *Rep. Hixson* for press conferences, and *Parliament House, Canberra* for Indian parliament beats; broad `proper[0]` fallback also triggered Wikimedia searches on non-landmark headlines.
  - Step 3.5 same-story reuse had no per-asset cap, allowing a single (potentially mismatched) photo to repeat across 3+ beats of one story.
- **Breaking Changes**: None (Step 3.5 now falls back to `local_card` once every verified photo in a story reaches 2 appearances).

---

## [Entry 124] - 2026-12-31 (Deprioritize Unavailable Pexels Provider & Demote Task 12.1 to `P2`)
- **Feature Added / Modified**:
  - Added `low_priority_providers: list[Literal["pixabay", "unsplash", "pexels"]] = Field(default_factory=list)` to `VisualsConfig` in [`src/config_loader.py`](src/config_loader.py) and set `low_priority_providers: ["pexels"]` in [`config/channel.yaml`](config/channel.yaml).
  - Updated `_provider_order()` in [`src/visuals/providers.py`](src/visuals/providers.py) so `low_priority_providers` are always ordered last (even if referenced as `primary_provider`/`fallback_provider`).
  - Updated `resolve_beat_visual()` in [`src/visuals/resolver.py`](src/visuals/resolver.py) so both `local_pool` and `scored_remote` rank `low_priority_providers` strictly behind normal providers (ensuring `pexels` is sampled last even on higher relevance scores).
  - Demoted **Task 12.1** (and its sub-items) from **`P0`** to **`P2`** in [`docs/ROADMAP.md`](docs/ROADMAP.md) (clearing the sole pending `P0` task until Pexels APIs are configured) and noted the config rule in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md).
  - Added regression assertions in [`tests/test_config_loader.py`](tests/test_config_loader.py) and `test_low_priority_provider_sampled_last_even_with_higher_score` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Archived `[Entry 109]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `config/channel.yaml`, `src/config_loader.py`, `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_config_loader.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `VisualsConfig` gains optional `low_priority_providers` (defaults to `[]`; `config/channel.yaml` sets `["pexels"]`).
- **Bugs Fixed**: None (operational priority change while Pexels APIs are unavailable).
- **Breaking Changes**: None (remove `"pexels"` from `config/channel.yaml` `visuals.low_priority_providers` once `PEXELS_API_KEY` is configured).

---

## [Entry 123] - 2026-12-31 (Roadmap Priority Tags `P0`–`P3` Rule & Normalization)
- **Feature Added / Modified**:
  - Updated [`docs/ROADMAP.md`](docs/ROADMAP.md) with a **Priority Legend** (`P0`–`P3`) and added explicit priority tags (`P0`, `P1`, `P2`, `P3`) to every task and subtask across Phases 11 and 12 (including upgrading **Task 11.17** from `P2` to `P3` to match its low-priority items `F21`–`F23`).
  - Updated [`AGENTS.md`](AGENTS.md) Golden Rule 6 to require a priority indicator (`P0`, `P1`, `P2`, `P3`, etc.) on every task and subtask in `docs/ROADMAP.md`.
  - Archived `[Entry 108]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `AGENTS.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Documentation/governance update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 122] - 2026-12-31 (Phase 12 Task 12.6: Roadmap Subtasks for Files >500 Lines)
- **Feature Added / Modified**:
  - Audited all Python files in `src/` and `tests/` exceeding the 500-line soft cap (`AGENTS.md` Rule 23): found **17 `src/` files** (`3` ≥1,000 lines: `gather.py`, `social_export.py`, `qa.py`; `4` in 600–999; `10` in 501–599) and **9 `tests/` files** (`4` ≥1,000 lines: `test_visuals.py`, `test_meta_uploader.py`, `test_scriptwriter.py`, `test_assembler.py`).
  - Added **Task 12.6 (P2 — Modularize Files >500 Lines)** with prioritized subtasks (`12.6a`–`12.6d`) to [`docs/ROADMAP.md`](docs/ROADMAP.md).
  - Archived `[Entry 107]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Documentation/roadmap tracking update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 121] - 2026-12-31 (Roadmap Cleanup, Branch-First Workflow & `P0` `dev` → `main` Merge Gate)
- **Feature Added / Modified**:
  - Updated [`AGENTS.md`](AGENTS.md) (TL;DR Rule 4, Section 2 item 2, and Section 3 Step 6):
    - Required **all improvements to be implemented on a separate branch first** (branched from `dev`), verified, and **merged into `dev` first** before pushing `dev`.
    - Added the **`P0` Merge Gate**: if there are any pending (`[ ]`) `P0` tasks in [`docs/ROADMAP.md`](docs/ROADMAP.md), **`dev` must NOT be merged into `main`**.
  - Cleared completed old tasks from [`docs/ROADMAP.md`](docs/ROADMAP.md) (removed completed **Phases 8–10**, completed **Phase 11** tasks `11.1`–`11.7`, `11.11`–`11.14`, and the completed `src/meta_uploader/` split sub-item of `11.10`) while preserving all pending `[ ]` Phase 11 tasks and all of **Phase 12** (latest phase; **Task 12.1 (P0)** remains open on owner `.env` `PEXELS_API_KEY` action, currently blocking `dev` → `main` merge).
  - Archived `[Entry 106]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `AGENTS.md`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: Process/governance update only (no code or schema changes).
- **Bugs Fixed**: None.
- **Breaking Changes**: None.

---

## [Entry 120] - 2026-12-31 (Phase 11 Task 11.14: Scriptwriter Batching Integrity — `F27`, `F28`)
- **Feature Added / Modified**:
  - Updated [`src/scriptwriter/generation.py`](src/scriptwriter/generation.py):
    - Extracted `_call_gemini_schema()` (preserving `_call_gemini_structured()` signature and model-chain fallback behavior).
    - **`F27`**: Added `_LlmEpisodeMetaSummary` and `_synthesize_episode_metadata()` so `_generate_batched_production_draft()` synthesizes `episode_title` and `youtube_description` across all *covered* headlines after merging batches, with a warning + Batch 1 fallback if that call fails.
    - **`F28`**: Added `_retry_single_story_draft()` so any story still omitted after batch retry is retried individually; logs a clear warning and skips it if it still fails to return.
  - Updated `test_cold_open_non_numeric_stat_downgrade_and_batching` and added `test_batched_draft_f27_and_f28_retry_omitted_and_synthesize_metadata` and `test_batched_draft_f27_falls_back_when_meta_synthesis_fails` in [`tests/test_scriptwriter.py`](tests/test_scriptwriter.py).
  - Checked off **Task 11.14** (and noted Pexels API unavailability under **Task 12.1**) in [`docs/ROADMAP.md`](docs/ROADMAP.md), and archived `[Entry 105]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/scriptwriter/generation.py`, `tests/test_scriptwriter.py`, `docs/ROADMAP.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: New internal helpers `_call_gemini_schema()`, `_LlmEpisodeMetaSummary`, `_synthesize_episode_metadata()`, and `_retry_single_story_draft()` in `src/scriptwriter/generation.py`; batched production runs make 1 extra lightweight metadata synthesis call.
- **Bugs Fixed**:
  - `F27`: Merged batched production drafts previously copied `episode_title` and `youtube_description` from Batch 1 only, omitting later batches' top stories.
  - `F28`: Stories still omitted after a single batch retry were silently dropped with no individual retry and no warning.
- **Breaking Changes**: None.

---

## [Entry 119] - 2026-12-31 (Phase 12 Task 12.1 Code Fix: Fail Fast on Stock HTTP 401 & Preserve Fallbacks on Download 429)
- **Feature Added / Modified**:
  - Updated [`src/visuals/providers.py`](src/visuals/providers.py): added `_STOCK_SKIP_CODES = frozenset({401, 429})`, `_PD_SKIP_CODES = frozenset({403, 429})`, and `_record_skipped_provider()` so HTTP `401 Unauthorized` (e.g., invalid/expired `PEXELS_API_KEY`) and `403`/`429` add the provider to `skip_providers` and log a warning once per skip instead of retrying silently across queries and beats.
  - Updated [`src/visuals/resolver.py`](src/visuals/resolver.py):
    - Added thread-safe `shared_skip`/`skip_lock` propagation across pooled `_run_beat_remote_search()` workers so a `401`/`429` discovered in an earlier beat skips that provider for later queued beats.
    - Generalized PD-only fallback reservation into `_select_candidates_to_try()` so no single provider (such as `pixabay` or `public_domain`) can monopolize all 5 download slots.
    - Logged a warning when image downloads hit HTTP `429` / rate-limit bodies and added one bounded fallback download pass (up to 3 untried candidates from non-skipped providers) whenever rate-limiting occurs.
  - Added regression tests `test_pexels_401_fails_fast_warns_and_skips_for_rest_of_run` and `test_pixabay_download_429_preserves_fallback_slots_and_retries_next_provider` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Updated Task 12.1 sub-status in [`docs/ROADMAP.md`](docs/ROADMAP.md) (code fix `[x]`; owner `.env` `PEXELS_API_KEY` regeneration still `[ ]`), recorded the durable gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md), and archived `[Entry 104]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/providers.py`, `src/visuals/resolver.py`, `tests/test_visuals.py`, `docs/ROADMAP.md`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `_run_provider_search()` / `_execute_search_batch()` return optional HTTP status codes instead of `bool`; `_run_beat_remote_search()` accepts optional `shared_skip` and `skip_lock` parameters.
- **Bugs Fixed**:
  - HTTP `401 Unauthorized` from Pexels was not included in provider skip codes and logged nothing, causing every beat and broadened/tail retry to repeat failing API calls.
  - Pixabay `largeImageURL` HTTP `429` download throttling could exhaust the top-5 download slice and strand valid fallback candidates from Unsplash/other providers.
- **Breaking Changes**: None (owner still needs to regenerate/fix `PEXELS_API_KEY` in `.env` to restore Pexels results).

---

## [Entry 118] - 2026-12-31 (Fix Silent TTS Batch-Split Merging & Duplication via Marker Accounting & Bisection Recovery)
- **Feature Added / Modified**:
  - Updated `group_beats_into_batches()` in [`src/tts/splitting.py`](src/tts/splitting.py) to count `_BATCH_PAUSE_MARKER` (`28` chars/gap) against `max_chars_per_batch` and lowered `max_beats_per_batch` from `18` to `16` so actual sent prompts stay within cap instead of reaching `2,000–2,250` chars (`90–105s` monolithic turns).
  - Added `detect_batch_split_anomalies()` in [`src/tts/splitting.py`](src/tts/splitting.py) (re-exported in [`src/tts/__init__.py`](src/tts/__init__.py)) flagging beats whose speaking rate (`chars/sec`) deviates sharply from batch/reference median (`ratio < 0.66` or `> 1.65`, `min_chars=25`). Verified `3/3` hits across real corrupted episodes (`2026-12-31` `beat_15` `0.52`, `2026-12-26` `beat_62` `0.61`, `2026-12-29` `beat_06` `0.65`) with `0` false positives across all 6 production episodes.
  - Added `_synthesize_and_split_batch()` and `max_split_recovery_calls: int = 6` in [`src/tts/__init__.py`](src/tts/__init__.py) so anomalous batches automatically retry via bounded recursive bisection (writing `batch_XX_a.wav` / `batch_XX_b.wav`), and unrecovered anomalous beats are never poisoned into `audio/tts_cache.json`.
  - Added regression tests `test_group_beats_into_batches_counts_pause_marker_overhead`, `test_detect_batch_split_anomalies_flags_merged_and_allows_normal`, and `test_generate_tts_auto_recovers_corrupted_batch_split_via_bisection` in [`tests/test_tts.py`](tests/test_tts.py).
  - Recorded the durable TTS batch-size/duplication gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 103]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/tts/splitting.py`, `src/tts/__init__.py`, `tests/test_tts.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `group_beats_into_batches()` adds `marker_len: int = len(_BATCH_PAUSE_MARKER)` and defaults `max_beats_per_batch=16`; `generate_tts_for_episode()` adds `max_split_recovery_calls: int = 6`; new public helper `detect_batch_split_anomalies()`.
- **Bugs Fixed**:
  - `group_beats_into_batches()` previously ignored `_BATCH_PAUSE_MARKER` characters, allowing oversized `2,000–2,250` char single-turn requests (`90–105s` audio) to Gemini 3.8 TTS. On `2026-12-31` `batch_00.wav` (`90.000s` exact), `gemini-3.8-flash-tts` duplicated the final line (`beat_17`) verbatim (19 spoken lines for 18 beats), forcing `split_pcm_by_dp_silences()` to merge `beat_15`+`beat_16` into `beat_15.wav` (`8.12s`, `0.52×` median CPS) and place duplicate `beat_17` into both `beat_16.wav` and `beat_17.wav`.
  - `generate_tts_for_episode()` previously lacked post-split anomaly detection/recovery and permanently cached shifted/merged splits (also uncovered on `2026-12-26` `beat_62` `0.61×` and `2026-12-29` `beat_06` `0.65×`).
- **Breaking Changes**: None.

---

## [Entry 117] - 2026-12-31 (Fix Wikimedia Commons HTTP 403 Downloads, Fallback Slots & PD Guards)
- **Feature Added / Modified**:
  - Exported `WIKIMEDIA_USER_AGENT` and enforced `16x9`/`9x16` orientation filtering in `_search_wikimedia_commons()` in [`src/visuals/providers.py`](src/visuals/providers.py).
  - Updated `_download_candidate_bytes()` in [`src/visuals/resolver.py`](src/visuals/resolver.py) to pass `WIKIMEDIA_USER_AGENT` for `public_domain` downloads, passed `is_public_domain=(cand.provider == "public_domain")` to `evaluate_candidate_relevance()`, and reserved up to 3 fallback stock slots whenever the top 5 remote candidates are all `public_domain`.
  - Tightened [`src/visuals/relevance.py`](src/visuals/relevance.py): expanded Indian civic/bank foreign-conflict terms (`white house`, `wells fargo`, `wesbanco`, `bank of america`, `bank of canada`, `seychelles`, `frankfort, ky`, `kentucky`) and added `is_public_domain=True` guards blocking museum/antique photos (`museum`, `sangrahalaya`) when not queried and blocking unrelated named officials (`_PD_OFFICIAL_NAME_RE`) whose surname is absent from the beat query/context.
  - Added regression tests `test_wikimedia_download_sends_user_agent_and_falls_back_when_pd_fails` and `test_public_domain_guards_reject_wrong_official_museum_and_foreign_bank` in [`tests/test_visuals.py`](tests/test_visuals.py).
  - Recorded the durable `upload.wikimedia.org` `User-Agent` and PD-guard gotcha in [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) and archived `[Entry 102]` to [`docs/Changes_logs_old.md`](docs/Changes_logs_old.md) (15-entry rolling window preserved).
- **Files Affected**: `src/visuals/providers.py`, `src/visuals/resolver.py`, `src/visuals/relevance.py`, `tests/test_visuals.py`, `docs/CURRENT_STATE.md`, `Changes_logs.md`, `docs/Changes_logs_old.md`.
- **Important Pipeline / Schema Changes**: `evaluate_candidate_relevance()` adds optional `is_public_domain: bool = False` keyword argument; `config/channel.yaml` retains `unsplash`/`pixabay` as primary/fallback for generic scenes.
- **Bugs Fixed**:
  - `upload.wikimedia.org` rejected `_download_candidate_bytes()` with HTTP `403` because no `User-Agent` header was sent on image downloads (only on search API calls), causing `public_domain` to land `0` assets in `assets/stock/catalog.db`.
  - When all 5 top remote candidates were `public_domain` and failed to download, `candidates_to_try[:5]` never attempted `unsplash`/`pixabay` fallbacks and dropped beats to `local_card`.
  - Wikimedia Commons returned unrelated named officials (e.g., *Shri Shivraj Patil* for an *Ashwini Vaishnaw* beat, US SBA Administrator *Isabel Guzman* for an RBI beat), foreign banks (*WesBanco, Frankfort, KY*), and museum photos (*Government Museum - Mathura*, *Museum De Javasche Bank*) when tested as P1.
- **Breaking Changes**: None.

---






















