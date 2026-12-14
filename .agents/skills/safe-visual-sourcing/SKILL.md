---
name: safe-visual-sourcing
description: >-
  Use this skill whenever selecting, downloading, filtering, or generating images and
  graphics for TubeProject videos to enforce copyright safety, resolution standards, and
  visual relevance.
---

# Copyright-Safe Visual Sourcing & Branded Cards

## Non-Negotiable Copyright Rules

1. **NEVER scrape or reuse images from news articles** (Reuters, AP, Getty, AFP, news blogs). They carry high DMCA strike risk.
2. **Allowed visual sources only**:
   - Commercial-safe stock APIs (`Pexels`, `Pixabay`, `Unsplash`) queried by *topic/concept* rather than proprietary event photos.
   - Locally rendered **branded graphics** (headline cards, stat callouts, timelines, quote cards) generated via Python/Pillow or HTML-to-image.
   - Explicitly verified public-domain / Creative Commons assets (e.g., NASA, government press portals where license explicitly permits reuse).
   - Optional selective AI illustrations (`gemini-nano-banana-2.1`) only for abstract concepts, marked clearly in the run manifest.

## Quality & Orientation Filters

- **Long-form (`16:9`)**: Landscape images only (`width > height`), minimum `1920x1080` (or clean crop without stretching).
- **Shorts (`9:16` / `mews_9x16`)**: Portrait images (`height >= width` or clean crop into the `1080x1240` top visual zone), minimum `1080px` width.
- **Visual Pacing**: Plan 1 visual change every **3–5 seconds** by alternating stock photos (with slow Ken Burns zoom/pan), dark maroon emphasis cards (white bold + yellow italic text), and optional AI hook graphics.
- **No Watermarks, Mockups, or Clutter**: Reject any image with watermarks, bright green-screen laptop/phone mockups, low resolution, or unrelated stock clichés (e.g., generic smiling office people for a cybersecurity breach).

## Verification Steps

1. Record every downloaded asset's source URL, provider, and license in `output/YYYY-MM-DD/manifest.json`.
2. Confirm every beat in `script.json` has a resolved local asset path before invoking `ffmpeg`.
