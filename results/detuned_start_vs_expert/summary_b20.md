# Supplementary results (budget = 20)

Nominal score seen by the runs: [0.60318] (must be a single value).

| Group | n | Final best, median [IQR] | Final best, mean ± sd | Beat nominal within budget | First beat, median (KM) | # evals beating nominal, mean | Free rejections, mean | No-band (J=-1) evals, mean | Wall h/run | LLM ktok/run |
|---|---|---|---|---|---|---|---|---|---|---|
| B2 Nominal perturbation | 5 | 0.9756 [0.9630, 0.9756] | 0.9658 ± 0.0235 | 1/5 | >20 | 0.2 | 0.0 | 0.0 | 0.29 | 0 |
| B3 CMA-ES | 5 | 0.9880 [0.9756, 1.0118] | 0.9904 ± 0.0212 | 3/5 | 19 | 1.0 | 0.0 | 0.0 | 0.28 | 0 |
| L0 LLM, full feedback | 5 | 0.9880 [0.9756, 1.0118] | 0.9899 ± 0.0360 | 3/5 | 11 | 6.2 | 1.0 | 0.0 | 0.63 | 208 |

First beat = first evaluation whose score exceeds the nominal; runs that never do are right-censored at the budget (not averaged in as 20+1).

## Planned comparisons

| Family | A vs B | Final best: MWU p | Holm p | Cliff's δ (A>B) | First beat: log-rank p | Holm p | # beating nominal: MWU p | Holm p |
|---|---|---|---|---|---|---|---|---|
| main | L0 vs B2 | 0.2433 | 0.4866 | +0.48 | 0.1492 | 0.2985 | 0.1563 | 0.3127 |
| main | L0 vs B3 | 1.0000 | 1.0000 | +0.04 | 0.6487 | 0.6487 | 0.3855 | 0.3855 |

|δ| < 0.147 negligible, < 0.33 small, < 0.474 medium, otherwise large (Romano et al. 2006). With n = 5 per group the smallest attainable two-sided MWU p is 0.0079 (n = 10: about 1e-4).
