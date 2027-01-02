# Instagram Live Audit & Action Plan (`@news_and_facts_only`)

**Date:** 2 January 2027  
**Logged-in Account Audited:** `@news_and_facts_only` (`NAFO | News & Facts Only`)  
**Competitors Benchmarked Live:** `@mewsinsta` (`Mews`, primary reference) & `@brut.india` (`Brut India`, secondary benchmark)  
**Related Prior Notes:** [`instagram_competitor_review.md`](instagram_competitor_review.md) (23 Dec 2026), [`../tasks/nafo_reels_improvement_tasks.md`](../tasks/nafo_reels_improvement_tasks.md) (26 Dec 2026)

---

## 1. Strategic Decisions (Owner Direction — 2 Jan 2027)

1. **Reels and Posts (carousels) are made separately going forward.**
   - Do **not** auto-generate and publish a Reel and a 6-slide carousel for the exact same `story_id` back-to-back.
   - Assign distinct stories to Reels vs. Posts so the profile grid never shows duplicate covers side-by-side.
2. **Prioritise news that goes viral / gets shared more easily** *(strictly compliant with `AGENTS.md` Rules #16 & #19)*.
   - Favour concrete, immediate, visual, high-stakes verified stories: public safety / rescue / extreme weather, direct wallet / tax / price / job / exam / policy impact, civic accountability, and major tech/consumer shifts.
   - Keep **zero celebrity/gossip news**, **zero invented claims**, and **full source attribution** in every episode manifest.

---

## 2. Live Audit Snapshot (2 Jan 2027)

| Metric / Signal | `@news_and_facts_only` (Us) | `@mewsinsta` (Primary) | `@brut.india` (Benchmark) |
| :--- | :--- | :--- | :--- |
| **Followers / Posts** | `7` / `131` | `280K` / `8,472` | `4.4M` / `19,102` (verified) |
| **Recent Reel Views** | `10–118` (1 outlier: **`557`**, Himachal Chamba avalanche) | `25.5K–175K` (outliers: `320K`, `487K`) | `93.6K–1.4M` |
| **Engagement Observed** | `0` comments across inspected posts; `0–4` likes | Hundreds to `1,000+` comments on top clips (+ FB cross-posted comments) | `18–277+` comments; `710–14.3K` likes |
| **Posting Cadence** | Bursts every ~30–120 min (`30` Reels in ~4 days, Dec 29–Jan 1) | ~4–6 posts/day spaced **1–3+ hrs apart** (1–2 Reels/day) | ~5–6 Reels/day spaced **2–6 hrs apart** |
| **Reel vs. Carousel** | Same `story_id` duplicated back-to-back in the same minute | Distinct stories for `/p/` posts vs. `/reel/` clips | Footage-led Reels |
| **Bio / Link / Highlights** | `Watch Full Briefing 👇` **with no link**; no Highlights | Category-only bio; no link/Highlights | Working link (`www.brut.media/in`) + `14+` Highlights |

> **Data limits:** Metrics are point-in-time public snapshots from a logged-in browser session. Account age, follower count, and Facebook cross-posting strongly affect raw view totals. Always judge changes using `@news_and_facts_only` Instagram Insights (3-second hold, avg watch time, shares/saves per reach, profile visits, follows per 1K plays).

---

## 3. Root-Cause Findings (Observed vs. Codebase)

| # | Gap Identified | Evidence Observed Live | Code / Ops Root Cause |
| :--- | :--- | :--- | :--- |
| **1** | **Robotic captions with raw URLs & `#Shorts`** | Every post used identical headline + 4 `•` bullets + raw unclickable `https://...` URL + `#NAFO #NewsAndFactsOnly #IndiaNews #Shorts #Reels` (0 comments across all posts). | `_write_story_caption()` in `src/social_export/models.py` + `format_label="Shorts #Reels"` in `src/social_export/shorts.py`. |
| **2** | **Duplicate Reel + Carousel grid & 30-min bursts** | Posts tab alternated Reel + 6-slide carousel for the same story within the same minute; Motor Vehicles Amendment Bill appeared twice. | `build_social_queue()` in `src/meta_uploader/queue.py` interleaves Reel and Carousel for each `story_id` back-to-back; `export_episode_social()` defaults to exporting both for every story. |
| **3** | **Weak visual consistency & text-only fallback covers** | Alternating photo-split covers with solid bright-blue text-only covers (`12–67` views); reused generic stock photos across unrelated stories (Snapchat & Google AI hack; Hasina extradition & Delimitation Commission). | Stories lacking unique verified stock photos still export to Reels using `local_card` covers; heavy boxed borders clutter 9:16 thumbnails. |
| **4** | **Story mix skews dry/bureaucratic vs. high-stakes** | Highest outlier (`557` views, `8` shares) was **Himachal Chamba avalanche** (vivid, urgent safety event), whereas dry bills/notices pulled `10–35` views. | `gather` ranking & `scriptwriter` selection do not explicitly score shareability/visual stakes alongside tier-1 recency. |
| **5** | **Broken bio CTA & missing trust assets** | Bio says `Watch Full Briefing 👇` with no clickable link below it and zero Story Highlights. | Profile configuration on Instagram (owner action). |

*Copyright boundary:* `@mewsinsta` and `@brut.india` rely heavily on viral/social/broadcast clips. TubeProject intentionally **does not** scrape third-party news or viral clips — our compliant levers are **photo/licensed-video-led covers (never text-only fallback covers)**, cleaner overlays with lighter boxes, unique story-matched visuals, sharper hooks, and separate Reel/Post curation.

---

## 4. Prioritized Task Breakdown

Execute **1–2 subtasks per slice** on a dedicated branch from `dev` and track canonical completion status in [`../ROADMAP.md`](../ROADMAP.md).

- **`IG-1` (`P1`) — Rewrite Instagram captions (no raw URLs, no `#Shorts`, topic hashtags)**
  - **Files:** `src/social_export/models.py`, `src/social_export/shorts.py`, `src/social_export/carousel.py`, `tests/test_social_export.py`
  - **Done when:** `_write_story_caption()` outputs a clean headline + concise narrative summary (preferring `english_text` sentences over bullet fragments, no `• ` prefixes) + `Source: <source_name>` (no raw URLs) + up to 5 deterministic lowercase topic hashtags (no `#Shorts` on Reels/IG, includes `#nafo`).

- **`IG-2` (`P1`) — Separate Reels vs. Posts production & scheduling**
  - **Files:** `src/social_export/cli.py`, `src/meta_uploader/queue.py`, `src/meta_uploader/cli.py`, `tests/test_social_export.py`, `tests/test_meta_uploader.py`
  - **Done when:** Reels and Posts (carousels) select disjoint story sets (separate `--reel-story-ids` / `--post-story-ids` or separate `--shorts-only` / `--posts-only` runs), `build_social_queue()` refuses or prevents back-to-back Reel+Carousel pairing on the same `story_id`, and default posting spacing is **≥ 120–180 minutes** apart.

- **`IG-3` (`P2`) — Prioritise higher-shareability / viral-ready verified stories**
  - **Files:** `src/gather/clustering.py`, `config/sources.yaml`, `src/scriptwriter/prompts.py`, `tests/test_gather.py`
  - **Done when:** Story ranking adds a transparent, grounded **shareability signal** (public safety/weather/rescue, direct wallet/tax/price/job/exam impact, civic accountability, high visual potential) while preserving strict 24h cutoff, tier-1 sourcing, fact-grounding, and zero celebrity/gossip filtering.

- **`IG-4` (`P2`) — Cleaner 9:16 Reels visual packaging & photo-required cover gate**
  - **Files:** `src/social_export/shorts.py`, `src/cards.py`, `src/visuals/resolver.py`, `tests/test_social_export.py`
  - **Done when:** IG Reels skip or warn on stories whose opening/cover frame is a solid-blue text-only fallback card, prevent cross-story duplicate stock photo covers within the same day's IG batch, and lighten border/box density on 9:16 covers.

- **`IG-5` (`P2`, Owner Action) — Profile conversion & Facebook cross-posting check**
  - Add YouTube channel link below `Watch Full Briefing 👇` (or update CTA copy).
  - Add 2–3 Story Highlights (*Daily Briefing*, *Explainers*, *How We Verify*).
  - Verify Facebook Page Reels cross-posting is active (visible driver of `@mewsinsta`'s comment velocity).

- **`IG-6` (`P3`) — 30-day controlled test & Insights baseline**
  - Compare 10 baseline Reels against post-`IG-1`..`IG-4` batches at 48 hours post-publish: 3s view rate, average watch time, shares/saves per reach, profile visits, and follows per 1K plays.
  - Keep changes that improve watch time and shares across multiple Reels, not single outliers.
