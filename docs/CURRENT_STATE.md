# TubeProject — Current Technical State & Commands (`docs/CURRENT_STATE.md`)

> **Scope & Authority**:
> This document contains verified `.venv` tooling commands, session-start protocol, and technical pipeline patterns for **TubeProject**.
> It complements [`../AGENTS.md`](../AGENTS.md) (the authoritative governance & invariants ruleset) and [`../GUIDE.md`](../GUIDE.md) (the complete directory and file map).

---

## 1. Project Snapshot & Format Overview

**TubeProject** is an automated, human-reviewed daily news video pipeline targeting a **6:00 PM gather -> 7:00 PM scheduled publish** cadence (`Asia/Kolkata`, configurable in [`../config/channel.yaml`](../config/channel.yaml)).

- **Supported Video Formats** (active theme `nafo_cobalt_redesign`: `#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `Archivo` fonts):
  - `mews_9x16` (`1080x1920`, `30 fps`): Single-story Reels/Shorts with Ken Burns stock photos, fail-closed cobalt/navy emphasis cards (hero stat, before-vs-after, 3 key points), optional complete-sentence `english_text` reading strip, flat `NAFO ■` wordmark, and `#FFFFFF` source bar inside Reel safe zones (`220px 80px 380px`).
  - `briefing_16x9` (`1920x1080`, `30 fps`): Cold-open 10-story evening roundup (`skip_intro_card: true`), hard-cut branded cards, slow Ken Burns stock photos, full-sentence `english_text` overlay box, `.srt` captions, and `1280x720` thumbnail.
- **Ops, Logs & Social Publishing**: Run timings and media/attribution index live in `logs/run_logs.db` ([`../src/run_log/`](../src/run_log/__init__.py)); IG/FB scheduling uses [`../src/meta_uploader/`](../src/meta_uploader/__init__.py) + [`.github/workflows/social_publish.yml`](../.github/workflows/social_publish.yml).
- **Phase & Task Status**: See [`ROADMAP.md`](ROADMAP.md) (the single canonical source of phase/task completion status).
- **Language Mode & Guardrails**: See [`../AGENTS.md`](../AGENTS.md).

---

## 2. Start-of-Session Context Protocol

1. **Read [`../GUIDE.md`](../GUIDE.md)** to jump directly to exact file paths instead of scanning the repo.
2. **Read only the top 15 entries of [`../Changes_logs.md`](../Changes_logs.md)**; ignore [`Changes_logs_old.md`](Changes_logs_old.md) unless tracing legacy decisions.
3. **Check [`ROADMAP.md`](ROADMAP.md)** and select strictly **1–2 pending `[ ]` subtasks** per turn.
4. **Check Git status** (`git status`) and inspect only the files relevant to your scoped slice before editing.
5. **Consult workspace skills** under `.agents/skills/` when relevant:
   - [`slice-workflow`](../.agents/skills/slice-workflow/SKILL.md) — bounded 1–2 subtask coding & changelog discipline
   - [`daily-news-runbook`](../.agents/skills/daily-news-runbook/SKILL.md) — 6:00 PM -> 7:00 PM production workflow & QA checks
   - [`safe-visual-sourcing`](../.agents/skills/safe-visual-sourcing/SKILL.md) — stock API rules, resolution/orientation filters & branded cards
   - [`tts-and-audio-mixing`](../.agents/skills/tts-and-audio-mixing/SKILL.md) — Gemini TTS fallback, pronunciation pass & `-14 LUFS` mixing

---

## 3. Environment, Commands & Quality Gates (Windows PowerShell)

All Python tooling runs inside `.venv/` (do not assume global PATH binaries).

```powershell
# Run full unit test suite (pytest config in pyproject.toml)
.\.venv\Scripts\python.exe -m pytest -v

# Lint and formatting checks (max line length 88, py310)
.\.venv\Scripts\flake8.exe src tests
.\.venv\Scripts\black.exe --check src tests
```

- **Targeted test gate**: Run `pytest` only on tests covering the modified modules/contracts (skip unrelated test files that were not touched). Run `flake8`/`black --check` on the modified files; run the full `pytest -v` suite only for shared core changes or when explicitly requested.
- **Keep edits surgical**: Prefer compact edit blocks (`<50` lines), reuse [`../src/config_loader.py`](../src/config_loader.py) (`load_config`, `AppConfig`, `EnvSettings`, `ChannelConfig`, `SourcesConfig`, `PronunciationConfig`), and do not refactor working code or change manifest schemas unless requested.

---

## 4. Pipeline Architecture & Verified Patterns

Respect decoupled stage boundaries via JSON artifacts in `output/YYYY-MM-DD/`:

`gather.py` (`stories.json`) -> `scriptwriter/` (`script.json` + `metadata.json`) -> `tts/` (`audio/*.wav` + timings) -> `visuals/` (`visuals/*` + `visuals.json`) -> `assembler/` (`final.mp4` + `captions.srt` + `manifest.json`) -> `thumbnail.py` (`thumbnail.png`) + QA/Upload.

Key verified technical constraints from prototype runs:
- **News Filtering (`config/sources.yaml`)**: Curated tier-1 RSS feeds (`The Hindu - National`, `Indian Express - India`, `Economic Times - Tech`, `Livemint - News`, `BBC News - Technology`). Enforce strict **24-hour lookback** (`max_age_hours <= 24`). **Trends filtering (Task 8.2)**: `trends` now enforces `require_latin_script: true`, trend-specific `blocked_keywords` (fantasy sports, birthday hashtags), and `blocked_domains` (matching both URL host and `source_name` for `news.google.com` redirects). **Cross-day dedup (Task 8.1 + Entry 75)**: `src/gather.py` queries `published_stories` (`logs/run_logs.db`) for `cross_day_dedup_days` (`5`, strictly `< target_date` **and `status = 'published'`** so unuploaded `selected`/`approved` rows never suppress stories), skips unchanged repeats, and tags genuine follow-ups (including same-URL title status markers) with `is_update: true`; `src/uploader.py` marks uploaded rows `status='published'` with `youtube_video_id` (and `src/run_log.py` never downgrades `published` back to `approved`).
- **Scripting (`gemini-3.5-flash-lite`)**: Generate structured JSON beats grounded strictly in that run's `stories.json` with source attribution per beat. Never invent facts, quotes, or numbers. Beat word/duration guidance derives from `config/channel.yaml` (`beat_min_sec`/`beat_max_sec` at `3.25 wps`) via `_beat_pacing_guide` (and `src/qa.py` warns when beats exceed `beat_max_sec`). **Tasks 8.3 & 8.5**: `src/scriptwriter/` now generates optional `english_text` directly per beat and performs 1 bounded single-beat Hinglish retry (`_repair_hinglish_draft`) before failing closed on English hooks or stray Devanagari; `src/qa.py` (`check_source_citations`) warns whenever a `stat_card` value disagrees with normalized numbers in its beat's `narration`/`english_text` (`details["stat_card_mismatches"]`). Always still cross-check hero `stat_card` figures against `stories.json` `summary_text` during human QA.
- **TTS (`src/tts/` & `config/pronunciation.json`)**:
  - Apply `exact_replacements` from `config/pronunciation.json` before synthesis.
  - Call `models.generate_content` with `httpx.Client(timeout=30.0)` and `HttpRetryOptions(attempts=1)` so `429` quota limits fail fast (do **not** use `interactions.create`, which can hang on `429`).
  - Fall back across `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview`; wrap raw `s16le` `24kHz` PCM responses in a RIFF WAV header when needed, and synthesize using `single_batch` (up to `16` beats / `1,800` joined chars *including* `_BATCH_PAUSE_MARKER` via `group_beats_into_batches` in `src/tts/splitting.py`, staying under `10 RPD` free-tier quotas).
  - **TTS batch-split / repetition gotcha**: Oversized single-turn batches (`90–105s`) can trigger Gemini 3.8 TTS tail duplication (e.g., `2026-12-31` `batch_00.wav` repeated `beat_17` verbatim at `90.000s`, causing DP splitting to merge `beat_15`+`beat_16` at `0.52×` median CPS) or mid-sentence DP cuts (`2026-12-26` `beat_62` `0.61×`, `2026-12-29` `beat_06` `0.65×`). `detect_batch_split_anomalies()` checks per-beat `cps/ref_cps` (`0.66–1.65`, `len >= 25`) after DP splitting; `_synthesize_and_split_batch()` auto-bisects anomalous batches (`max_split_recovery_calls=6`) and skips writing `tts_cache.json` for unrecovered batches. Do **not** trigger retries on raw batch trailing RMS — clean Gemini 3.8 batches routinely end with tight unpadded audio (`tail50ms` up to `~7,200`).
  - **TTS style prompt & cache gotcha**: Gemini 3.8 TTS treats plain `text` strictly as a verbatim transcript and reads inline stage directions aloud. Always pass delivery style via `types.Part(text=..., speech_metadata=types.SpeechMetadata(style=...))` on `gemini-3.8-*` models (plain prefix only on legacy `gemini-3.1-flash-tts-preview` fallback). Per-beat `audio/tts_cache.json` fingerprints are versioned (`_TTS_CACHE_VERSION = 2`) and include `style_prompt`, `is_custom_voice_id`, and `model_chain` so changing delivery settings never mixes cached styles inside one episode.
  - Language mode rules are governed by [`../AGENTS.md`](../AGENTS.md).
- **Audio-First Assembly (`ffmpeg 9.0.2` via `imageio-ffmpeg`, 100% Local Python)**:
  - All video rendering/editing runs locally on CPU—never call AI video-generation APIs. Pre-fit stock photos once (`1.10x`) before Ken Burns cropping, measure WAV durations via `wave` stdlib/`ffprobe`, pipe Pillow `RGB` frames directly into `ffmpeg` (`-f rawvideo -pix_fmt rgb24 -i pipe:0`), duck background music (`assets/music/`) at `-22 dB`, and normalize with `loudnorm=I=-14.0:TP=-1.5:LRA=7,aresample=44100,alimiter=limit=-1.2dB:attack=5:release=50:level=disabled` (`config/channel.yaml` `true_peak_db: -1.0` is the QA warning threshold in `src/qa.py`; `src/assembler/audio.py` enforces `-1.5 dBTP` headroom + `-1.2 dB` limiter pre-AAC, and `src/qa.py` validates integrated loudness within `±3.5 LUFS` of `target_lufs`, warning above `-1.0 dBFS` and failing above `0.0 dBFS`).
  - **Card-boundary & cobalt gotchas**: Base-layer `xfade` must run **only** between adjacent photo beats — transitions involving a full-screen `local_card` must hard-cut via `concat=n=2:v=1:a=0` (normalize all base clips with `format=rgba,setsar=1,settb=AVTB,setpts=PTS-STARTPTS` first so mixed JPEG/PNG/`zoompan` streams never fail `concat`). Keep the legacy animated `_render_stat_accent_bar` disabled on `nafo_cobalt_redesign` (it strikes through `stat_note` at `y=1090` on `9:16` Reels).
  - **Local stock scoring & Vision QA gotchas**: In `_filter_local_records` (`src/visuals/resolver.py`), never score legacy `filename`/`query_history` tokens once `tags` or `description` exist, or mislabeled filenames (e.g. US *Milford Police HQ* saved as `indian-police-station`, handcuffs saved under `cyber_policy__`, duck saved under `bill-proposes-fdi-hike`) will spoof relevance matches. Keep photography framing noise words (`close`, `up`, `closeup`, `shot`, `wide`, `angle`, `macro`, `focus`, `detail`, `texture`, etc.) in `_GENERIC_QUERY_TOKENS` and require matching structural place nouns for building/court/office queries when `<2` subject tokens overlap (prevents `"close up"` -> mallard duck and `"municipal building"` -> street-sweeper broom). Keep unavailable providers (currently `pexels`) in `visuals.low_priority_providers` (`config/channel.yaml`) so `_provider_order()`, `local_pool`, and `scored_remote` always sample them strictly last until configured. For stock APIs, treat HTTP `401` and `429` (`_STOCK_SKIP_CODES`, plus `403` for Wikimedia) as per-run skip triggers with a logged warning (never silently retry bad API keys like Pexels `401`), propagate `shared_skip` across pooled prefetch workers, and keep `_select_candidates_to_try()` + the bounded second download pass so one provider hitting download `429` (e.g., Pixabay `largeImageURL`) never strands fallback providers. For Wikimedia Commons (`public_domain`), always pass `WIKIMEDIA_USER_AGENT` on **both** `commons.wikimedia.org` searches and `upload.wikimedia.org` downloads (missing `User-Agent` triggers HTTP `403`), keep stock fallback slots after top PD candidates, and keep `is_public_domain=True` museum/foreign-bank/wrong-official guards enabled (including `Rep\.?`, exact `"white house"` phrase match, India-marker requirement on Indian civic/parliament queries ordered after museum/official checks, `should_try_public_domain()` landmark-hint scoping, and `MAX_SAME_STORY_ASSET_USES = 2` cap on Step 3.5 same-story reuse; keep `unsplash` as primary for generic scenes). In `src/visual_qa.py`, Vision QA **must fail closed** (`source="vision_unavailable"`, `approved=False`) on Gemini errors — never fall back to passing pixel heuristics, and never reuse `source="heuristic"` or call `mark_rejected()` on unavailable verdicts (use per-run `VisionGate` for 5s pacing, 3-failure / 30s circuit breaker, headline-scoped atomic `logs/vision_qa_cache.json`, and model fallback capped at 3). In `src/stock_catalog.py`, `search_local` requires `source_url LIKE 'http%'` so legacy local-path `Cached Stock` imports can never leak into episodes.
  - **QA & Run Log DB gotchas**: In `src/qa.py`, parse `fps` with a dedicated `_FPS_RE` on the `Video:` line (never an optional trailing group after non-greedy `.*?`, which always returns `0.0`). In `src/run_log/`, auto-probe video metadata (`duration_sec`, `width`, `height`, `codec`) for `chapter_*.mp4` and `social/shorts/*/final.mp4`, index carousel slides from `social/posts/*/slide_*.png` (not `carousels/`), and run `python -m src.run_log reconcile` if a crashed process leaves a stale `running` row.
  - **Social queue & YouTube scheduling gotchas**: `SocialQueue` and `SocialQueueItem` (`src/meta_uploader/models.py`) set `extra="forbid"`, and `.github/workflows/social_publish.yml` runs from `main`; always merge schema additions (such as `failed_at_utc` or `pruned_item_ids`) to `main` **before** any writer emits the new field. `R2Client.get_bytes_with_etag()` must send `Accept-Encoding: identity` (and strip any leading `W/`) because Cloudflare R2 gzip responses return weak `W/"..."` ETags that always fail conditional `If-Match` `PUT` with HTTP `412`. `R2Client.save_queue()` enforces conditional `If-Match` ETag checks when the server returns an `ETag` (reloading and merging on HTTP `412` up to 2 retries, raising `QueueConflictError` thereafter). Keep post-publish `r2.save_queue()` retried via `_save_queue_with_retry()` (3 attempts) and isolated from `publish_instagram_item()`'s `try/except` so storage errors never mark a published item `failed`; if saving still fails, skip R2 deletion, halt the publish loop, and skip `prune_queue_and_r2()`. In `src/scriptwriter/review.py`, `_edit_english_and_stat_fields()` keeps `english_text` and mirrored `beat`/`beat.card` stat fields in sync during interactive edits. In `src/uploader.py`, `resolve_publish_at()` must reject non-future (`<= now`) `--publish-at` values just like `--schedule`.
  - **Devanagari / headless Edge audit (T-B5)**: No headless Edge code path exists in `src/` or `tests/`, and `PIL.features.check("raqm")` is `False` on Windows `.venv`. Because Hinglish narration is strictly Roman-script (`src/scriptwriter/` rejects Devanagari `[\u0900-\u097F]`) and on-screen text is English (`Archivo` fonts in `assets/fonts/`), Pillow alone suffices. The `devanagari` role key remains in `config/theme.yaml` / `src/theme/` for schema compatibility only.
- **Post-Render AI Video Review Token Cost (Verified against Gemini API Docs)**:
  - For an ~8m 30s (`510s`, 74-beat, 14-chapter) episode, `sum(chapter_*.mp4)` = `509.98s` ≈ `final.mp4` (`509.97s`), and `chapter_*.mp4` are video-only (no audio). Under static 1 FPS tokenization (`70 tok/s` default/low, `280 tok/s` high on Gemini 3/4; `263 tok/s` classic + `25–32 tok/s` audio), reviewing all 14 parts costs the **same or more** tokens than watching `final.mp4` once (extra per-call overhead, no audio).
  - **Preferred lowest-token visual review**: extract 1 mid-beat frame per beat (+ transition boundaries) into ~6 contact sheets via `ffmpeg` (`~3.4K–6.7K` tokens on Gemini 3/4 medium/high vs `~35.7K–142.8K` visual tokens for 1 FPS video, ~80–95% savings) plus `thumbnail.png` and `qa_report.json`; use individual `chapter_XX.mp4` only to re-check a single edited chapter. Add full audio (`~12.8K–16.3K` tokens) or targeted `beat_XX.wav` spot-checks when audio QA is needed. **Timestamping note**: Task 8.6 added optional gap-aware `start_sec` on `BeatTiming` in `manifest.json`; only fall back to accumulating `gap_between_beats_sec` (`0.15s`) and `gap_between_stories_sec` (`0.45s`) for legacy pre-Task-8.6 manifests. Permanently rejected (`visual_ok=0`) rows in `assets/stock/catalog.db`: `2026-12-27` (`pixabay_6725599`, `pixabay_3609461`, `unsplash_fd61bb2mbz8`, `pixabay_1108599`, `unsplash_qsuibqtr0xk`, `pixabay_51058`, `unsplash_cfxnazw9tkk`, `pixabay_5417264`, `pixabay_4969572`) and `2026-12-28` (`pixabay_3274777`, `pixabay_5180750`, `unsplash_AniWhid1Gu0`, `pixabay_1140760`).

---

## 5. Non-Negotiable Guardrails & Handoff Rules

All non-negotiable operational, copyright-safety, secrets-hygiene, human-gate, commit/branch-push, changelog, story-count, and language-mode invariants are maintained authoritatively in [`../AGENTS.md`](../AGENTS.md).
