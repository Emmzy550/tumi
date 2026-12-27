# Waveform

A five-bar waveform that shows who is speaking on a live call.

- `t-wave` (teal, Tumi), `t-wave--caller` (copper), `t-wave--idle` (silence). Give it `role="img"` and an `aria-label`, and also write the state in text beside it.
- Animates only while audio is flowing; under `prefers-reduced-motion` the bars hold still.
