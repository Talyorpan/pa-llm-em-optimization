# -*- coding: utf-8 -*-
"""ARM 2 (standard algorithm): Optuna TPE Bayesian optimization of the 22-param
whole-output-network OMN, HF-only, fixed budget. Fair baseline vs the LLM arm.

Runs in SYSTEM python (optuna lives here). Each valid trial shells out to ADS python
to run hf_eval (EM + Agent_lay HB). ask/tell loop so the budget counts HF simulations,
not cheap geometry-invalid rejections. Every evaluation is logged to a CSV for the
convergence analysis (best-score vs HF-eval index).

Usage: python ads27_arm2_optuna.py [--budget 50] [--seed 42] [--out <csv>]
"""
import os, sys, json, csv, time, subprocess, argparse
import optuna
from optuna.samplers import TPESampler
from optuna.distributions import FloatDistribution
import ads27_outnet_space as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ADS = os.environ.get("HPEESOF_DIR", r"D:\Program Files\Keysight\ADS2027")
ADS_PY = os.path.join(ADS, "tools", "python", "python.exe")
BAD = -1e9

def ads_env():
    e = dict(os.environ)
    e["HPEESOF_DIR"] = ADS
    e["PATH"] = os.path.join(ADS, "bin") + os.pathsep + e.get("PATH", "")
    e["ADS_PRODSEL_AUTOSTART"] = "true"
    e["ADS_PRODSEL_PREVIOUS"] = "b_ads_inclusive"
    # single-thread -> deterministic/reproducible EM+HB (see ads27_em.ads_env)
    for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "ADS_NUM_THREADS", "HPEESOF_MOM_NUM_THREADS"):
        e[v] = "1"
    return e

def run_hf(x, tag, retries=2):
    """Shell out to ADS python hf_eval; parse RESULT_JSON. Retry on transient failure
    (stale lock / busy workspace); the geometry is deterministic so a retry succeeds."""
    for att in range(retries + 1):
        r = subprocess.run([ADS_PY, os.path.join(HERE, "ads27_eval_outnet.py"),
                            "--x", json.dumps(x), "--tag", tag],
                           env=ads_env(), capture_output=True, text=True, cwd=HERE)
        for line in r.stdout.splitlines():
            if line.startswith("RESULT_JSON: "):
                try:
                    obj = json.loads(line[len("RESULT_JSON: "):])
                except Exception:
                    obj = None
                if obj is not None and obj.get("valid", False):
                    return obj
        sys.stderr.write("[hf fail att%d] tag=%s rc=%d\n%s\n" % (att, tag, r.returncode, r.stdout[-400:]))
    return None

PARAMS = list(sp.search_space().keys())
CSV_COLS = (["hf_idx", "trial", "wall_s", "valid", "score", "best_so_far",
             "gate_pass", "rel_bw", "flatness_dB", "band_lo", "band_hi", "n_qual"] + PARAMS)

def _row(hf_idx, trial, wall_s, valid, score, best, obj, x):
    r = {"hf_idx": hf_idx, "trial": trial, "wall_s": round(wall_s, 1),
         "valid": valid, "score": round(score, 5), "best_so_far": round(best, 5),
         "gate_pass": obj.get("gate_pass"), "rel_bw": obj.get("objective_rel_bw"),
         "flatness_dB": obj.get("gain_flatness_dB"), "band_lo": obj.get("band_lo_GHz"),
         "band_hi": obj.get("band_hi_GHz"), "n_qual": obj.get("n_qual")}
    r.update({p: round(x[p], 5) for p in PARAMS})
    return r

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=50, help="number of HF simulations")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=os.path.join(HERE, "arm2_optuna_log.csv"))
    ap.add_argument("--max-invalid", type=int, default=200, help="cap cheap invalid rejects")
    a = ap.parse_args()

    dists = {k: FloatDistribution(lo, hi) for k, (lo, hi) in sp.search_space().items()}
    # RESUMABLE: persist the study in SQLite so a relaunch (after the 30-min background
    # cap) continues instead of restarting. n_hf resumes from the CSV data rows.
    _base = os.path.splitext(os.path.basename(a.out))[0]   # per-run study (multi-seed safe)
    storage = "sqlite:///" + os.path.join(HERE, _base + ".db").replace("\\", "/")
    study = optuna.create_study(study_name=_base, storage=storage, load_if_exists=True,
                                direction="maximize",
                                sampler=TPESampler(seed=a.seed, multivariate=True,
                                                   n_startup_trials=10, constant_liar=True))
    resume = os.path.isfile(a.out) and sum(1 for _ in open(a.out)) > 1
    n_hf = (sum(1 for _ in open(a.out)) - 1) if resume else 0
    best = BAD; best_x = None
    if resume:
        import json as _j
        for r in csv.DictReader(open(a.out)):
            if float(r["score"]) > best:
                best = float(r["score"]); best_x = {p: float(r[p]) for p in PARAMS}
        print("[arm2] RESUME: %d HF evals already done, best=%.4f" % (n_hf, best))
    else:
        study.enqueue_trial(sp.nominal())   # seed with the nominal (real-design) point

    f = open(a.out, "a" if resume else "w", newline="")
    wr = csv.DictWriter(f, fieldnames=CSV_COLS)
    if not resume:
        wr.writeheader(); f.flush()
    t0 = time.time()
    n_invalid = 0
    print("[arm2] Optuna TPE, HF budget=%d, seed=%d, dims=%d" % (a.budget, a.seed, len(PARAMS)))
    while n_hf < a.budget and n_invalid < a.max_invalid:
        trial = study.ask(dists)
        x = {p: trial.params[p] for p in PARAMS}
        ok, mn, bad_seg = sp.geometry_valid(x)
        if not ok:
            n_invalid += 1
            study.tell(trial, BAD)
            continue
        n_hf += 1
        tag = "arm2_%02d" % n_hf
        obj = run_hf(x, tag)
        if obj is None or not obj.get("valid", False):
            score = BAD; obj = obj or {}
            print("[%2d/%d] HF FAILED (trial %d)" % (n_hf, a.budget, trial.number))
        else:
            score = float(obj["score"])
        study.tell(trial, score)
        if score > best:
            best = score; best_x = dict(x)
        wr.writerow(_row(n_hf, trial.number, time.time() - t0, ok, score, best, obj, x)); f.flush()
        print("[%2d/%d] score=%.4f rel_bw=%s gate=%s flat=%s band=%s-%s | best=%.4f (invalid skipped=%d)"
              % (n_hf, a.budget, score, obj.get("objective_rel_bw"), obj.get("gate_pass"),
                 obj.get("gain_flatness_dB"), obj.get("band_lo_GHz"), obj.get("band_hi_GHz"),
                 best, n_invalid))
    f.close()
    print("\n[arm2 DONE] HF evals=%d  invalid skipped=%d  wall=%.0fs" % (n_hf, n_invalid, time.time() - t0))
    print("[arm2 BEST] score=%.4f" % best)
    if best_x is not None:
        print("  params:", json.dumps({k: round(v, 4) for k, v in best_x.items()}))
        json.dump({"score": best, "params": best_x},
                  open(os.path.join(HERE, "arm2_best.json"), "w"), indent=1)
    print("  log CSV: %s" % a.out)

if __name__ == "__main__":
    main()
