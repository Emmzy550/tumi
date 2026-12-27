Tumi is a phone voice agent that answers customers of pay-as-you-go solar companies in Zambia, in Lusaka Nyanja mixed with English, then Bemba, Tonga and Lozi. Its web app is where company staff watch calls, take over, follow up promises and tickets, and set rules.

**Core promise:** every customer heard in their own language, with proof of what the agent did.

Build every screen as a calm, premium operations tool: quiet surfaces, clear hierarchy, and evidence (transcripts, gateway decisions, audit entries) one click away.

## Content fundamentals

- Name the product **Tumi** everywhere: wordmark, app title, and the agent's introduction ("Ndine Tumi" in Nyanja, "I'm Tumi" in English).
- Write in plain English, sentence case, second person to staff ("You changed the promise window"). No exclamation marks, no emoji.
- Use the company's words: *promise to pay*, *payment check*, *unlock code*, *fault*, *handover*, *take over*.
- Show only real stored data. With nothing stored, say so ("No calls yet") and say what will fill the space. Label demo content "Mock data", and only in Mock mode.
- Never mark something done, kept or resolved because time passed: status words come from stored events.
- Missing credentials read "Not connected" with setup steps. Never a fake success.
- Every Nyanja, Bemba, Tonga or Lozi line is a **Draft** until a native speaker reviews it; show the Draft chip. The Nyanja in these previews is illustrative and unreviewed.
- Put the original-language line first and its English beneath in `ink-muted`, tagged with the right `lang`.

## Visual foundations

### Color

- Set every page on `surface-100`; put cards, tables, sidebar and top bar on `surface-raised` with a 1px `border`; use `surface-sunken` for inputs, table headers and ID wells.
- Set text in `ink`; secondary text, translations and timestamps in `ink-muted`.
- `primary` (deep teal) is Tumi's voice and the main action: primary buttons, the active nav item, links, agent bubbles (`primary-subtle` fill, `primary` edge).
- `accent` (copper, a nod to Zambia's copper) means a person is involved: the caller's bubbles (`accent-subtle` fill, `accent` edge), the Take over button, the handover count.
- `success`, `warning`, `danger` are for status only, always with a word and an icon; fills use their `-subtle` tokens with the status colour as text.
- Text on `primary` or `accent` fills uses `on-primary` / `on-accent` (white in light, near-black in dark).
- Every text pair named in a token's usage note meets 4.5:1 in both themes; `border-strong` and `focus` meet 3:1 on every surface.

### Themes

- Ship Light and Dark. Follow `prefers-color-scheme` by default and offer a manual switch (System / Light / Dark) in the user menu; set it with `data-theme` on `<html>`.
- Dark is a designed theme, not an inversion: deep blue-green surfaces, a lighter teal and copper, dark text on those fills.

### Type

- Headings in Bricolage Grotesque: `display` (once per screen at most), `title` (page titles), `heading` (cards), `stat` (figures in stat tiles).
- Body in IBM Plex Sans: `body` 15px for transcripts and forms, `body-sm` 14px for tables and translations, `label` for controls, `caption` 13px for chips and helper text.
- IBM Plex Mono (`mono`) only for IDs, unlock codes, account numbers and timestamps.
- All three faces load from Google Fonts (`components/bundle.css` imports them); fall back to system sans.
- Use tabular figures for numbers in tables and stat tiles.

### Spacing, radius, borders

- Spacing steps `space-1`…`space-7` (4–48px). Cards pad `space-5`; page gutters `space-6`; transcript turns sit `space-3` apart.
- Cards, tables, panels and bubbles use `radius-card` (12px); inputs and buttons `radius-sm`; chips and badges `radius-pill`.
- Separate with borders, not shadows. `shadow-overlay` is only for menus, dialogs and the mobile drawer.

### Layout

- Persistent left sidebar (220px) and a 56px top bar: company name, environment badge, search, user menu. Sections: Today, Live calls, Call history, Handover queue, Promises, Tickets, Conversation, Rules, Data and training, Settings, plus the text simulator.
- Tables keep a sticky header and scroll sideways on narrow screens, ID column first.
- Below 900px the sidebar collapses into a drawer.

### Motion

- Subtle and purposeful: 150ms colour transitions on controls, the live-call waveform, new transcript turns fading in.
- Under `prefers-reduced-motion: reduce`, stop all animation; the waveform holds still and its text label carries the state.

### States

Design every screen in each of: empty (`EmptyState`), loading (skeleton blocks in `surface-sunken`, no spinners longer than a moment), error (`EmptyState` error variant), disconnected (`EnvBadge` Disconnected plus a banner saying live updates paused), permission denied (`EmptyState` naming the role that has access), Mock and Live (`EnvBadge`).

### Accessibility

- Every interactive element shows a 2px solid `focus` ring with 2px offset on `:focus-visible`.
- Full keyboard navigation: sidebar, tables (row actions reachable by Tab), dialogs trap focus and close on Escape.
- Inputs have visible labels; errors use `aria-invalid` and `aria-describedby`. Live transcripts are `role="log"`.
- Status is never colour alone.

## Signature details

- Agent turns in teal bubbles, caller turns in copper bubbles (`TranscriptBubble`).
- A small animated waveform on live calls (`Waveform`).
- Confidence as a small chip: "Heard 94%" (`ConfidenceChip`).
- Gateway decisions as a vertical timeline (`GatewayTimeline`).

## Iconography

- No icon set has been supplied. The previews use a few hand-drawn 24px line glyphs (1.75px stroke, round caps) in `currentColor`; adopt Lucide for the app, which matches that style.
- Icons sit at 16px beside labels, 14px inside chips, and always come with text. No emoji.

## Logo

No logo has been supplied: set the wordmark "Tumi" in Bricolage Grotesque 700 in `primary`, as in `AppShell`. Replace it when a mark exists.

## Data and trust

- The agent never states a customer fact that didn't come through the permission gateway; the UI shows each gateway decision with its reason.
- Recordings are used only to run and improve the service, never sold, kept for the set retention period, then deleted. State this on Settings and Data and training.
- Secrets stay on the server: never render an API key or token, even masked from a client-side value.
