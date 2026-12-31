---
name: daily-news-runbook
description: >-
  Use this skill when running or orchestrating the daily 6:00 PM to 7:00 PM news video
  production workflow (fetching last-24h news, generating fact-grounded scripts, running
  human QA checkpoints, assembling video, and preparing scheduled YouTube upload metadata).
---

# Daily News Production Runbook (6:00 PM -> 7:00 PM)

Follow this staged runbook whenever executing or validating a daily news episode in `output/YYYY-MM-DD/`.

## Target Timeline

1. **6:00 – 6:05 PM (`gather`)**: Fetch last-24h articles from curated sources in `config/sources.yaml`, filter out blocked/celebrity/gossip topics silently, deduplicate overlapping stories, and rank top 10 candidates into `output/YYYY-MM-DD/stories.json`.
2. **6:05 – 6:15 PM (`script` + Human Gate #1)**:
   - Generate `output/YYYY-MM-DD/script.json` with a hook, 10 concise stories (*What happened -> Why it matters -> What's next*), narration in the mandatory language mode defined in `AGENTS.md`, English on-screen cards/headlines, beat-level visual cues, and explicit source citations. Never write meta-exclusion labels (e.g., *"no celeb news"*) onto cards or scripts.
   - **Pause for human review**: Confirm story selection, dates, numbers, names, and tone before rendering audio/video.
3. **6:15 – 6:35 PM (`tts` + `visuals` + `render` + `qa`, without `--social`)**:
   - Run the main pipeline **without** `--social` so rework never burns ~2.5–3 min rebuilding per-story Reels/carousels before sign-off:
     ```powershell
     python -m src.pipeline all --qa --date YYYY-MM-DD
     ```
   - Generate voiceover audio per story/beat (using `config/pronunciation.json` and the active voice configured per `AGENTS.md` / `config/channel.yaml`).
   - Source copyright-safe visuals (see `safe-visual-sourcing` skill) and render branded headline/stat cards.
   - Assemble final video (`output/YYYY-MM-DD/final.mp4`), captions (`.srt`), thumbnail (`thumbnail.png`), and `qa_report.json`.
4. **6:35 – 6:45 PM (AI Pre-Handoff Review -> Human Gate #2)**: First, run the mandatory AI video review using the lowest-token method per `AGENTS.md` Rule #22 (beat-level `ffmpeg` keyframe contact sheets + transition boundaries + `thumbnail.png` + `qa_report.json`, plus targeted audio/`chapter_XX.mp4` checks as needed — never watch all `chapter_*.mp4` parts separately on a full pass). Fix any visual mismatches, overlaps, or unreadable text before asking the owner to inspect `final.mp4` and record Human Gate #2 sign-off:
   ```powershell
   python -m src.video_review --date YYYY-MM-DD --approve
   ```
5. **6:45 – 7:00 PM (Post-Gate Social Export + `upload`)**:
   - Only **after** Human Gate #2 sign-off (`qa_report.json` passed and `video_review.json` approved), export per-story `9:16` Reels/Shorts and `4:5` Instagram carousels:
     ```powershell
     python -m src.social_export --date YYYY-MM-DD
     ```
   - Upload `final.mp4` as **Scheduled for 7:00 PM** (or save locally for manual upload) so YouTube finishes 1080p HD processing before release.

## Validation Checks

- Verify every claim in `script.json` maps to a fetched URL in `stories.json`.
- Verify `final.mp4` exists, has non-zero audio & video streams via `ffprobe`, and matches target resolution (`1920x1080` or `1080x1920`).
- Verify `metadata.json` includes title, description with source credits, timestamps/chapters, and tags.

## Failure Policy & Safe Resume (`run.json`)

Every pipeline run persists per-stage status (`pending|done|failed`), timestamps, artifact paths, input file hashes, `language_mode`, and `config_hash` to `output/YYYY-MM-DD/run.json`.

- **TTS quota exhaustion (`429` / `RESOURCE_EXHAUSTED`)**: When all configured Gemini TTS fallback models fail with quota/rate errors, the pipeline **stops cleanly**, marks `tts` as `failed` (`failure_kind: "quota_exhausted"`), prints recovery instructions, and **never falls back to English audio**. Wait for quota reset (or owner decision) before resuming.
- **Resume automatically from last valid checkpoint**:
  ```powershell
  python -m src.pipeline all --qa --resume-from auto --date YYYY-MM-DD
  ```
  Skips completed stages whose `config_hash`, `language_mode`, artifact files, and primary input hashes still match `run.json`. If `script.json`, config, or `language_mode` changed, downstream stages automatically re-run.
- **Resume from an explicit stage** (e.g., after quota reset or manual fix):
  ```powershell
  python -m src.pipeline all --qa --resume-from tts --date YYYY-MM-DD
  ```
  Cached beat WAVs in `audio/tts_cache.json` are reused automatically unless `--force-tts` is set. Stage 2 human approval (`approved=True`) remains enforced whenever starting at or after `tts` without `--allow-unapproved`.
- **Re-run a single stage only** (e.g., re-render video without regenerating script/audio):
  ```powershell
  python -m src.pipeline render --date YYYY-MM-DD
  ```
