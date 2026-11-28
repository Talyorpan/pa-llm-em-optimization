# Figure — 3-way PA performance comparison (nominal / TPE best / LLM best)
**Data:** `compare3_perfreq.csv` (57 rows, 0.8–3.6 GHz, 0.05 GHz step).
Columns: `RFfreq_GHz`, then `Pout_/DE_/Gain_` for each of `nominal`, `tpe`, `llm`.
**Message:** all three produce a valid broadband PA, and the high-frequency band edge
extends 3.10 → 3.30 → 3.35 GHz (nominal → TPE → LLM), i.e. the LLM design has the
widest continuous in-spec band (the optimization objective).

---

## Layout
Three stacked subplots sharing the x-axis (frequency, GHz):
- **(a) Output power** `Pout_dBm` vs freq
- **(b) Drain efficiency** `DE_pct` vs freq
- **(c) Gain** `Gain_dB` vs freq

Three curves per subplot:
- nominal (expert)  — e.g. gray dashed
- TPE best (Arm2)   — e.g. blue
- LLM best (Arm3)   — e.g. red
Keep the same color per design across all three subplots; one shared legend.

## Threshold lines (the spec gates)
- Subplot (a): horizontal line at **Pout = 40 dBm**.
- Subplot (b): horizontal line at **DE = 60%**.
- (optional) Subplot (c): no hard gate; flatness is a constraint, annotate peak-to-peak.
Label these lines ("spec: Pout ≥ 40 dBm", "spec: DE ≥ 60%").

## Qualifying-band shading (per design)
A point qualifies when Pout ≥ 40 dBm AND DE ≥ 60% at that frequency.
Longest continuous qualifying band of each design:
- nominal : **1.05 – 3.10 GHz**  (rel_bw 0.988)
- TPE best: **1.05 – 3.30 GHz**  (rel_bw 1.034)
- LLM best: **1.05 – 3.35 GHz**  (rel_bw 1.045)
Show these as light vertical shaded spans (or horizontal bars under the x-axis),
one per design in its own color. The staggered high edges 3.10 / 3.30 / 3.35 are the
headline visual — make them easy to compare.

## Annotations
- Mark the high-band-edge difference with a small arrow/bracket: "high edge 3.10 → 3.35 GHz".
- In (c), annotate in-band gain flatness per design: nominal 2.43 dB, TPE 2.15 dB, LLM 2.39 dB.
- Keep out-of-band data (<1.05 and above each high edge) visible so the roll-off that
  drops each design out of spec is shown — do not clip the x-axis to the band only.

## Axes (suggested)
- x: 0.8–3.6 GHz.
- (a) y: ~34–43 dBm; draw the 40 dBm line.
- (b) y: ~0–85 %; draw the 60 % line.
- (c) y: ~4–13 dB.

## Caption (paste-ready)
**Fig. X.** Simulated PA performance versus frequency (Pin = 30 dBm, CGH40010F) for the
expert nominal design and the best designs found by the standard optimizer (TPE) and the
LLM proposer. (a) Output power, (b) drain efficiency, (c) gain. Dashed lines mark the
Pout ≥ 40 dBm and DE ≥ 60% specifications; shaded spans mark each design's longest
continuous qualifying band (1.05–3.10, 1.05–3.30, and 1.05–3.35 GHz, i.e. relative
bandwidth 0.988, 1.034, and 1.045, respectively). All results are full-wave EM/HB
co-simulation.

## Notes
- These are **simulated** (EM/HB) results — label as such, not "measured".
- Units differ across subplots; do not force a shared y-axis.
- The single-best gap between TPE and LLM is small; this figure shows feasibility/quality,
  while the LLM's speed/robustness advantage is carried by the convergence/robustness figure.
