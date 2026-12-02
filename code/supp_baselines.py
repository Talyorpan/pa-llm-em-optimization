# -*- coding: utf-8 -*-
"""Supplementary NON-LLM baselines (reviewer response). Same evaluator, 24-dim space,
objective, budget rule and nominal first point as the original arms.

  --arm tpe10    Optuna multivariate TPE, n_startup_trials=10 (= original Arm2)
  --arm tpe3     same, n_startup_trials=3
  --arm perturb  nominal + N(0, (sigma*(hi-lo))^2) per dimension, clamped; no history
  --arm cmaes    CMA-ES (cmaes package) in unit-cube coords, mean0 = nominal, sigma0

Every arm evaluates the nominal point first. Deterministic given --seed, so a killed
run is resumed by replaying the logged evaluations (see supp_common.Runner).

Usage:
  python supp_baselines.py --arm perturb --seed 0 --budget 20
  python supp_baselines.py --arm cmaes --seed 0 --budget 20 --dry-run   # no ADS
"""
import os, sys, random, argparse, warnings
import supp_common as C

def run_tpe(rn, seed, n_startup):
    import optuna
    from optuna.samplers import TPESampler
    from optuna.distributions import FloatDistribution
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    warnings.filterwarnings("ignore", category=optuna.exceptions.ExperimentalWarning)
    dists = {k: FloatDistribution(lo, hi) for k, (lo, hi) in C.SPACE.items()}
    study = optuna.create_study(direction="maximize",
                                sampler=TPESampler(seed=seed, multivariate=True,
                                                   n_startup_trials=n_startup, constant_liar=True))
    study.enqueue_trial(dict(C.START))
    while not rn.done:
        t = study.ask(dists)
        x = {k: t.params[k] for k in C.PARAMS}
        score, _ = rn.evaluate(x)
        study.tell(t, C.BAD if score is None else score)

def run_perturb(rn, seed, sigma):
    rng = random.Random(seed)
    rn.evaluate(dict(C.START))
    while not rn.done:
        x = {k: C.START[k] + rng.gauss(0.0, sigma * (hi - lo))
             for k, lo, hi in zip(C.PARAMS, C.LO, C.HI)}
        rn.evaluate(x)

def run_cmaes(rn, seed, sigma, popsize):
    import numpy as np
    from cmaes import CMA
    rn.evaluate(dict(C.START))
    opt = CMA(mean=np.array(C.to_unit(C.START)), sigma=sigma,
              bounds=np.array([[0.0, 1.0]] * len(C.PARAMS)), seed=seed,
              population_size=popsize)
    while not rn.done:
        sols = []
        for _ in range(opt.population_size):
            if rn.done:
                break
            u = opt.ask()
            score, _ = rn.evaluate(C.from_unit(u))
            sols.append((u, -(C.BAD if score is None else score)))   # cmaes minimizes
        if len(sols) == opt.population_size:
            opt.tell(sols)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True, choices=["tpe10", "tpe3", "perturb", "cmaes"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--budget", type=int, default=20)
    ap.add_argument("--sigma", type=float, default=None,
                    help="perturb: std as fraction of range (default 0.08); "
                         "cmaes: sigma0 in unit cube (default 0.10)")
    ap.add_argument("--popsize", type=int, default=None, help="cmaes population (default 4+3ln(d)=13)")
    ap.add_argument("--max-invalid", type=int, default=200)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true", help="synthetic objective, no ADS")
    ap.add_argument("--start", choices=["nominal", "hard"], default="nominal",
                    help="first point / search centre: expert design or hard_start.json")
    a = ap.parse_args()
    C.set_start(a.start)

    sigma = a.sigma if a.sigma is not None else (0.10 if a.arm == "cmaes" else 0.08)
    out = a.out or os.path.join(C.runs_dir(a.dry_run),
                                "%s_s%d_b%d.csv" % (a.arm, a.seed, a.budget))
    meta = {"arm": a.arm, "seed": a.seed, "budget": a.budget, "dry_run": a.dry_run,
            "start": a.start, "start_score": C.START_SCORE,
            "max_invalid": a.max_invalid, "python": sys.version.split()[0]}
    if a.arm.startswith("tpe"):
        import optuna
        meta.update({"sampler": "TPESampler(multivariate=True, constant_liar=True)",
                     "n_startup_trials": int(a.arm[3:]), "optuna": optuna.__version__})
    elif a.arm == "perturb":
        meta.update({"sigma_frac_of_range": sigma})
    else:
        import cmaes
        meta.update({"sigma0_unit": sigma, "popsize": a.popsize or "default", "cmaes": cmaes.__version__})

    rn = C.Runner(out, a.arm, a.seed, a.budget, a.max_invalid, a.dry_run, replay=True, meta=meta)
    try:
        if a.arm.startswith("tpe"):
            run_tpe(rn, a.seed, int(a.arm[3:]))
        elif a.arm == "perturb":
            run_perturb(rn, a.seed, sigma)
        else:
            run_cmaes(rn, a.seed, sigma, a.popsize)
    except C.BudgetDone:
        pass
    finally:
        rn.close()

if __name__ == "__main__":
    main()
