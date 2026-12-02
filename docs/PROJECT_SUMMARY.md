> **Note (v2).** Written for v1. For the current experimental conclusions see the top-level README and `results/`.

# Project Summary — LLM-Assisted vs. Standard-Algorithm Optimization of a PA Output Matching Network

## 1. What this project is
A controlled study of **optimizer efficiency** for power-amplifier (PA) output-matching-network (OMN)
design, run entirely headless on the **ADS 2027 official Python API**. The same full-wave
EM + harmonic-balance (HB) evaluator is driven by two interchangeable proposers:

- **Arm 2 (standard algorithm):** Optuna **TPE** Bayesian optimization.
- **Arm 3 (LLM):** DeepSeek `deepseek-flash` used as an **in-context optimizer** (reads history,
  proposes the next point as JSON; no fine-tuning, no gradients).

Only the proposer differs; evaluator, 24-D search space, budget (20 HF evals), nominal seed point,
and single-thread determinism are identical. The OMN is a contour-superposed transmission line (CSTL)
parameterization built on the expert design `agent_out3`.

## 2. Headline results
- **Best design:** LLM rel_bw **1.045** (band 1.05–3.35 GHz) vs TPE 1.034 (1.05–3.30) vs nominal 0.988 (1.05–3.10).
- **Robustness (5 runs each):** LLM first beats the expert at eval **4.2±1.5** vs TPE **17.0±2.9**;
  beats nominal in **10.2±2.7 / 20** evals vs **1.8±1.3**; **5/5** runs improve vs **3/5**.
- **Takeaway:** single-best quality is close; the LLM's real advantage is **sample efficiency + robustness**.
- Best design, in-band (EM/HB simulation): Pout 40.0–42.4 dBm, DE 60.2–71.1%, gain flatness 2.39 dB.

## 3. Programs used
See `PROGRAMS_USED.md` for the full, dependency-verified list (15 core scripts across two Python
interpreters, grouped by role, with the call chain). Summary of the chain:

`run_robustness` -> `arm2_optuna` / `arm3_llm` -> (subprocess) `eval_outnet`
`eval_outnet` -> `outnet_space` + `a3_build` + `circuit_sim` + `eval`
`a3_build` -> (subprocess) `gen_a3` (<- `gen_outnet`), `snap_ports`; imports `outnet_build` (<- `emsetup_clone`, `em`, `emmodel`)

## 4. Hard-won lessons (the ones that cost time)

### Infrastructure / ADS
1. **Two interpreters.** System Python (optuna, openai, gdstk, shapely) runs the optimizers and geometry;
   ADS Python (`keysight.ads`) runs EM/HB. ADS Python lacks gdstk/optuna/openai, so geometry is produced
   by shelling out to system Python.
2. **Determinism requires single-thread.** Multithreaded floating-point reduction on near-resonant
   geometries gave rel_bw jumping 0.0–1.5 for *identical* parameters. Forcing single-thread
   (`OMP/MKL/OPENBLAS/ADS/HPEESOF_MOM_NUM_THREADS=1` + `max_threads_per_job=1`) makes a run bit-for-bit
   reproducible (verified 3/3). Without this, an optimizer comparison is meaningless.
3. **Zombie HB jobs.** A HB killed mid-submit (e.g. a background time cap) leaves a `Submitted` job that
   blocks every later submit ("Design Cloud job ... is already running"). Clear all jobs before each submit
   and retry failed evals. Check progress every ~5 evals so you don't burn the budget on failures.
4. **Clean the EM sim dir before each run** (`shutil.rmtree`) to avoid cross-sweep contamination.
5. **emModel format must match.** `agent_out3` uses a binary SIO emModel; transplant `proj.sio` + `proj.sam`
   and remove stale `.smo`. A SIO/CITI mismatch silently gave wrong metrics (0.578 vs the correct 0.96).
6. **OA cell directory %-encoding** (uppercase->%<L>, space->#20, other->#<hex>) is needed to locate and write
   the right emModel directory headlessly.
7. **Headless GDS import:** use `strm2oa.exe`; `de_import_design -m` hangs on an import-options dialog.
8. **EM-setup automation gotchas:** divide coordinates by `db_factor`; AEL uses `listlen` (not `length`);
   this is Momentum, not FEM.

### Physics / modeling
9. **Port placement is make-or-break.** Edge ports must sit exactly ON the conductor edge and point
   OUTWARD along the trace axis (copper +x -> 180 deg, -x -> 0, -y -> 90, +y -> -90). Off-edge or too-deep
   gives Momentum "pin not connected" or distorted results. Snap by marching toward copper; the 16-port
   case needed MARGIN = 1.0 mil.
10. **Objective = longest CONTIGUOUS qualifying band.** Every swept point in the band must satisfy
    Pout >= 40 dBm AND DE >= 60%; a single sub-spec point (e.g. a -999 dropout mid-band) breaks it.
    A naive min/max over qualifying frequencies ignores gaps and reports a false bandwidth.
11. **Reproduce the baseline exactly (subtract-and-add).** Take the real flattened copper, subtract each
    segment's rectangle, add the modulated CSTL polygon; at a1=b1=0 this reproduces the expert layout
    point-for-point — a physically meaningful nominal and a fair identical start for both arms.

### Experiment design
12. **Search-space headroom.** The 21-D (widths + CSTL shape) subspace alone could NOT beat the expert
    nominal — it is a local optimum there. Adding 3 shunt-stub lengths opened the improvable headroom.
    Effective dimensionality is low: stub lengths dominate (~90% of the gain), CSTL swing ~1%.
13. **Fair protocol.** Identical evaluator/space/budget/nominal-seed/determinism; the LLM is given only the
    same scalar feedback as TPE (no per-frequency curves, no physical hints).
14. **LLM-as-optimizer practicalities.** `deepseek-flash` is a reasoning model -> needs large
    `max_tokens` (~16000); use `response_format={"type":"json_object"}`; clamp the reply to bounds;
    make it resumable from the CSV; save the reasoning stream (`*_reasoning.jsonl`) — it is the
    interpretability evidence (TPE is a black box).
15. **Cost.** ~33 s per HF eval; keep budgets modest. A power sweep is worth running only on the best
    design (and a few spot frequencies), not on every candidate.

### Paper framing (honesty)
16. Call it **LLM-in-the-loop / in-context optimization** (cf. OPRO), NOT "agent"/"autonomous" — there is
    no tool use or autonomy, just history-conditioned proposal.
17. The single-best TPE vs LLM gap is small; lead with **sample efficiency + robustness**, and let the
    best-design table only show that both produce a valid broadband PA.
18. Don't package CSTL swing as the innovation — ablation shows it contributes ~1%.
19. These are **simulation** results; label figures "simulated", not "measured", unless actually fabricated.

## 5. Package contents (this zip)
- `code/` — the 15 core scripts + `a3_base.gds` (expert base copper).
- `docs/` — this summary, `PROGRAMS_USED.md`, `EXPERIMENT_RESULTS.md`, the Section II Word draft,
  and the figure drawing specs.
- `data/` — robustness logs (`arm2_s*.csv`, `arm3_r*.csv`), LLM reasoning (`*_reasoning.jsonl`),
  figure data (`robust_*.csv`, `compare3_perfreq.csv`), per-frequency tables (nominal/TPE/LLM best),
  best-design params (`*_best.json`, `global_best.json`), a full example round (`round_r1_iter19.txt`),
  and the three figures (`fig_*.png`).

## 6. Reproduce
1. Set the two interpreters (see `PROGRAMS_USED.md`) and the single-thread env vars.
2. `run_robustness.py` relaunches Arm2 (seeds 42/1/2/3/4) and Arm3 (5 runs); it is resumable.
3. A single evaluation: `ADS_PY ads27_eval_outnet.py --x <24-var JSON> --tag <name>`.
4. The DeepSeek API key is read from `the DEEPSEEK_API_KEY environment variable (or DEEPSEEK_KEY_FILE)` (never hardcoded).
