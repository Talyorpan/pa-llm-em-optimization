# Figure 2 — Drawing Specification
**Title:** Output-network parameterization (CSTL)
**Purpose:** show the three steps — real straight expert layout → CSTL edge modulation → `hw(t)` math definition. Keep the panel colors consistent with Fig. 1.

---

## Panel (a) — Expert nominal layout (a₁ = b₁ = 0)
Draw the **real `agent_out3` output-network copper**, all 7 output-stage segments as **straight, uniform-width** microstrip (this is exactly what the subtract-and-add construction reproduces at zero shape coefficients).

Must show / label:
- Main series line (input → output): **TL22, TL39, TL37, TL36**
- Shunt open stubs: **TL35, TL38, TL40**
- **Edge ports**: mark them on the conductor edges, each arrow pointing **outward along the trace axis** (documents the port-placement rule). 16 ports total.
- Short note on the panel: *"Nominal = expert design, reproduced exactly (aₙ = bₙ = 0)."*

## Panel (b) — Effect of the CSTL shape coefficients (one segment)
Zoom into **one segment**. Overlay the **modulated edge (solid)** on the **original straight edge (dashed)** so the continuous reshaping is obvious. Both ends return to full width **W** (connectivity preserved).

Draw the two coefficients **separately** (clearer than showing them combined):
- **a₁ only** (sin πt, *antisymmetric*): one side bulges while the other tapers — an "S / skewed-taper" shape. Label: `a₁ ≠ 0, b₁ = 0`.
- **b₁ only** (1 − cos 2πt, *symmetric*): a symmetric bulge in the middle — a "barrel" shape. Label: `b₁ ≠ 0, a₁ = 0`.
- (optional) a third small sketch with both non-zero.

## Panel (c) — Half-width profile hw(t) definition (one segment)
Geometric definition on a single segment:
- Centerline (axis); horizontal axis **t = x / L, from 0 to 1**.
- Arrow from centerline to edge marking the **half-width hw(t)**.
- Both ends: **hw(0) = hw(L) = W/2**.
- Print the equation:
  **hw(t) = (W/2) · [ 1 + a₁·sin(πt) + b₁·(1 − cos 2πt) ],  t = x/L ∈ [0, 1]**
- (optional) one representative edge port sitting on the modulated edge, arrow outward, to show ports stay on the conductor edge.

---

## Labels to place (paste-ready)
- Axis / dimensions: `t = x/L`, `hw(t)`, `W/2`, `W`, `L`
- Panel (b): `a₁ ≠ 0, b₁ = 0` ; `b₁ ≠ 0, a₁ = 0` ; `straight (dashed)` ; `CSTL (solid)`
- Segment names: `TL22`, `TL39`, `TL37`, `TL36` (main line) ; `TL35`, `TL38`, `TL40` (shunt stubs)
- Ports: `P1 … P16` (or just `Port` with outward arrows)

## Caption (paste-ready)
**Fig. 2.** Output-network parameterization. (a) Expert nominal layout and port locations;
all segments are straight and uniform, which the subtract-and-add construction reproduces
exactly at a₁ = b₁ = 0. (b) Effect of the CSTL shape coefficients on a single segment:
a₁ (antisymmetric) and b₁ (symmetric) continuously reshape the conductor edges while both
ends return to the full width W. (c) Definition of the half-width profile
hw(t) = (W/2)[1 + a₁ sin(πt) + b₁(1 − cos 2πt)], t = x/L ∈ [0, 1].

## Notes
- Avoid duplicating Fig. 1(a): if Fig. 1(a) already prints the hw(t) equation, keep Fig. 1(a) as a reduced "structure + formula" thumbnail and leave the detailed straight-vs-modulated overlay and hw(t) annotation to this Figure 2.
- Keep the real geometry (do not redraw a generic/idealized strip) — panel (a) should be recognizably the agent_out3 OMN.
