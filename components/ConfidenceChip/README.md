# ConfidenceChip

Shows speech-recognition confidence for one caller turn as "Heard N%".

- Thresholds: 85% and above → `t-chip--success`; 60–84% → `t-chip--warning`; below 60% → `t-chip--danger`. Simulator turns show `t-chip--outline` "Typed (simulator)".
- The consumer provides the stored confidence value from the speech adapter; round to a whole percent.
- Put it in the turn's `t-turn__meta`, before the speaker name.
