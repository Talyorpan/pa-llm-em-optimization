# LLM-in-the-Loop Electromagnetic Optimization of a Broadband PA

Reproducibility package for the IEEE MWTL letter *"Design of a Broadband Power Amplifier
With LLM-in-the-Loop Electromagnetic Optimization."* It contains the full optimization
framework, the controlled LLM-vs-standard-algorithm comparison, and all logged data.

A general-purpose large language model (DeepSeek `deepseek-flash`) is used as an
**in-context candidate generator** for a 24-dimensional power-amplifier output matching
network, inside a closed-loop full-wave **EM + harmonic-balance** evaluator built on the
ADS 2027 Python API. Under an identical evaluator, search space, budget, and initial
point, it is compared against a Tree-structured Parzen Estimator (TPE) Bayesian optimizer.

## Key result (5 runs each, 20 evaluations)
| metric | TPE (baseline) | LLM |
|---|---|---|
| first eval to beat the expert baseline | 17.0 ± 2.9 | **4.2 ± 1.5** |
| evaluations beating the baseline / 20 | 1.8 ± 1.3 | **10.2 ± 2.7** |
| mean best score | 1.014 ± 0.017 | **1.032 ± 0.008** |
| best relative bandwidth | 103.4% | **104.5%** |

The LLM's advantage is in **sample efficiency and robustness**, not a dramatically better
single best. See `docs/EXPERIMENT_RESULTS.md`.

## Repository layout
```
code/   15 scripts (optimizers, evaluator, geometry/EM/HB pipeline) + a3_base.gds
data/   per-run logs, LLM reasoning traces, figure data, best designs, figures
docs/   results write-up, program list, project summary, Section II draft, figure specs
```
`docs/PROGRAMS_USED.md` lists every script with its role and the call chain;
`docs/PROJECT_SUMMARY.md` has the methodology and hard-won lessons.

## Requirements
Two Python environments (the ADS one is driven headlessly by the optimizers):
- **System Python 3.10+** — runs the optimizers and geometry tools:
  `pip install -r requirements.txt` (optuna, openai, gdstk, shapely, matplotlib, numpy).
- **ADS 2027 Python** (`<ADS>/tools/python/python.exe`, ships `keysight.ads`) — runs the
  Momentum EM and harmonic-balance solves. Requires a valid Keysight ADS 2027 license.

> Vendor/proprietary files are **not** included: ADS workspaces, the Keysight license,
> and foundry/device models (e.g. CGH40010F, Murata) must come from your own licensed ADS
> installation. Only the authors' own scripts and generated data are shipped here.

## Configuration (no hardcoded machine paths)
Set these environment variables (each falls back to a default if unset):

| variable | meaning |
|---|---|
| `HPEESOF_DIR` | ADS 2027 install dir (e.g. `D:\Program Files\Keysight\ADS2027`) |
| `ADS_WS` | ADS workspace directory holding the PA testbench |
| `SYS_PY` | path to the system Python with gdstk (used by the ADS-side subprocess) |
| `BIAS_GDS` | optional path to the author-provided `out_bias.gds` used only by the standalone whole-network generator |
| `DEEPSEEK_API_KEY` | DeepSeek API key (**never commit this**) |
| `DEEPSEEK_KEY_FILE` | optional: path to a file holding the key, if not using the env var |

## Running
Single evaluation (ADS Python):
```
python code/ads27_eval_outnet.py --x <24-var JSON> --tag demo
```
Full comparison (system Python; relaunches both arms, resumable):
```
python code/run_robustness.py
```
EM and HB solves are forced single-threaded for bit-exact reproducibility.

## Data
`data/arm2_s*.csv` / `arm3_r*.csv` are the per-evaluation logs; `arm3_r*_reasoning.jsonl`
hold the LLM's full reasoning and proposed point each iteration; `compare3_perfreq.csv`
and `perfreq_*.csv` are the per-frequency Pout/DE/Gain sweeps; `*_best.json` the best
designs. All performance numbers here are **simulation** (EM/HB), not measurement.

## License
MIT — see `LICENSE`.

## Citation
If you use this code or data, please cite the paper (and this archive). See `CITATION.cff`.
