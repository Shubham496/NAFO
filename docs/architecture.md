# TubeProject — Pipeline Architecture & Data Contracts (`docs/architecture.md`)

## 1. Design Principles

1. **Stage Isolation via `output/YYYY-MM-DD/`**: Every stage reads a deterministic JSON file from the previous stage and writes its own artifact. If rendering fails at 6:30 PM, you can re-run `render` without re-fetching news or re-generating TTS.
2. **Audio-First Timing**: Visual durations are never guessed before speech synthesis. Stage 3 measures each generated WAV via `ffprobe`, and Stage 5 locks every image/card clip to that exact duration.
3. **Human-in-the-Loop Checkpoints**: Fact checking (`script.json`) and final QA (`final.mp4` + `thumbnail.png`) are explicit gates between automated stages.
4. **System Invariants**: Copyright-safe visual sourcing, fact-grounding, secrets hygiene, and language-mode rules are defined in [`AGENTS.md`](../AGENTS.md).

---

## 2. Six-Stage Pipeline Flow

```text
[Stage 1: gather.py]       (6:00 - 6:05 PM)
   config/sources.yaml + trends ──> output/YYYY-MM-DD/stories.json
                                       │
[Stage 2: scriptwriter/] (6:05 - 6:15 PM + Human Fact Check Gate)
   stories.json        ──> output/YYYY-MM-DD/script.json + metadata.json
                                       │
[Stage 3: tts/]          (6:15 - 6:22 PM, isolated; concurrent with Stage 4)
   script.json + pronunciation.json ──> audio/batch_*.wav -> DP split
                                    ──> audio/beat_*.wav + audio/narration_full.wav
                                    ──> audio/tts_cache.json + audio/timings.json
                                       │
[Stage 4: visuals/ + cards.py + visual_qa.py + stock_catalog.py]
   script.json + assets/stock/catalog.db + Unsplash/Pixabay/Wikimedia + Pillow
                                    ──> visuals/*.png (cards only) + visuals/visuals.json
                                       │ (stock/PD images referenced directly in assets/stock/)
[Stage 5: assembler/ + optional caption_timing.py]    (6:25 - 6:35 PM)
   timings.json + visuals.json + assets/music/*
                                    ──> manifest.json + final.mp4 + captions.srt
                                       │
[Stage 6: thumbnail.py, social_export.py, qa.py, uploader.py, meta_uploader.py] (6:35 - 6:45 PM QA -> 7:00 PM)
   script.json + manifest.json      ──> thumbnail.png + social/* + qa_report.json
                                    ──> upload_result.json (private / scheduled 19:00 IST)
                                    ──> social_queue.json (R2 + .github/workflows/social_publish.yml)
[Ops Index: run_log/]            ──> logs/run_logs.db (pipeline_runs, activity_logs, media_files, published_stories)
```

---

## 3. Core Artifact Schemas (`output/YYYY-MM-DD/`)

### `stories.json` (Stage 1 Output)
Contains ranked, deduplicated news clusters from the last 24 hours:
- `run_date`: ISO date (`YYYY-MM-DD`)
- `cutoff_utc`: 24-hour lookback timestamp
- `stories[]`:
  - `id`: short deterministic hash
  - `title`: original headline
  - `source_name`: e.g., `"Reuters"`, `"PIB"`, `"TechCrunch"`
  - `url`: canonical article URL
  - `published_at`: ISO-8601 timestamp
  - `summary_text`: clean extracted plain text (no scraped article images)
  - `cluster_sources[]`: additional corroborating source URLs

### `script.json` (Stage 2 Output)
Fact-grounded episode blueprint reviewed before audio/video generation:
- `schema_version`: integer (`2` for current schema; `1`/omitted accepted as legacy)
- `approved`: boolean (`false` until human verification)
- `language_mode`: `"hinglish_audio_en_text"` (deprecated alias `"hi_audio_en_text"` mapped with warning) or `"en_audio_en_text"`
- `voice`: prebuilt Gemini TTS speaker name (default `"Puck"`)
- `voice_style_prompt`: optional natural-language style instruction for TTS
- `episode_title`: working title
- `stories_used[]`: list of story IDs & source URLs
- `beats[]`: ordered 3–6 second narration/visual segments (discriminated union on `visual_type`):
  - `beat_id`: e.g., `"beat_01"`
  - `story_id`: linked story ID
  - `section`: `"hook"` | `"intro"` | `"story"` | `"context"` | `"outro"`
  - `narration`: raw spoken text
  - `tts_text`: pronunciation-normalized text (from `config/pronunciation.json`)
  - `caption_text`: spoken caption text for karaoke/subtitles (defaults to `narration`)
  - `english_text`: optional complete English translation of the beat shown in one clean reading box per beat
  - `on_screen_headline`: concise English headline shown in lower-thirds and cards
  - `visual_type`: `"stock_photo"` | `"headline_card"` | `"chapter_card"` | `"stat_card"` | `"quote_card"`
  - `stock_query`: topic search string (set only when `visual_type == "stock_photo"`)
  - `card`: structured object (`headline`, `stat_value`, `stat_label`, `stat_note`, `source_label`; set only for card types)
  - `on_screen_source`: short citation string (e.g., `"Source: The Hindu"`)
  - `motion`: `"zoom_in"` | `"zoom_out"` | `"pan_left"` | `"pan_right"` | `"static"`

### `metadata.json` (Stage 2 YouTube Metadata)
Upload-ready YouTube metadata generated alongside `script.json`:
- `schema_version`: integer (`2` current; `1`/omitted legacy)
- `title`: channel-branded episode title (`<= 100` chars)
- `description`: episode summary, chapter timestamps, and full verified source links
- `chapters[]`: list of `{"time": "HH:MM:SS", "title": "..."}` entries
- `tags[]` & `hashtags[]`: topic keywords and channel hashtags
- `cta`: channel call-to-action line
- `language_mode`: `"hinglish_audio_en_text"` | `"en_audio_en_text"`
- `privacy_status`: enforced `"private"` (scheduled at `19:00` IST after human QA)

### `audio/timings.json` & `audio/narration_full.wav` (Stage 3 Output)
Stage 3 synthesizes uncached beats cleanly in batches (`strategy="single_batch"` by default, joining beats with `" <short pause> <short pause> "` up to `1800` chars / `18` beats per API call to conserve the `10 RPD` free-tier TTS quota; or `per_segment` for single-beat calls), then splits each `audio/batch_XX.wav` (`24 kHz` mono `s16le` PCM) into per-beat WAVs via dynamic programming (`split_pcm_by_dp_silences`):
- **DP Silence Split & Tolerances**: Computes a `20 ms` RMS envelope (`hop_ms=20`) smoothed across both `+/-2` frames (`100ms`, `smooth_energy`) and `+/-4` frames (`180ms`, `wide_energy`). Dynamic programming chooses `K - 1` cuts balancing silence-valley cost (`300.0 * smooth_energy^2 + 120.0 * wide_energy^2`) against segment-span error (`0.1 * seg_err^2`) and global-target error (`0.3 * glob_err^2`) with `min_segment_sec=0.5` minimum spacing (clamped to `(m - 1) // K` for shorter clips). Model fallback chains are configured via `config/channel.yaml` (`audio.tts_model`, `audio.tts_draft_model`, `audio.tts_fallback_models`).
- **Segment Count Mismatch / Fallback**: The DP splitter always emits **exactly `K` segments** matching the `K` beats in the batch (`len(segments) == len(batch)`). If the buffer is ultra-short (`m < 2 * K`), it falls back to uniform sample slicing; if no finite DP path satisfies `min_segment_sec`, it falls back to cutting directly at the proportional text-length target positions.
- **Boundary Trim & Full Concat**: `trim_pcm_silence` strips multi-second boundary dead air (threshold `max(120.0, peak_rms * 0.08)`, preserving `0.06s` lead and `0.10s` tail) before writing `audio/beat_XX.wav` and caching per-beat SHA-256 fingerprints in `audio/tts_cache.json`. `concat_beat_wavs` stitches all beats into `audio/narration_full.wav` with `gap_between_beats_sec` (`0.15s`) and `gap_between_stories_sec` (`0.45s`) silence gaps, measuring exact durations via `wave` stdlib (falling back to `ffprobe`).
- **`audio/timings.json` (`TtsTimingsReport`)**:
  - `schema_version`: integer (`2` current; `1`/omitted legacy)
  - `run_date`, `voice_id`, `voice_style_prompt`, `language_mode`, `tts_strategy`
  - `total_duration_sec`: measured duration of `audio/narration_full.wav`
  - `full_audio_path`: path to `audio/narration_full.wav`
  - `beats[]` (`BeatAudioTiming`): `beat_id`, `story_id`, `audio_path`, `duration_sec`, `sample_rate`, `channels`, `tts_model`, `speech_windows[]` (`start_sec`, `end_sec`, `rms`)

### `visuals/visuals.json` (Stage 4 Output)
Isolated Stage 4 visual resolution artifact (`VisualsManifest`, never touches `audio/timings.json` or `manifest.json`):
- `schema_version`: integer (`2` current)
- `run_date`, `style_preset`
- `assets[]` (`VisualAsset`): `beat_id`, `local_path` (points directly to `assets/stock/<category>/...` for stock/PD assets or `output/YYYY-MM-DD/visuals/` for rendered branded cards), `provider` (`"pixabay"` | `"unsplash"` | `"pexels"` | `"public_domain"` | `"local_card"`), `license`, `source_url`, `width`, `height`, `catalog_asset_id` (SQLite primary key in `assets/stock/catalog.db` when reused/indexed), `story_source_url`

### `manifest.json` (Stage 5 Merged Output)
Merged by Stage 5 (`src/assembler/`: `merge_stage_manifests`) from `audio/timings.json` + `visuals/visuals.json` (with read-compat fallback to pre-existing `manifest.json` when either per-stage artifact is absent):
- `schema_version`: integer (`2` current; `1`/omitted legacy)
- `voice_id`: prebuilt Gemini TTS speaker name (e.g., `"Puck"`, or custom `GEMINI_TTS_VOICE_ID` when configured)
- `voice_style_prompt`: optional TTS style instruction if applied
- `beats[]`:
  - `beat_id`
  - `audio_path`, `duration_sec` (measured by `wave`/`ffprobe`) & optional gap-aware `start_sec` (`BeatTiming`, Task 8.6)
  - `visual_asset`: `local_path`, `provider` (`"pixabay"` | `"unsplash"` | `"pexels"` | `"public_domain"` | `"local_card"`), `license`, `source_url`, `width`, `height`

---

## 4. Visual Templates & `ffmpeg` Assembly Guidelines

Active theme preset: **`nafo_cobalt_redesign`** (`#1A3FD4` cobalt, `#0C1747` deep navy, `#FFD23F` signal yellow, `#FFFFFF` pure white; `Archivo` typography; flat `NAFO ■` wordmark; hard-cut card boundaries via `concat=n=2`). Legacy `mews_9x16` maroon/magenta styling remains archived in `config/theme.yaml`.

### `mews_9x16` Shorts / Reels Preset (`1080x1920`, `30 fps`)
1. **Top Visual Zone**: Topic-matched stock photos (Ken Burns motion) and fail-closed cobalt/navy emphasis cards (hero stat, before-vs-after, 3 key points), switching every `3–6s`.
2. **Reading Strip & Captions**: Complete-sentence `english_text` overlay box (with `#FFD23F` accent bar) and optional word-by-word synced captions.
3. **Source Bar & Safe Zone**: Flat **`NAFO ■`** wordmark and crisp `#FFFFFF` rectangular source bar (`#0C1747` bold text) inside the `220px 80px 380px` Instagram Reel safe zone.

### `briefing_16x9` Long-Form Evening Briefing Preset (`1920x1080`, `30 fps`)
1. **Structure (`skip_intro_card: true` cold open)**: Opens directly on Story 1 -> curated non-celebrity stories (hard-cut branded chapter/stat/quote cards + Ken Burns stock photos + left-panel overlay with `#FFFFFF` source bar) -> Branded Outro & `1280x720` thumbnail.
2. **TTS Pacing & Rate-Limit Guard**: Generate narration per story using `models.generate_content` with an explicit `httpx.Client(timeout=30.0)` and `HttpRetryOptions(attempts=1)` (preventing `interactions.create` from stalling on `429` quota exhaustion), falling back cleanly across `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview` (wrapping raw `s16le` PCM into a RIFF WAV header when needed). Measure exact WAV duration via `wave` stdlib and subdivide story audio across visual beats cleanly so narration flows naturally without inter-sentence pauses.
3. **Language Mode**: Follows the mandatory audio/text language rule in [`AGENTS.md`](../AGENTS.md).

### Rendering & Audio Mixing
- **100% Local Pillow -> `ffmpeg` Frame Pipe**: Render composite `RGB` frames directly into `ffmpeg` (`-f rawvideo -pix_fmt rgb24 ... -i pipe:0`) on CPU for fast, pixel-accurate karaoke pills and smooth Ken Burns motion without AI video-generation calls or complex `libass` / `zoompan` overhead. Pre-fit stock photos once (`1.10x`) before per-frame cropping.
- **Audio-First Timing**: Measure each beat WAV via Python `wave` stdlib (or `ffprobe`) *before* frame synthesis.
- **Audio Mixing**:
  - Concatenate beat WAVs cleanly (optional `0.15s` breath between beats).
  - Mix royalty-free music bed from `assets/music/` at `-22 dB` relative to voice (or ducked).
  - Apply `loudnorm=I=-14:TP=-1.0:LRA=7,aresample=44100` on the final render.
