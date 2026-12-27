# Button

Buttons trigger one action; label them with a verb ("Save rule", "Take over").

- Classes: `t-btn` plus one of `t-btn--primary` (one per view), `t-btn--accent` (Take over and other hand-to-a-human actions only), `t-btn--secondary`, `t-btn--ghost`; add `t-btn--sm` in tables and toolbars.
- The consumer provides a `<button>` (or `<a>` for navigation), the label, and an optional leading 16px `t-icon` SVG.
- While saving, set `disabled` and change the label ("Saving…"); never show success until the server confirms.
- Don't use accent for ordinary confirms: copper means "a person is needed".
