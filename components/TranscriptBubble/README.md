# TranscriptBubble

Transcript turns: Tumi in teal bubbles on the left, the caller in copper bubbles on the right, each with the original line and its English beneath.

- Structure: `t-transcript` (role="log") › `t-turn t-turn--agent | t-turn--caller` › `t-turn__meta` (speaker, `<time>`, chips) + `t-bubble` › `t-bubble__source` (with `lang="ny"`, `bem`, `toi` or `loz`) and `t-bubble__gloss` (`lang="en"`).
- Omit the gloss when the line was spoken in English.
- Agent lines whose text is not yet native-reviewed carry a Draft chip in the meta row.
- Live calls append turns at the bottom; keep the log scrolled to the newest turn unless the user has scrolled up.
