# NAFO Reels: Improvement Task List

For Shubham · @news\_and\_facts\_only · 26 December 2026

## Goal

Make each reel one clear story that people watch to the end, save and share. The current video setup is built mainly around a long evening briefing, so treat every reel as its own edit.

This list comes from the ChatGPT review, the Gemini review and my earlier advice. None of us checked your actual reels or Insights, and I haven’t seen your code. Confirm each item against both before changing it.

## Verdict on the two reviews

| Point | ChatGPT | Gemini | Decision |
| --- | --- | --- | --- |
| Strong opening | Show consequence or question first | 8–10 word hook | Use both |
| Story shape | Hook, event, why it matters, source | Shorter, friendlier sentences | Use both |
| Visual changes | Every 3–6 seconds | Every 2.5–4 seconds | Start at 3–4 seconds, then test |
| Volume | Fewer, stronger shorts | Not a main point | Start with 3 a day |
| Comment or share cue | Not a main point | End every reel with one | Only when a real question fits |
| Carousels | For the best explainers | Every evening | Best stories only, later |
| Sound effects, human intro | Not suggested | Suggested | Later |
| Evidence quality | States its data limits | More confident, less hedged | Treat all follower and engagement figures as rough |

Overall, ChatGPT’s review is the safer base. Gemini’s is more useful for specific build ideas.

## Do first: script

| Task | Where to change | Done when |
| --- | --- | --- |
| Open on the consequence or question, at most 10 words, with no intro | src/scriptwriter.py | Headline is on screen in the first frame and the source supports it |
| Use the shape: hook, what happened, why it matters, takeaway, source | src/scriptwriter.py | Each reel makes sense on its own |
| Target 25–40 seconds per reel | src/scriptwriter.py, config/channel.yaml | Exports fall in range |
| Write short, conversational Hinglish and vary transitions | src/scriptwriter.py, config/pronunciation.json | It sounds natural when you listen back |

## Do next: visuals

| Task | Where to change | Done when |
| --- | --- | --- |
| Add cards for a big number, before vs after, and 3 key points | src/cards.py | Each reel uses a card where the facts support it |
| Change the visual every 3–4 seconds, matched to narration | config/channel.yaml, src/visuals.py | No image sits idle or repeats within a reel |
| Keep one caption position, type scale and NAFO mark | src/cards.py | The first frame is recognisably yours |
| End on a readable source card | src/cards.py, src/social\_export.py | The source can be read on a phone |

## Do next: publishing

- [ ] Pick 3 stories a day by impact on money, jobs, exams, tech or daily life.
- [ ] Choose 2–3 series names, such as What Changes For You and The Number Behind It.
- [ ] Use Instagram’s AI label where the AI voice or visuals call for it, and check Meta’s current rule.
- [ ] Review each reel before posting: facts, hook, pronunciation, visual match and source.

## Keep as it is

- Hinglish narration with the Puck voice and English on-screen text.
- The `nafo_cobalt_redesign` look (`#1A3FD4` cobalt, `#0C1747` navy, `#FFD23F` yellow, `Archivo`; legacy maroon/magenta archived).
- The rule against scraped news images. Use licensed, public-domain or your own visuals.
- The longer briefing as the full roundup.

## 2-week test

1. Note your current numbers for the last 10 reels as a baseline.
2. Week 1: change the hook and length only, keeping the look the same.
3. Week 2: add the new cards.
4. Read each reel’s results after 48 hours: average watch time, early skips, shares and saves per reach, and follows.
5. Keep what improves watch time and shares across several reels, not just one.

This is a rough before-and-after check, so story topics will affect the results.

## Later

After the test, try carousels for the best explainers, soft transition sounds, and a short human intro. Add one at a time.
