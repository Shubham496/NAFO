# NAFO — Official Future Design Guide (`docs/DESIGN_GUIDE.md`)

> **Source of truth**: Extracted from `NAFO redesign.html` (added 26 Dec 2026; raw HTML removed after extraction).  
> **Status**: **Target design system for all future redesign slices.** Replaces the earlier `nafo_crimson_wire` (maroon/red/black) direction when implementing visual updates in `config/theme.yaml`, `src/cards.py`, `src/social_export.py`, and `src/thumbnail.py`.

---

## 1. Core Brand Tokens (4 Colors Only)

| Token | Hex | Role |
| :--- | :--- | :--- |
| **Cobalt Blue** (Primary) | `#1A3FD4` | Opening frames, carousel covers, YouTube thumbnails, profile avatar, CTA bars |
| **Deep Navy** (Secondary) | `#0C1747` | Number/stat frames, text on white source bars and white carousel slides |
| **Signal Yellow** (Accent) | `#FFD23F` | Brand square mark, sub-hooks, hero stat numbers, swipe cues |
| **Pure White** (Contrast) | `#FFFFFF` | Primary headlines on dark/blue backgrounds, source bars, closing sources slide |

---

## 2. Brand Mark

- Flat bold wordmark **`NAFO`** (`font-weight: 900`) paired with a solid **Signal Yellow square (`#FFD23F`)** immediately to the right — no borders, boxes, rounded corners, or extra tagline text.
- Square size is **half the wordmark font size**:
  - `64px` wordmark → `32×32px` square (`gap: 16px`) — Reels
  - `56px` wordmark → `28×28px` square (`gap: 14px`) — Carousels
  - `48px` wordmark → `24×24px` square (`gap: 12px`) — YouTube thumbnail
  - `220px` wordmark → `110×110px` square (`gap: 55px`) — Profile picture
- On `#1A3FD4` or `#0C1747` backgrounds, wordmark text is `#FFFFFF`.
- On `#FFFFFF` backgrounds (e.g. Carousel sources slide), wordmark text is `#0C1747`.

---

## 3. Typography

- **Primary Family**: **`Archivo`** (weights `500`, `700`, `900`), fallback: `Arial, sans-serif`.
- **Action needed when implementing**: Bundle `Archivo-Medium.ttf`, `Archivo-Bold.ttf`, and `Archivo-Black.ttf` inside `assets/fonts/` (and update `config/theme.yaml`).
- **Line heights**: `1.04` for headlines, sub-hooks, and hero numbers; `1.4` for multi-line source descriptions.

---

## 4. Artboard Specifications

All layouts use full-bleed solid backgrounds, `display: flex; flex-direction: column; justify-content: space-between`, and sharp rectangular strips (no drop shadows or rounded corners).

### A. Reel: Opening Frame (`1080×1920`)
- Background: `#1A3FD4` | Padding: `220px 80px 380px` *(Instagram Reels safe zone)*
- Top: `NAFO ■` (`64px`, `#FFFFFF` + `32px` `#FFD23F`)
- Headline: `132px`, weight `900`, `line-height: 1.04`, `#FFFFFF`
- Sub-hook: `64px`, weight `700`, `line-height: 1.04`, `#FFD23F`
- Bottom strip: `#FFFFFF` bg, `#0C1747` text, `padding: 28px 32px`, `34px`, weight `700`, flex space-between (`Source: <Outlet>` | `<DD Mon YYYY>`)

### B. Reel: Number Frame (`1080×1920`)
- Background: `#0C1747` | Padding: `220px 80px 380px`
- Top: `NAFO ■` (`64px`, `#FFFFFF` + `32px` `#FFD23F`)
- Hero number: `380px`, weight `900`, `line-height: 1.04`, `#FFD23F`
- Primary label/unit: `92px`, weight `900`, `line-height: 1.04`, `#FFFFFF`
- Context line: `48px`, weight `500`, `line-height: 1.04`, `#FFFFFF`, `margin-top: 40px`
- Bottom strip: same `#FFFFFF` / `#0C1747` source bar as Opening Frame

### C. Carousel: Cover (`1080×1350`, 4:5)
- Background: `#1A3FD4` | Padding: `80px`
- Top: `NAFO ■` (`56px`, `#FFFFFF` + `28px` `#FFD23F`)
- Headline: `120px`, weight `900`, `line-height: 1.04`, `#FFFFFF`
- Cue: `44px`, weight `700`, `line-height: 1.04`, `#FFD23F` (e.g. *“Swipe for the numbers”*)
- Bottom strip: `#FFFFFF` bg, `#0C1747` text, `padding: 28px 32px`, `34px`, weight `700` (`Source: <Outlet>` | `1 of N`)

### D. Carousel: Sources Slide (`1080×1350`, 4:5)
- Background: `#FFFFFF` | Padding: `80px`
- Top: `NAFO ■` (`56px`, `#0C1747` + `28px` `#FFD23F`)
- Heading: `104px`, weight `900`, `line-height: 1.04`, `#0C1747` (e.g. *“Check it yourself”*)
- Source citation: `44px`, weight `500`, `line-height: 1.4`, `#0C1747`, `margin-top: 48px`
- Bottom CTA bar: `#1A3FD4` bg, `#FFFFFF` text, `padding: 40px`, `46px`, weight `700` (`Follow @news_and_facts_only`)

### E. YouTube Thumbnail (`1280×720`)
- Background: `#1A3FD4` | Padding: `56px 64px`
- Top: `NAFO ■` (`48px`, `#FFFFFF` + `24px` `#FFD23F`)
- Headline: `112px`, weight `900`, `line-height: 1.04`, `#FFFFFF`
- Bottom strip: `#FFFFFF` bg, `#0C1747` text, `padding: 28px 32px`, `36px`, weight `700` (`+ N more stories` | `<DD Mon YYYY>`)

### F. Profile Picture (`1080×1080`)
- Background: `#1A3FD4` | Padding: `0`
- Centered `NAFO ■`: `220px`, weight `900`, `#FFFFFF`, `gap: 55px`, `110×110px` `#FFD23F` square

---

## 5. Key Shifts From Legacy `nafo_crimson_wire`

| Aspect | Old (`nafo_crimson_wire`) | New (`NAFO redesign.html`) |
| :--- | :--- | :--- |
| Palette | Maroon/red/amber/black (`#3D0814`, `#DC2626`, `#090B10`) | Cobalt/navy/yellow/white (`#1A3FD4`, `#0C1747`, `#FFD23F`, `#FFFFFF`) |
| Brand mark | Boxed red `[NAFO]` badge | Flat `NAFO` + yellow square (`■`) |
| Font | `ARIALNB` / `Impact` / `Segoe UI` | Single family: **`Archivo`** (`500`/`700`/`900`) |
| Borders & chrome | Gradient bar, grid lines, bordered boxes | Clean full-bleed color blocks + sharp white strip footer |
| Reel safe zone | Lower-third + top zone | Explicit `220px` top / `380px` bottom safe padding on `1080×1920` |
| Source credit | Small muted text (`24–26px`) | High-contrast white strip (`34px` bold navy) + dedicated white Sources slide |
