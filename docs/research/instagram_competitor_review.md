# Instagram News and Explainer Channel Review

**Prepared:** 23 December 2026  
**Reference account:** Mews, @mewsinsta  
**Purpose:** Compare relevant Instagram video approaches with TubeProject and identify practical improvements.

## Executive summary

TubeProject already has a useful visual base for Instagram: a 9:16 story export, Hinglish narration, English headlines and captions, branded cards, and a short per-story export path. Its main opportunity is editorial packaging. The current system is designed first for a roughly 8–10 minute, 12-story evening briefing. The strongest Instagram examples make a single story feel complete, recognizable, and worth sharing.

Use Mews as the closest reference for fast India-focused news bites, Brut India for human and visual storytelling, and Firstpost for presenter-led context and a repeatable editorial identity. Keep TubeProject’s source-grounded workflow and make its short exports feel like standalone mini-stories.

## Accounts reviewed

| Account | What it offers as a reference | Public snapshot found |
|---|---|---|
| [Mews, @mewsinsta](https://www.instagram.com/mewsinsta/) | Closest match to the project’s “Mews-inspired” short India-news style. Publicly indexed examples use a short news summary, a referenced video/source, and a follow prompt. | A third-party profile index listed about 248K followers and 6.7K posts. These counts are approximate and may be stale. [Viralist profile index](https://viralist.ai/instagram/creators/mewsinsta). An indexed post example includes a short event summary, a credited video account, and a follow prompt. [Example post snapshot](https://imginn.com/p/Df1oQ3wt4Ur/). |
| [Brut India, @brut.india](https://www.instagram.com/brut.india/) | Strong reference for footage-led human stories, social questions, and explainers with a clear narrative arc. | PicMany showed 4.4M followers and 11 reels among its 12 latest posts, with roughly 1M plays per reel in that snapshot. The sample is recent but small. [Profile and recent-post snapshot](https://picmany.com/brut.india). |
| [Firstpost, @firstpost](https://www.instagram.com/firstpost/) | Strong reference for named presenters, recurring franchises, news context, and a polished publisher identity. | PicMany showed 3.2M followers and about 44.3K plays per reel across seven reels in its 12-post snapshot. One pinned Vantage video had 242.7K plays. Results vary widely by topic and post age. [Profile and recent-post snapshot](https://picmany.com/firstpost). |
| [The Better India, @thebetterindia](https://www.instagram.com/thebetterindia/) | Useful reference for positive, solutions-oriented stories and human-interest packaging. | Its public link hub positions it around people, innovations, and initiatives. The page covers a distinct editorial niche, so it is a format reference rather than a direct daily-news competitor. [Official link hub](https://linktr.ee/TheBetterIndia_). |

### Data limits

Instagram’s public pages did not expose every account and reel consistently during this review. Mews’ profile and video could not be inspected directly, so its visual description is limited to indexed post text and profile metadata. Third-party play counts and follower counts are snapshots, not audited analytics. Different posting dates, audience sizes, topics, and sample sizes make the figures unsuitable as a direct performance ranking. Use TubeProject’s own Instagram Insights for decisions.

## How the videos differ

### Mews

Indexed examples are compact news bites. Captions lead with the event, briefly add context, credit a video or source account, and ask viewers to follow. This is efficient and easy to publish frequently. It can also feel like a feed of individual updates unless each post has a distinct opening and visual progression. The actual reel editing could not be verified here.

### Brut India

The indexed feed is heavily video-led. Recent captions describe people, incidents, and specific moments, often promising a simple story payoff. Topics include rescue operations, public safety, social questions, and people’s experiences. The recent snapshot suggests a high posting rate and broad reach, but TubeProject should learn from the story framing rather than imitate the volume. [Recent examples and snapshot](https://picmany.com/brut.india).

### Firstpost

Firstpost mixes short news videos with presenter-led explainers, interviews, and recurring labels such as Vantage. Its captions often supply context and identify the journalist. The stronger posts make clear why an event matters, while the presenter and franchise provide a recognizable return path. [Recent examples and snapshot](https://picmany.com/firstpost).

### The Better India

The Better India’s focus is solution-oriented and human-centred. Its subject choice and emotional arc are the transferable parts. TubeProject can use this approach when a verified news story contains a concrete person, outcome, or practical consequence.

## TubeProject today

TubeProject already supports a 1080×1920 `mews_9x16` layout, a photo zone with branded lower third, animated captions, English on-screen copy, and Hinglish/Puck narration. It also exports per-story Shorts/Reels and carousels using existing story audio and visuals. The main production profile is still a long briefing with 12 stories, so a short should be treated as a separate editorial cut rather than a compressed miniature of the whole episode. See [current format notes](CURRENT_STATE.md) and [social exporter](../src/social_export.py).

## Recommended improvements

### 1. Give every short a complete story arc

For each selected story, use this sequence:

1. **Opening:** Put the most concrete verified consequence or question on screen immediately.
2. **What happened:** State the core event and who is involved.
3. **Why it matters:** Add one grounded consequence or piece of context.
4. **Close:** Give a concise takeaway, then show a readable source card.

Keep the opening specific to the story. Avoid a long channel intro before the first useful fact.

### 2. Make NAFO recognizable within the first second

Keep the current maroon, magenta, and black visual language, but make the first frame carry the headline and a small NAFO mark. Use the same caption position, type scale, and source treatment across the series. Reserve full-screen cards for the facts that benefit from emphasis, so the feed does not become a repeated slideshow.

### 3. Add more visual evidence and meaningful changes

Use the existing branded cards for verified numbers and comparisons. Where available, add licensed stock video, public-domain footage, or original graphics tied to the story. Maintain visual changes every 3–6 seconds, with cuts motivated by the narration. Keep attribution in the episode manifest and make the source visible in the short’s closing frame.

### 4. Introduce recurring editorial labels

Create a small set of repeatable series names, such as **India in 30 Seconds**, **The Number Behind It**, or **What Changes Now**. Use each only when the story fits. A consistent opening treatment and title card can give the channel a memorable identity without adding an unverified host or changing the required narration voice.

### 5. Select fewer, stronger daily shorts

The pipeline can create a short for each story. Choose a smaller set for Instagram based on public impact, novelty, visual potential, and strength of available sourcing. Keep the longer briefing as the full roundup. This gives the team more room to check the hook, visual match, and source card before posting.

### 6. Use carousels to extend the best explainers

For stories with multiple verified details, pair a Reel with a carousel that lays out the timeline, key numbers, or “what happens next.” Keep each slide to one idea and link each factual claim back to the run’s fetched sources.

## A practical 30-day test

Publish a controlled mix of three formats, using comparable topics where possible:

- **News bite:** event plus immediate consequence.
- **Mini explainer:** event, context, and what changes next.
- **Visual story:** a person, place, or process shown through licensed footage and narration.

Test two opening lines across comparable stories. Change only the opening while keeping the rest of the treatment similar. Review results weekly and avoid deciding from one viral or unusually weak post.

Track these measures in Instagram Insights:

- Three-second view rate and average watch time.
- Completion rate and replays.
- Shares and saves per reach.
- Profile visits and follows per 1,000 plays.
- Posting time and topic category.

Choose winning formats using retention and shares alongside reach. A high play count alone does not show whether viewers understood the story or chose to follow the channel.

## Bottom line

Keep the existing branded 9:16 layout and bilingual presentation. Improve the first second, make each short resolve one story, add more purposeful visual evidence, and use recurring series labels. Treat Mews as the nearest style reference, Brut India as a storytelling reference, and Firstpost as a presenter/franchise reference. Validate the changes against TubeProject’s own retention, sharing, and follow data.
