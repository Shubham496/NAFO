# Copyright, Fact-Grounding & YouTube Policy Guide (`docs/copyright_and_policy.md`)

This document defines the safety rules protecting **TubeProject** from DMCA copyright strikes, YouTube Partner Program rejection, and misinformation errors.

---

## 1. Visual Copyright Rules

### Prohibited Visuals (Never Automate These)
- **Scraped News Photos**: Images embedded in RSS feeds, `og:image` meta tags, or news articles (Getty Images, AP, Reuters, AFP, Bloomberg, PTI, etc.). Even if an article is public, its photo is almost always separately licensed.
- **Unverified Google Image Search Downloads**: Random web images carry unknown copyright and can trigger Content ID claims or strikes.
- **Watermarked Stock Previews**: Any asset containing Shutterstock, iStock, Adobe Stock, or Alamy watermarks.

### Safe Visuals (Approved for Automated Assembly)
1. **Commercial-Free Stock APIs (Topic-Matched)**:
   - **Pexels API** & **Pixabay API**: Free commercial use without mandatory attribution (still log source URLs in `manifest.json` and optionally credit in descriptions).
   - **Unsplash API**: Respect Unsplash API terms (track downloads properly via API if used; avoid trademarked logos/identifiable faces in sensitive contexts).
2. **Locally Rendered Branded Graphics (Zero Copyright Risk)**:
   - Headline cards, breaking-news lower-thirds, bullet-point summaries, timeline cards, and stat/chart callouts generated in Python (`Pillow` / HTML-to-image).
   - These raise perceived production value and eliminate copyright risk on stories where stock photos are too generic.
3. **Explicitly Verified Public Domain / Open Press Portals** *(optional)*:
   - NASA imagery, official open government portals (only where reuse is explicitly permitted by license), or verified CC0/PD Wikimedia assets.

---

## 2. YouTube Monetization ("Reused / Repetitious Content") Protection

YouTube frequently rejects channels that appear to be mass-produced slideshows reading scraped headlines. To avoid this:
- **Synthesize, Don't Copy-Paste**: Combine 2–3 reputable sources into original explanatory writing (*What happened -> Why it matters -> What to watch next*). Never read RSS snippets verbatim.
- **Consistent Branded Packaging**: Use a recurring intro sting, branded headline/stat cards, lower-third source citations, and a fixed custom narrator voice (`gemini-3.8-flash-tts` Voice Design).
- **High Visual Pacing**: Switch visuals (photo -> card -> different photo angle) every **3–6 seconds** with subtle Ken Burns motion and clean captions.
- **Human Editorial Selection**: Review which 3–5 stories make the cut at 6:10 PM rather than blindly rendering everything in a feed.

---

## 3. YouTube "Altered or Synthetic Content" & Voice Rules

- **Voice Replication**: **Never** clone or replicate a real person's voice without explicit written permission. Use **Voice Design** (a synthetic original persona created by prompt) for the channel host.
- **Disclosure Check**: If any episode includes realistic AI-generated visuals or realistic synthetic scenes that viewers could mistake for real footage, enable YouTube Studio's *"Altered or synthetic content"* disclosure checkbox on upload.

---

## 4. News Fact-Grounding & Ad-Suitability Checklist

Before approving `script.json` at 6:15 PM:
- [ ] Every number, date, percentage, quote, and entity name matches the fetched `stories.json` sources.
- [ ] No stale stories (>24 hours old) are presented as breaking today.
- [ ] Source names are cited cleanly on screen and in the video description.
- [ ] Sensitive news topics use calm, objective language (avoid sensationalized/graphic phrasing that triggers YouTube limited-ads demonetization).
