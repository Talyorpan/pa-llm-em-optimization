# Supplementary results (budget = 20)

Nominal score seen by the runs: [0.98795] (must be a single value).

| Group | n | Final best, median [IQR] | Final best, mean ± sd | Beat nominal within budget | First beat, median (KM) | # evals beating nominal, mean | Free rejections, mean | No-band (J=-1) evals, mean | Wall h/run | LLM ktok/run |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 TPE (10 startup) | 5 | 1.0233 [1.0000, 1.0233] | 1.0138 ± 0.0191 | 4/5 | 15 | 1.8 | 0.0 | 0.0 | 0.19 | 0 |
| B2 Nominal perturbation | 5 | 1.0118 [1.0118, 1.0233] | 1.0163 ± 0.0131 | 5/5 | 8 | 3.8 | 0.0 | 0.0 | 0.28 | 0 |
| B3 CMA-ES | 5 | 1.0000 [1.0000, 1.0118] | 1.0047 ± 0.0064 | 5/5 | 7 | 3.4 | 0.0 | 0.0 | 0.28 | 0 |
| L0 LLM, full feedback | 5 | 1.0233 [1.0118, 1.0233] | 1.0231 ± 0.0138 | 5/5 | 6 | 11.8 | 1.4 | 0.0 | 0.63 | 239 |
| L1 LLM, scalar feedback | 5 | 0.9880 [0.9880, 0.9880] | 0.9904 ± 0.0054 | 1/5 | >20 | 1.8 | 2.2 | 0.0 | 0.68 | 242 |
| L2 LLM, no history | 5 | 1.0000 [0.9880, 1.0000] | 0.9952 ± 0.0066 | 3/5 | 12 | 0.6 | 6.8 | 0.0 | 0.90 | 212 |
| L0-pilot LLM, paper runs (prompt v1) | 5 | 1.0345 [1.0233, 1.0345] | 1.0322 ± 0.0093 | 5/5 | 4 | 10.2 | 0.0 | 0.0 | 0.48 | 236 |

First beat = first evaluation whose score exceeds the nominal; runs that never do are right-censored at the budget (not averaged in as 20+1).

## Planned comparisons

| Family | A vs B | Final best: MWU p | Holm p | Cliff's δ (A>B) | First beat: log-rank p | Holm p | # beating nominal: MWU p | Holm p |
|---|---|---|---|---|---|---|---|---|
| main | L1 vs B0 | 0.1585 | 0.4756 | -0.56 | 0.1326 | 0.3978 | 0.2636 | 0.3904 |
| main | L1 vs B2 | 0.0126 | 0.0756 | -0.96 | 0.0197 | 0.0787 | 0.1301 | 0.3904 |
| main | L1 vs B3 | 0.0189 | 0.0944 | -0.88 | 0.0143 | 0.0715 | 0.1301 | 0.3904 |
| main | L0 vs B0 | 1.0000 | 1.0000 | +0.04 | 0.0018 | 0.0111 | 0.0117 | 0.0700 |
| main | L0 vs B2 | 0.5124 | 1.0000 | +0.28 | 0.9945 | 1.0000 | 0.0117 | 0.0700 |
| main | L0 vs B3 | 0.0285 | 0.1138 | +0.84 | 0.5677 | 1.0000 | 0.0117 | 0.0700 |
| ablation | L0 vs L1 | 0.0092 | 0.0277 | +1.00 | 0.0127 | 0.0380 | 0.0174 | 0.0348 |
| ablation | L1 vs L2 | 0.2703 | 0.2703 | -0.40 | 0.2194 | 0.3942 | 0.4733 | 0.4733 |
| ablation | L2 vs B2 | 0.0227 | 0.0455 | -0.88 | 0.1971 | 0.3942 | 0.0107 | 0.0320 |
| pilot | L0-pilot vs B0 | 0.1264 | 0.2528 | +0.60 | 0.0019 | 0.0038 | 0.0119 | 0.0239 |
| pilot | L0-pilot vs L0 | 0.1388 | 0.2528 | +0.60 | 0.1805 | 0.1805 | 0.3976 | 0.3976 |

|δ| < 0.147 negligible, < 0.33 small, < 0.474 medium, otherwise large (Romano et al. 2006). With n = 5 per group the smallest attainable two-sided MWU p is 0.0079 (n = 10: about 1e-4).
