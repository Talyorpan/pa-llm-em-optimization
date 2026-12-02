# LLM-in-the-Loop Electromagnetic Optimization of a Broadband PA

Reproducibility package for the letter *"Design of a Broadband Power Amplifier With
LLM-in-the-Loop Electromagnetic Optimization."* It contains the optimization framework,
every logged evaluation of the paper campaign and of the supplementary comparison, the
LLM prompts and reasoning traces, the analysis scripts, and the figure data.

A general-purpose LLM (DeepSeek `deepseek-flash`) proposes candidates for a 24-dimensional
contour-superposed (CSTL) output matching network of a CGH40010F GaN PA. Each candidate is
evaluated by headless ADS 2027 Momentum EM plus whole-PA harmonic balance. The same
evaluator is driven by the LLM, by black-box baselines, and by LLM ablations.

## Main results (5 runs × 20 HF evaluations per configuration)

Objective J = relative bandwidth of the longest band with Pout ≥ 40 dBm and DE ≥ 60% at
Pin = 30 dBm, minus a flatness penalty above 2.5 dB. The expert design scores J = 0.988.

**Start = expert design** (`results/expert_start/`)

| Configuration | Runs beating expert | Evals to first improvement (median) | Best J (median) | Candidates beating expert (of 19) | Mean candidate J (median) |
|---|---|---|---|---|---|
| TPE (10 random start-up trials) | 4/5 | 15 | 1.023 | 1.8 | 0.62 |
| Gaussian perturbation of the start | 5/5 | 8 | 1.012 | 3.8 | 0.82 |
| CMA-ES from the start | 5/5 | 7 | 1.000 | 3.4 | 0.79 |
| **LLM, full feedback** | **5/5** | **6** | **1.023** | **11.8** | **0.98** |
| LLM, scalar feedback only | 1/5 | > 20 | 0.988 | 1.8 | 0.94 |
| LLM, no history | 3/5 | 12 | 1.000 | 0.6 | 0.96 |

**Start = detuned design, J = 0.603** (`results/detuned_start_vs_expert/`)

| Configuration | Runs reaching expert level | Evals to expert level (median) | Best J (median) | Mean candidate J (median) |
|---|---|---|---|---|
| Gaussian perturbation of the start | 1/5 | > 20 | 0.976 | 0.49 |
| CMA-ES from the start | 3/5 | 19 | 0.988 | 0.68 |
| **LLM, full feedback** | **3/5** | **11** | **0.988** | **0.80** |

In short: the LLM improves on the expert design faster than TPE and matches the best
baseline in final bandwidth; its distinctive property is that almost all of its candidates
are good, which holds only when it receives the band-edge/flatness diagnostics and the
history. From a detuned start the differences in reaching the expert level are not
significant at n = 5. Statistical tests (Mann–Whitney, log-rank, Holm correction) are in
`results/*/summary_b20.md`. All numbers are **simulation** results; the measured prototype
data are reported in the paper.

## Repository layout

```
code/      optimization pipeline, optimizers, analysis and figure scripts
data/
  paper_runs/        original campaign (v1): TPE arm2_s*.csv, LLM arm3_r*.csv + reasoning,
                     per-frequency sweeps, best designs (global_best.json = fabricated layout)
  supp_runs/         supplementary runs from the expert start (CSV, .meta.json, LLM proposals)
  supp_runs_hard/    supplementary runs from the detuned start
  hard_start.json    the detuned start point and how it was generated
  raw_perfreq/       per-evaluation Pout/DE/PAE/gain over 0.8-3.65 GHz and Pin 15-32 dBm
results/   statistics and figures regenerated from data/ (incl. fig3/ of the paper)
prompts/   the exact prompt text of every LLM configuration, for an example history
docs/      program list and v1 notes
```

## Configurations and file names

| ID | Configuration | Script and options | Run files |
|---|---|---|---|
| B0 | TPE, 10 random start-up trials | `ads27_arm2_optuna.py` (paper campaign) | `paper_runs/arm2_s{1,2,3,4,42}.csv` |
| B2 | Gaussian perturbation, σ = 8% of each range | `supp_baselines.py --arm perturb` | `perturb_s*_b20.csv` |
| B3 | CMA-ES, σ0 = 0.1 (normalized), population 13 | `supp_baselines.py --arm cmaes` | `cmaes_s*_b20.csv` |
| L0 | LLM, full feedback | `supp_llm.py --feedback full` | `L0_r*_b20.csv` |
| L1 | LLM, scalar feedback | `supp_llm.py --feedback scalar` | `L1_r*_b20.csv` |
| L2 | LLM, no history | `supp_llm.py --history off` | `L2_r*_b20.csv` |
| L0-pilot | LLM, paper campaign (prompt v1) | `ads27_arm3_llm.py` | `paper_runs/arm3_r*.csv` |

Every run evaluates the start point first. Candidates that violate the minimum-width rule,
and unparsable LLM replies, are rejected before simulation and do not consume the budget.
Add `--start hard` to start from `data/hard_start.json` instead of the expert design.

**Prompt versions.** The paper campaign used prompt v1, which states "21 variables" while
listing 24 keys and does not describe the three stub lengths. The supplementary runs use
v2, which fixes this and also drops the sentences "Goal: rel_bw > 1.05", "(to maximize
score)", and "(every a1=b1=0, W=nominal)". Both are rendered in `prompts/`. L0 (v2) and
L0-pilot (v1) do not differ significantly (Mann–Whitney p = 0.14).

## Requirements

- **System Python 3.10+** for the optimizers, geometry and analysis:
  `pip install -r requirements.txt`
- **ADS 2027 Python** (`<ADS>/tools/python/python.exe`, ships `keysight.ads`) for the
  Momentum EM and harmonic-balance solves; needs a licensed Keysight ADS 2027 install.

> Vendor files are **not** included: the ADS workspace (PA testbench `F_lib/Agent_lay`,
> EM setup), the Keysight license, and device models such as the CGH40010F large-signal
> model must come from your own licensed installation.

## Configuration (environment variables)

| Variable | Meaning |
|---|---|
| `HPEESOF_DIR` | ADS 2027 install directory |
| `ADS_WS` | ADS workspace holding `F_lib` and the PA testbench |
| `SYS_PY` | system Python with gdstk, called from the ADS side |
| `DEEPSEEK_API_KEY` | DeepSeek API key (**never commit it**); `DEEPSEEK_KEY_FILE` may point to a key file instead |
| `PA_DATA`, `PA_RESULTS` | optional: where run logs are written and results go (default `data/`, `results/`) |

## Running

Reproduce the statistics and figures from the shipped logs (no ADS needed):

```
cd code
python supp_analyze.py --legacy --out ../results/expert_start
python supp_analyze.py --dir ../data/supp_runs_hard --no-paper-tpe --out ../results/detuned_start_vs_start
python supp_analyze.py --dir ../data/supp_runs_hard --no-paper-tpe --ref 0.98795 --out ../results/detuned_start_vs_expert
python make_fig3.py
```

Smoke-test the optimization loop without ADS or API calls (synthetic objective):

```
python supp_batch.py --dry-run --mock-llm --budget 4 --runs 1
```

Rerun the experiments (ADS + DeepSeek; serial, resumable; about 11 h and 6 h). Runs already
present under `PA_DATA` are skipped, so point `PA_DATA` to an empty directory (with a copy of
`hard_start.json` for the detuned tier) to rerun from scratch:

```
python supp_batch.py                  # expert start: B2, B3, L0, L1, L2 x 5 runs
python make_hard_start.py --force     # rebuilds data/hard_start.json (seed 2027 is accepted)
python supp_batch.py --tier hard      # detuned start: B2, B3, L0 x 5 runs
```

A single evaluation, in ADS Python: `python code/ads27_eval_outnet.py --x <24-var JSON> --tag demo`.

## Notes for reuse

- **Drive level.** J is computed at a fixed Pin = 30 dBm. If your testbench sweeps Pin,
  `ads27_eval._read_metrics_csv` keeps the highest Pin; `supp_common.run_hf` therefore
  rescores every evaluation at 30 dBm and stops if the start point does not reproduce its
  logged score.
- **Determinism.** EM and HB are forced single-threaded; repeated evaluations of the same
  layout return identical scores. The LLM itself is not deterministic (temperature 1.0);
  every reply, reasoning trace and token count is logged in `*_proposals.jsonl`.
- **Known gaps.** `paper_runs/arm3_r4.csv` evaluations 10–20 are simulation failures
  (score −1e9). The per-frequency files of B2 run 0 (expert start), evaluations 1–17, were
  overwritten during the detuned-start campaign and are missing from `raw_perfreq/`; their
  scores are intact in the run CSV. The paper-campaign CSVs have no `n_invalid` column.
- **Cost.** An LLM run took 0.55–1.0 h (about 2.2 × 10^5 tokens) versus about 0.28 h for
  the baselines on the same machine.

## Changes from v1.0.0

See `CHANGELOG.md`.

## License

MIT, see `LICENSE`.

## Citation

Please cite the paper and this archive; see `CITATION.cff`.
