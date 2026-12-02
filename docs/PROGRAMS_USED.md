# Programs used in this experiment (LLM vs standard-algorithm PA OMN optimization)

Two Python interpreters:
- **SYS_PY** = your system Python 3.10+ (env `SYS_PY`) (has optuna, openai, gdstk, shapely) — runs the optimizers and the geometry tools.
- **ADS_PY** = `D:\Program Files\Keysight\ADS2027\tools\python\python.exe` (keysight.ads) — runs EM/HB inside ADS.
- Determinism: EM/HB forced single-thread (`OMP/MKL/OPENBLAS/ADS/HPEESOF_MOM_NUM_THREADS=1`, `max_threads_per_job=1`).

Call chain:
`run_robustness` -> `arm2_optuna` / `arm3_llm` -> (subprocess) `eval_outnet`
`eval_outnet` -> `outnet_space` + `a3_build` + `circuit_sim` + `eval`
`a3_build` -> (subprocess) `gen_a3` (<- `gen_outnet`), `snap_ports`; imports `outnet_build` (<- `emsetup_clone`, `em`, `emmodel`)

---

## A. Orchestration & optimizers (SYS_PY)
| Script | Role |
|---|---|
| `run_robustness.py` | Batch runner: launches Arm2 x5 seeds (42/1/2/3/4) and Arm3 x5 runs; resumable (skips logs with >=20 rows). |
| `ads27_arm2_optuna.py` | **Arm2 (baseline)**: Optuna **TPE** Bayesian optimizer (multivariate), nominal enqueued as first trial; logs CSV; shells out to `eval_outnet`. |
| `ads27_arm3_llm.py` | **Arm3 (LLM)**: DeepSeek `deepseek-flash` in-context optimizer; reads API key from `the DEEPSEEK_API_KEY environment variable (or DEEPSEEK_KEY_FILE)`; logs CSV + `*_reasoning.jsonl`; shells out to `eval_outnet`. |

## B. Single high-fidelity evaluation entry (ADS_PY)
| Script | Role |
|---|---|
| `ads27_eval_outnet.py` | One HF eval: `geometry_valid` -> `a3_build.build` (EM+transplant) -> `circuit_sim.run_hb` -> `extract_metrics` -> `eval.compute_objective`; prints `RESULT_JSON`. |
| `ads27_outnet_space.py` | 24-dim search space, bounds, `nominal()`, `geometry_valid()`, `to_generator_params()`. |

## C. Geometry generation (SYS_PY, gdstk)
| Script | Role |
|---|---|
| `ads27_gen_a3.py` | CSTL **subtract-and-add** generator on `a3_base.gds`: reproduces the expert copper exactly at a1=b1=0; writes the candidate OMN GDS. |
| `ads27_gen_outnet.py` | Provides `cstl_poly`, `_rect`, `MIL` (the half-width profile builder) used by `gen_a3`. |
| `ads27_snap_ports.py` | Snaps the 16 ports onto the real conductor edges (edge ports, pointing outward). |

## D. EM build + emModel back-annotation (ADS_PY)
| Script | Role |
|---|---|
| `ads27_a3_build.py` | Imports the GDS into the `agent_out3` cell, places snapped ports, runs headless Momentum EM, transplants `proj.sio`+`proj.sam` into the cell's emModel (SIO). |
| `ads27_outnet_build.py` | `import_gds`, `place_ports_fixed`, `_enc` (OA cell %-encoding); pulls in the EM helpers. |
| `ads27_emsetup_clone.py` | Clones/sets up the Momentum EM setup (ports, substrate). |
| `ads27_em.py` | Headless Momentum EM runner (`dex_em_writeSimulationFiles` + `adsMomWrapper`); single-thread env. |
| `ads27_emmodel.py` | emModel handling / cell-dir encoding helpers used by `outnet_build`. |

## E. Whole-PA harmonic balance + objective (ADS_PY)
| Script | Role |
|---|---|
| `ads27_circuit_sim.py` | Puts the OMN into `Agent_lay` (CGH40010F + bias), runs whole-PA **HB** (single-thread, clears stale jobs), `extract_metrics` -> per-freq Pout/DE/PAE/Gain CSV. |
| `ads27_eval.py` | `compute_objective` (longest continuous qualifying band -> rel_bw, flatness, band edges, score) + `_read_metrics_csv`. Only these two functions are used here. |

## F. Inputs / outputs (not scripts)
| File | Role |
|---|---|
| `a3_base.gds` | Flattened real `agent_out3` copper (the expert base). |
| `arm2_s{42,1,2,3,4}.csv`, `arm3_r{1..5}.csv` | Per-eval logs (robustness, 5+5). |
| `arm3_r*_reasoning.jsonl` | Full DeepSeek reasoning + proposed point per iteration. |
| `global_best.json` / `arm3_best.json` / `arm2_best.json` | Best designs (params + metrics). |
| `EXPERIMENT_RESULTS.md` | Readable results writeup. |

---

## Not used in this experiment (legacy / other bases)
`ads27_efj2_build.py`, `ads27_gen_efj2.py` (EFJ2 base, superseded), `ads27_gen_geometry.py`, `ads27_circuit_lf.py`, `ads27_simulate.py` (standalone OMN S-param), `ads27_recon_outtest.py`, `ads27_recon_slot.py`, `ads27_fix_tech.py`, `ads27_flow.py`, `ads27_import_gds.py`, `ads27_ports.py`, `ads27_symbol.py`, `em_setup_batch.py`, `import_gds_batch.py`.
Utility (optional): `ads27_show_ds.py` (inspect a dataset).

---

## E. Supplementary experiments (v2, SYS_PY)
| Script | Role |
|---|---|
| `supp_common.py` | Shared evaluator wrapper (calls `ads27_eval_outnet.py`, rescores at Pin = 30 dBm), budget accounting, resumable CSV logging, start-point handling (`--start nominal|hard`), synthetic objective for `--dry-run`. |
| `supp_baselines.py` | Baselines: `tpe10`, `tpe3`, `perturb` (Gaussian around the start), `cmaes` (CMA-ES from the start). Deterministic per seed; resumes by replaying the log. |
| `supp_llm.py` | LLM arms with prompt v2: `--feedback full|scalar`, `--history on|off`, `--anon`; logs every proposal, reasoning and token count to `*_proposals.jsonl`. |
| `supp_batch.py` | Runs the configuration matrix serially (`--tier rec|full|2|hard`), skips finished runs, resumes interrupted ones. |
| `make_hard_start.py` | Builds the detuned start point (`data/hard_start.json`). |
| `supp_analyze.py` | Per-run metrics, group summaries, Mann–Whitney / log-rank tests with Holm correction, diagnostic figures. |
| `make_fig3.py` | Fig. 3 of the paper and its data table. |
