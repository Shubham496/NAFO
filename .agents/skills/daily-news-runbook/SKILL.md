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

1. **6:00 – 6:05 PM (`gather`)**: Fetch last-24h articles from curated sources in `config/sources.yaml`, filter out blocked/celebrity/gossip topics silently, deduplicate overlapping stories, and rank top 3–5 candidates into `output/YYYY-MM-DD/stories.json`.
2. **6:05 – 6:15 PM (`script` + Human Gate #1)**:
   - Generate `output/YYYY-MM-DD/script.json` with a hook, 3–5 concise stories (*What happened -> Why it matters -> What's next*), **Hindi spoken narration (`hi_audio_en_text`)**, English on-screen cards/headlines/captions, beat-level visual cues, and explicit source citations. Never write meta-exclusion labels (e.g., *"no celeb news"*) onto cards or scripts.
   - **Pause for human review**: Confirm story selection, dates, numbers, names, and tone before rendering audio/video.
3. **6:15 – 6:35 PM (`tts` + `visuals` + `render`)**:
   - Generate **Hindi** voiceover audio (`Puck`) per story/beat (using `config/pronunciation.json`); never substitute English audio unless explicitly instructed.
   - Source copyright-safe visuals (see `safe-visual-sourcing` skill) and render branded headline/stat cards.
   - Assemble final video (`output/YYYY-MM-DD/final.mp4`), captions (`.srt`), and thumbnail (`thumbnail.png`).
4. **6:35 – 6:45 PM (Human Gate #2)**: Inspect `final.mp4` (audio sync, pronunciation, visual relevance) and `thumbnail.png`.
5. **6:45 – 7:00 PM (`upload`)**: Upload as **Scheduled for 7:00 PM** (or save locally for manual upload) so YouTube finishes 1080p HD processing before release.

## Validation Checks

- Verify every claim in `script.json` maps to a fetched URL in `stories.json`.
- Verify `final.mp4` exists, has non-zero audio & video streams via `ffprobe`, and matches target resolution (`1920x1080` or `1080x1920`).
- Verify `metadata.json` includes title, description with source credits, timestamps/chapters, and tags.
