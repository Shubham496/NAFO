# Visuals Stage Workflow & Review Guide (`docs/visuals_workflow.md`)

> **Scope**: Complete end-to-end walkthrough of **Stage 4 (`visuals`)** — from approved `script.json` beats to `visuals/visuals.json` — plus a review checklist of every file involved, real `2026-12-29` runtime metrics, and an impact analysis of reducing `stories_per_episode` from `10` to `8`.

---

## 1. High-Level Architecture

In the full pipeline (`python -m src.pipeline all`), **Stage 4 (`visuals`) runs concurrently with Stage 3 (`tts`)** inside a 2-thread `ThreadPoolExecutor` (`src/pipeline/stages.py`). Because `tts` averages ~`155s` while `visuals` averages ~`299s` (and hit **`581.0s`** on `2026-12-29`), **`visuals` is almost always on the critical path** blocking Stage 5 (`render`).

```mermaid
flowchart TD
    A["Approved script.json"] --> B["target_visual_specs(style_preset, cfg)"]
    B --> C{"_beat_wants_photo(beat)?\n(not stat_card & section in story/context)"}
    C -- No --> K["render_beat_card() -> local_card PNG"]
    C -- Yes --> D["Step 1: Local FTS5 search\n(assets/stock/catalog.db)"]
    D --> E["Pre-check: _identify_local_miss_beats()\nPrefetch remote searches concurrently (max 4 workers)"]
    D --> F{"Local pool >= min_local_pool_size (1)?"}
    F -- Yes --> G["Loop local candidates -> _passes_visual_qa()"]
    G -- Approved --> H["mark_used() & return VisualAsset"]
    G -- "vision_unavailable" --> M["Skip remote fetches (fail closed)"]
    G -- "Rejected" --> G
    F -- No --> I["Step 2: Score & filter remote candidates\n(PD bonus +4.0, subtype conflict filter)"]
    I --> J["Download top 5 concurrently\nverify Pillow dims & register in catalog.db"]
    J --> L["_passes_visual_qa() per candidate"]
    L -- Approved --> H
    L -- "vision_unavailable" --> M
    L -- "Rejected" --> L
    M --> N["Step 3.5: Reuse verified photo from same story\n(alternate if >= 2 exist)"]
    L -- "All exhausted" --> O["Step 3: Strict same-query cross-story local reuse"]
    O -- Approved --> H
    O -- "None left" --> N
    N -- "Found" --> H
    N -- "None" --> K
    K --> P["Write visuals/visuals.json\n(+ Vision QA counters)"]
    H --> P
```

---

## 2. Step-by-Step Execution Flow

Entrypoint: `resolve_visuals_for_episode()` in [`src/visuals/resolver.py`](../src/visuals/resolver.py) (CLI: `python -m src.visuals --date YYYY-MM-DD`).

### Phase A — Setup & Prefetch
1. **Load & Gate Script**: Calls `require_approved_script(script_path)` unless `--allow-unapproved` is passed.
2. **Target Specs**: `target_visual_specs()` picks resolution/orientation from `style_preset` + `config/channel.yaml`:
   - `briefing_16x9` → `aspect="16x9"`, `min_width=1080`, `min_height=600` (landscape)
   - `mews_9x16` → `aspect="9x16"`, `min_width=1080`, `min_height=1080` (portrait/square)
3. **Vision Gate Initialization**: If `enable_qa` and `enable_vision_qa` and `GEMINI_API_KEY` are set, instantiates one per-run `VisionGate()` (shared across all beats for pacing, circuit breaking, and caching).
4. **Cross-Beat Remote Prefetch**: Before looping beats, `_identify_local_miss_beats()` scans every photo-eligible beat against `catalog.db`. For every local miss (where `len(pool) < min_local_pool_size`, currently `1`), `_run_beat_remote_search()` runs concurrently via `ThreadPoolExecutor(max_workers=min(4, len(miss_beats)))`.

> Note: Beat-level resolution, disk writes, SQLite writes, and `VisionGate` calls still run **sequentially on the main thread** inside `for beat in script.beats`.

### Phase B — Photo-Eligible vs. Card-Only Beats
`_beat_wants_photo(beat)` returns `True` when:
- `beat.visual_type != "stat_card"` **AND**
- `beat.section in {"story", "context"}`

All other beats (`stat_card`, `intro`, `outro`) go straight to `render_beat_card()` (`src/cards.py`).

### Phase C — 4-Step Stock Resolution (`resolve_stock_image_for_beat`)

| Step | What Happens | Key Rules / Guards |
| :--- | :--- | :--- |
| **1. Local FTS5 Pool** | Queries `catalog.search_local()` with `cooldown_days=None`, excluding `episode_used_ids`, `limit=25`. Scores matches via `_filter_local_records()` → `evaluate_candidate_relevance()`. | Requires `visual_ok=1` and `source_url LIKE 'http%'`. Once `tags` or `description` exist, legacy `filename` and `query_history` are **ignored** so mislabeled filenames cannot spoof matches. Sorted by `(-relevance_score, use_count, last_used_at)`. |
| **2. Remote Search & Download** | Uses prefetched candidates (or calls `fetch_remote_candidates()`). Queries **Wikimedia Commons** (when `should_try_public_domain()` matches proper nouns/entities) + **Unsplash → Pixabay → Pexels** (priority from `config/channel.yaml`). If `< 6` results and providers returned empty, retries with `_broaden_stock_query()` (2–3 core terms) and then trailing 2-word `tail_query`. | `public_domain` candidates get a `+4.0` score bonus and relaxed `aspect="any"` / `min 800×600` (Wikimedia PD photos are often 4:3/3:2). Only **top `5` candidates** are downloaded concurrently (`_prefetch_candidates`). HTTP `429` or `"rate limit"` text bodies mark that provider skipped for the rest of the episode. Validated images are saved under `assets/stock/<category>/` and registered in `catalog.db`. |
| **3. Cross-Story Strict Reuse** | If remote failed/exhausted (and Vision QA is still available), re-runs `catalog.search_local()` excluding only `story_seen` (same-story assets) so verified photos can be reused across stories on the same strict query. | Never broadens to loose single-word matches. |
| **3.5. Same-Story Reuse** | Reuses an already-verified non-`local_card` photo from the same story before resorting to a text-only card. | Picks `verified_same[-2]` when ≥ 2 exist so consecutive beats alternate visuals. |
| **4. Fail-Closed Branded Card** | Returns `provider="local_card"` (`license="Original Branded Card"`, `source_url="local"`), then `render_beat_card()` renders the PNG to `output/YYYY-MM-DD/visuals/<beat_id>.png`. | Guarantees every beat gets a copyright-safe visual even if APIs or Vision QA fail. |

### Phase D — Two-Pass Visual QA (`_passes_visual_qa` → `src/visual_qa.py`)

Every local and downloaded candidate goes through **two checks**:

1. **Deterministic Pixel Heuristics (`inspect_image_heuristics`)** — ~milliseconds, local Pillow on `128×128` RGB:
   - Missing / corrupt / unreadable image
   - Green-screen chroma mockup (`≥ 14%` bright saturated green pixels)
   - Blank / solid-color placeholder (`max RGB channel std < 8.0`)
   - Flat vector / cartoon / clip-art (`≤ 18` 12-bit color buckets, or `< 45` buckets and `> 88%` flat neighbor pairs)

2. **Gemini Vision QA (`VisionGate` → `check_visual_with_gemini`)** — multimodal structured JSON call:
   - Resizes image to `≤ 512px` JPEG (`quality=80`) to cut upload/token cost.
   - Model chain: `scripting.model` (`gemini-3.5-flash-lite`) + `scripting.fallback_models` (`gemini-3.1-flash-lite`), capped at `_MAX_VISION_MODELS = 3`.
   - Checks: watermarks/agency stamps/promo text, mockups/cartoons/fake UI, wrong structural subtype (e.g., suspension bridge vs. concrete viaduct), mismatched generic skyscraper on wildlife/rural/court stories.
   - Also writes back a concise 1-sentence factual `image_description` into `catalog.db` (`update_description`).
   - **Fail-closed contract**: On API errors, returns `source="vision_unavailable"`, `approved=False`. Unverified images **cannot ship**, yet are **never permanently banned** and **never fall back to passing heuristics**.
   - **Permanent vs. temporary rejection**: Intrinsic defects (`heuristic`, `has_watermark`, `is_mockup_or_cartoon`) call `catalog.mark_rejected()` (`visual_ok=0`). Topic/subtype mismatches only add the asset to `episode_used_ids` for the current run.

**`VisionGate` Protections & Limits:**
- **Rate pacing**: `_VISION_MIN_INTERVAL_SEC = 5.0` (max `12 RPM` to stay within Gemini free-tier quota shared with scripting).
- **Circuit breaker**: `_BREAKER_FAILURES = 3` consecutive failures opens the breaker for `_BREAKER_COOLDOWN_SEC = 30.0`.
- **Disk cache**: Atomic JSON at `logs/vision_qa_cache.json`.
  - Cache key: `f"{model}|{sha256(image_bytes)}|{norm_query}|{norm_on_screen_text}"`
  - Checked *before* the circuit breaker so already-verified hits still succeed.
  - Because `norm_on_screen_text` is part of the key, the **same photo triggers a new Vision QA call** whenever evaluated against a different beat headline.

### Phase E — Card Rendering (`src/cards.py`)
`render_beat_card()` dispatches specialized Pillow layouts in priority order:
1. `render_key_points_card()` (when bullet points extracted on `stat_card` / `headline_card`)
2. `render_timeline_split_card()` (before-vs-after / `->` / `|` comparisons)
3. `_render_intro_welcome_card()` (`chapter_card` in `intro` / `outro`)
4. `_render_chapter_card()` (`chapter_card` in story)
5. `_render_maroon_stat_card()` (`stat_card` containing at least one digit)
6. `_render_headline_or_quote_card()` (default fallback for `quote_card`, `headline_card`, and failed-over `stock_photo` beats)

### Phase F — Relevance & License Safety (`src/visuals/relevance.py`)
- `_DISALLOWED_VISUAL_TERMS`: Blocks `green screen`, `mockup`, `vector`, `clipart`, `cartoon`, `anime`, `3d render`, `template`, `matrix`, `binary code`, `watermark`, `shutterstock`, `getty`, `alamy`, `istock`, `dreamstime`, etc.
- `_SUBTYPE_CONFLICT_RULES`: Explicit conflict table covering bridges (concrete/viaduct vs. suspension/wooden), rail (metro/electric vs. steam), energy (solar/wind vs. coal/nuclear), aviation (commercial vs. military), shipping (cargo vs. leisure), naval vs. civilian, wildlife/rural vs. glass skyscraper, and Indian civic/flag vs. US flags/landmarks.
- `_GENERIC_QUERY_TOKENS`: Ignores framing/generic words (`close`, `up`, `shot`, `wide`, `macro`, `india`, `modern`, `building`, etc.) when counting `subject_overlap`.
- Place-noun guard: If query includes `building`, `court`, `office`, `hq`, `parliament`, etc. and `< 2` subject tokens overlap, candidate must contain a structural place noun (`architecture`, `facade`, `tower`, `courthouse`, etc.).
- `_is_safe_commons_license()`: Allows only `public domain`, `pd-`, `cc0`, `cc-by`, `cc by`, `ogl`, `open government licence`, `godl`; rejects `nc`, `nd`, `fair use`, `copyrighted`, `all rights reserved`.

### Phase G — Output Artifact
Writes `output/YYYY-MM-DD/visuals/visuals.json` (`VisualsManifest`):
- `run_date`, `style_preset`
- `assets`: list of `VisualAsset` (`beat_id`, `local_path`, `provider`, `license`, `source_url`, `width`, `height`, `catalog_asset_id`, `story_source_url`)
- `vision_qa_checked`, `vision_qa_cache_hits`, `vision_qa_unavailable_count`

---

## 3. Why It Is the Slowest Stage (Verified `2026-12-29` Data)

From `logs/run_logs.db`, `output/2026-12-29/script.json`, `output/2026-12-29/visuals/visuals.json`, and `assets/stock/catalog.db`:

| Metric | Value |
| :--- | ---: |
| `visuals` avg / max runtime (7 runs) | `298.7s` / **`581.0s`** |
| `2026-12-29` stories / total beats | `10` stories / `63` beats (`6–7` per story + `1` outro) |
| `2026-12-29` beat types | `53` `stock_photo`, `8` `stat_card`, `1` `headline_card`, `1` `chapter_card` |
| `2026-12-29` final providers | `24` Pixabay, `22` Unsplash, `17` `local_card` |
| `2026-12-29` Vision QA calls (`checked`) | **`100`** (`cache_hits: 9`, `unavailable: 1`) |
| Forced pacing floor (`100 × 5.0s`) | **`500.0s`** (~86% of `581.0s`) |
| `catalog.db` inventory | `479` total (`407` `visual_ok=1`, `72` `visual_ok=0`) — `243` Pixabay, `236` Unsplash |
| `catalog.db` by category | `infra: 148`, `tech_ai: 146`, `cyber_policy: 70`, `economy_finance: 61`, `mobility_ev: 39`, `environment_agri: 15` |

**Core insight**: CPU work (Pillow heuristics, FTS5, cards) is tiny. Almost the entire wall-clock runtime is `time.sleep()` enforcing `5.0s` between sequential Gemini Vision QA calls — amplified because:
1. Rejected candidates trigger retries (up to `5` remote attempts per beat + local pool retries).
2. `VisionGate._make_key()` includes `on_screen_text`, so reused photos miss the cache across different headlines.
3. All `VisionGate` calls are serialized on the main thread.

---

## 4. Files to Review

Ordered from core orchestration down to data, config, and tests:

### Core Visuals & QA Logic
- [`src/visuals/__init__.py`](../src/visuals/__init__.py) — Package facade, public exports & CLI (`python -m src.visuals`).
- [`src/visuals/resolver.py`](../src/visuals/resolver.py) — Main Stage 4 orchestrator, 4-step resolution, prefetching, fallback chain & `visuals.json` output.
- [`src/visuals/providers.py`](../src/visuals/providers.py) — Wikimedia Commons, Pixabay, Unsplash & Pexels API clients, broadening retries, concurrent download & Pillow verification.
- [`src/visuals/relevance.py`](../src/visuals/relevance.py) — Disallowed terms, subtype conflict table, generic token filter, place-noun guard, category inference & safe Commons license check.
- [`src/visual_qa.py`](../src/visual_qa.py) — Pixel heuristics, Gemini multimodal QA prompt/schema, `VisionGate` (5s pacer, circuit breaker, disk cache) & catalog audit CLI.
- [`src/cards.py`](../src/cards.py) — Pillow branded card layouts (`key_points`, `timeline_split`, `intro/outro`, `chapter`, `stat`, `headline/quote`).
- [`src/stock_catalog.py`](../src/stock_catalog.py) — SQLite + FTS5 schema, naming convention, `search_local()`, `register_asset()`, `mark_used()`, `mark_rejected()`.

### Surrounding Config, Orchestration & Utilities
- [`config/channel.yaml`](../config/channel.yaml) — `stories_per_episode`, `visuals.*` (`primary_provider`, `min_stock_width/height`, `min_local_pool_size`, `enable_public_domain_search`), `scripting.model` / `fallback_models`.
- [`src/pipeline/stages.py`](../src/pipeline/stages.py) — Concurrent `tts` + `visuals` execution (`ThreadPoolExecutor(max_workers=2)`).
- [`src/schemas.py`](../src/schemas.py) — Pydantic contracts (`ScriptBeat`, `VisualAsset`, `VisualsManifest`).
- [`src/patch_helper.py`](../src/patch_helper.py) — Helper CLI for inspecting/banning entries in `catalog.db`.
- [`config/theme.yaml`](../config/theme.yaml) & `assets/templates/briefing_16x9.yaml` — Colors, fonts & canvas specs used by `src/cards.py`.

### Tests & Runtime Logs
- [`tests/test_visuals.py`](../tests/test_visuals.py) — Provider priority, subtype conflicts, PD licenses, diversity & fail-closed behavior.
- [`tests/test_cards_and_qa.py`](../tests/test_cards_and_qa.py) — Card rendering, pixel heuristics & Vision QA gating/caching.
- [`tests/test_stock_catalog.py`](../tests/test_stock_catalog.py) — SQLite FTS5 indexing, filtering & rejection persistence.
- Runtime state (git-ignored): `assets/stock/catalog.db`, `logs/vision_qa_cache.json`, `output/YYYY-MM-DD/visuals/visuals.json`.

---

## 5. What If We Reduce Stories From `10` to `8`?

### Policy & Config Check
- [`AGENTS.md`](../AGENTS.md) Rule 6 states *"Publish 10 stories per daily production episode (no more than 10 stories published per episode)"* — so **8 stories respects the cap** (update `config/channel.yaml` `stories_per_episode: 8` and align `AGENTS.md` / `GUIDE.md` if you make it permanent).
- `target_duration_minutes: 9.0` is already treated as a flexible hint (Task 10.7), not a hard floor.

### Expected Impact (20% Fewer Stories)

| Metric | 10 Stories (Current Baseline) | 8 Stories (Est. ~−20%) | Notes |
| :--- | ---: | ---: | :--- |
| Beats per episode (excl. outro) | ~`62` (`63` total) | ~`50` (`51` total) | ~`12` fewer beats |
| Video duration (`briefing_16x9`) | ~`8.5–9.0 min` | ~`6.8–7.2 min` | Still solidly mid-length news format |
| `gather` | `25.5s` avg | ~`25s` | Unchanged (same RSS feeds fetched) |
| `script` | `58.9s` avg | ~`47s` | ~`20%` fewer output tokens |
| `tts` (runs concurrent w/ `visuals`) | `154.7s` avg | ~`124s` | Still finishes well before `visuals` |
| **`visuals` (critical path)** | `298.7s` avg / `581.0s` peak | ~**`240s` avg / `465s` peak** | Saves ~`59s` avg / ~`116s` peak (fewer Vision QA calls) |
| `render` | `240.7s` avg | ~`193s` | Saves ~`48s` (fewer frames & chapters) |
| `social` (post-gate) | `274.7s` avg | ~`220s` | `8` Reels + `8` carousels instead of `10` |
| `qa` | `16.0s` avg | ~`14s` | Mostly fixed overhead |
| **Total wall-clock (`all` excl. `social`)** | ~`10.7 min` avg / `13.4 min` post-approval (`2026-12-29`) | ~**`8.7 min` avg / `10.7 min` post-approval** | Saves ~**`2.0–2.7 min`** per episode (plus ~`55s` in `social`) |

### Trade-offs & Verdict
- **Pros**: Shaves ~`2–2.5 min` off every run (and ~`1 min` off `social`), cuts Gemini Vision QA + TTS API quota usage by **20%** (helpful on free-tier RPD/RPM), lets you drop the 2 weakest/most-generic news items each day (better editorial quality & stronger visual matches).
- **Cons**: Modestly shorter episode (~`7 min`, slightly below the `8-min` YouTube mid-roll ad threshold if you monetize with mid-rolls later).
- **Key comparison**: Dropping `10 → 8` saves **~116s** on a heavy `visuals` day (`581s → ~465s`), whereas splitting intrinsic (watermark/mockup) vs. topic Vision QA caching or batching 2–4 candidate thumbnails per Gemini call could cut `visuals` by **50–75%** (`581s → ~150–290s`) *without losing 2 stories*. Doing **8 stories** for tighter pacing/editorial quality *plus* optimizing Vision QA caching/batching later gives the best of both worlds.
