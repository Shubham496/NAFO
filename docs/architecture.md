# TubeProject — Pipeline Architecture & Data Contracts (`docs/architecture.md`)

## 1. Design Principles

1. **Stage Isolation via `output/YYYY-MM-DD/`**: Every stage reads a deterministic JSON file from the previous stage and writes its own artifact. If rendering fails at 6:30 PM, you can re-run `render` without re-fetching news or re-generating TTS.
2. **Audio-First Timing**: Visual durations are never guessed before speech synthesis. Stage 3 measures each generated WAV via `ffprobe`, and Stage 5 locks every image/card clip to that exact duration.
3. **Human-in-the-Loop Checkpoints**: Fact checking (`script.json`) and final QA (`final.mp4` + `thumbnail.png`) are explicit gates between automated stages.
4. **System Invariants**: Copyright-safe visual sourcing, fact-grounding, secrets hygiene, and language-mode rules are defined in [`AGENTS.md`](../AGENTS.md).

---

## 2. Six-Stage Pipeline Flow

```text
[Stage 1: gather.py]      (6:00 - 6:05 PM)
   config/sources.yaml ──> output/YYYY-MM-DD/stories.json
                                │
[Stage 2: scriptwriter.py] (6:05 - 6:15 PM + Human Fact Check)
   stories.json        ──> output/YYYY-MM-DD/script.json + metadata.json
                                │
[Stage 3: tts.py]         (6:15 - 6:22 PM)
   script.json + config/pronunciation.json ──> audio/beat_*.wav + durations
                                │
[Stage 4: visuals.py]     (6:15 - 6:25 PM, parallelizable with Stage 3)
   script.json + Pexels/Pixabay + Pillow   ──> visuals/beat_*.png + manifest.json
                                │
[Stage 5: assembler.py]   (6:25 - 6:35 PM)
   audio/* + visuals/* + assets/music/*    ──> final.mp4 + captions.srt
                                │
[Stage 6: thumbnail.py & QA/Upload] (6:35 - 6:45 PM QA -> 7:00 PM Publish)
   script.json + visuals/*                 ──> thumbnail.png -> Scheduled Upload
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

### `manifest.json` (Stages 3–5 Output)
Audit log & exact timeline used by `ffmpeg`:
- `schema_version`: integer (`2` current; `1`/omitted legacy)
- `voice_id`: prebuilt Gemini TTS speaker name (e.g., `"Puck"`, or custom `GEMINI_TTS_VOICE_ID` when configured)
- `voice_style_prompt`: optional TTS style instruction if applied
- `beats[]`:
  - `beat_id`
  - `audio_path` & `duration_sec` (measured by `wave`/`ffprobe`)
  - `visual_asset`: `local_path`, `provider` (`"pixabay"` | `"unsplash"` | `"pexels"` | `"public_domain"` | `"local_card"`), `license`, `source_url`, `width`, `height`

---

## 4. Visual Templates & `ffmpeg` Assembly Guidelines

### `mews_9x16` Shorts / Reels Preset (`1080x1920`, `30 fps`)
1. **Top Visual Zone (`y = 0..1240`, ~65%)**: Topic-matched stock photos/clips (Ken Burns zoom/pan), optional AI editorial hooks, and **dark maroon text-story cards** (`#2C060E`) with centered white bold + yellow italic emphasis, switching every `3–4s`.
2. **Word-by-Word Karaoke Captions (`y ~ 1095`)**: 2–4 word chunks in bold white text with a **magenta active-word highlight pill** (`#D926AA`), synced to active speech windows via WAV RMS envelope (or optional `faster-whisper` alignment).
3. **Solid Black Lower-Third (`y = 1240..1906`, ~35%)**:
   - Crisp white-bordered **`[BRAND]`** rectangular badge.
   - Left-aligned **per-line white highlight-strip headline** (bold black sans-serif text on tight per-line `#FFFFFF` bars).
4. **Bottom Gradient Accent (`y = 1906..1920`)**: `14px` horizontal **red → magenta → purple** bar.

### `briefing_16x9` Long-Form Evening Briefing Preset (`1920x1080`, `30 fps`)
1. **Structure (`@PowerTrain`-inspired clean chapters)**: Branded Intro Card -> **3–5 Non-Celebrity Stories** (Black Chapter Divider Card + Ken Burns stock photos + maroon stat callout card with lower-third source tag + bottom caption pill) -> Branded Outro & `1280x720` 4-panel collage thumbnail.
2. **TTS Pacing & Rate-Limit Guard**: Generate narration per story using `models.generate_content` with an explicit `httpx.Client(timeout=30.0)` and `HttpRetryOptions(attempts=1)` (preventing `interactions.create` from stalling on `429` quota exhaustion), falling back cleanly across `gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts` -> `gemini-3.1-flash-tts-preview` (wrapping raw `s16le` PCM into a RIFF WAV header when needed). Measure exact WAV duration via `wave` stdlib and subdivide story audio across visual beats cleanly so narration flows naturally without inter-sentence pauses.
3. **Language Mode**: Follows the mandatory audio/text language rule in [`AGENTS.md`](../AGENTS.md).

### Rendering & Audio Mixing
- **100% Local Pillow -> `ffmpeg` Frame Pipe**: Render composite `RGB` frames directly into `ffmpeg` (`-f rawvideo -pix_fmt rgb24 ... -i pipe:0`) on CPU for fast, pixel-accurate karaoke pills and smooth Ken Burns motion without AI video-generation calls or complex `libass` / `zoompan` overhead. Pre-fit stock photos once (`1.10x`) before per-frame cropping.
- **Audio-First Timing**: Measure each beat WAV via Python `wave` stdlib (or `ffprobe`) *before* frame synthesis.
- **Audio Mixing**:
  - Concatenate beat WAVs cleanly (optional `0.15s` breath between beats).
  - Mix royalty-free music bed from `assets/music/` at `-22 dB` relative to voice (or ducked).
  - Apply `loudnorm=I=-14:TP=-1.0:LRA=7,aresample=44100` on the final render.
