# Changelog

## 2.0.0 (2026-12-02)

Supplementary experiments and the corresponding code.

### Added
- Baselines on the same evaluator and budget: Gaussian perturbation of the start point and
  CMA-ES from the start point (`code/supp_baselines.py`).
- LLM ablations: scalar feedback only, and no history (`code/supp_llm.py`).
- Detuned-start experiment: `code/make_hard_start.py`, `data/hard_start.json`,
  `data/supp_runs_hard/`.
- Batch runner with resume (`code/supp_batch.py`), statistics and figures
  (`code/supp_analyze.py`, `code/make_fig3.py`), and regenerated results in `results/`.
- Rendered prompts of every LLM configuration in `prompts/`.
- Per-evaluation per-frequency data (`data/raw_perfreq/`) for the supplementary runs.

### Changed
- Repository layout: the v1 data moved from `data/` to `data/paper_runs/` (file contents
  unchanged); the v1 results write-up moved to `docs/v1_EXPERIMENT_RESULTS.md` and is marked
  as superseded.
- The headline comparison in `README.md` now covers all configurations; the v1 claim of a
  general sample-efficiency advantage over conventional optimizers is withdrawn, because a
  simple perturbation of the expert design improves on it as quickly as the LLM.
- LLM prompt v2 for the new runs: states the correct number of variables (24), describes
  the stub lengths, and drops "Goal: rel_bw > 1.05", "(to maximize score)", and
  "(every a1=b1=0, W=nominal)". The v1 runs are kept unchanged.
- Machine-specific default paths in the scripts were replaced by placeholders; configure
  with the environment variables listed in `README.md`.

### Fixed
- Evaluations are rescored at the fixed Pin = 30 dBm used in the paper, even when the ADS
  testbench sweeps Pin (`supp_common.rescore_at_pin`), and a run stops if its start point
  does not reproduce the expected score.

## 1.0.0 (2026-11-23)

Initial release: evaluator pipeline, TPE and LLM arms, five runs each.
