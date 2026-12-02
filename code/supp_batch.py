# -*- coding: utf-8 -*-
"""Batch driver for the supplementary experiments. Runs SERIALLY (the ADS evaluator
uses one fixed build cell). Relaunch the same command at any time: finished runs are
skipped and an interrupted run resumes where it stopped.

Runs are interleaved round-robin (run 0 of every group, then run 1, ...) so that a
partially finished batch still gives balanced groups.

  python supp_batch.py --plan                 # list jobs + time estimate, run nothing
  python supp_batch.py                        # tier "rec" (chosen plan, ~11.5 h)
  python supp_batch.py --tier full            # all 7 groups x 10 runs (~28 h)
  python supp_batch.py --tier 2               # optional set
  python supp_batch.py --tier hard            # poor-initial-design set (needs hard_start.json)
  python supp_batch.py --only B2,L1           # subset of groups
  python supp_batch.py --dry-run --mock-llm --budget 6 --runs 2   # smoke test

Tier "rec" does not run B0: the paper's five TPE runs (arm2_s1..s4, s42) used exactly
the B0 setup (TPE n_startup=10, nominal enqueued, Pin=30 dBm testbench) and are reused
as B0 by supp_analyze.py.
"""
import os, sys, csv, time, argparse, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.environ.get("PA_DATA", os.path.join(REPO, "data"))
RESULTS = os.environ.get("PA_RESULTS", os.path.join(REPO, "results"))
PY = sys.executable

# group id -> (script, extra args, est. seconds per HF eval, description)
GROUPS = {
    "B0": ("supp_baselines.py", ["--arm", "tpe10"], 50, "TPE, 10 random startup (= original Arm2)"),
    "B1": ("supp_baselines.py", ["--arm", "tpe3"], 50, "TPE, 3 random startup"),
    "B2": ("supp_baselines.py", ["--arm", "perturb"], 50, "nominal + Gaussian perturbation, sigma=0.08 range"),
    "B3": ("supp_baselines.py", ["--arm", "cmaes"], 50, "CMA-ES from nominal, sigma0=0.10 (unit cube)"),
    "L0": ("supp_llm.py", ["--feedback", "full"], 110, "LLM, full feedback (= Arm3, prompt v2)"),
    "L1": ("supp_llm.py", ["--feedback", "scalar"], 110, "LLM, scalar feedback only"),
    "L2": ("supp_llm.py", ["--history", "off"], 90, "LLM, no history"),
    "L3": ("supp_llm.py", ["--anon"], 110, "LLM, anonymized generic black-box task"),
}
TIERS = {
    "rec": [(g, 20, 5) for g in ("B2", "B3", "L0", "L1", "L2")],
    "full": [(g, 20, 10) for g in ("B0", "B1", "B2", "B3", "L0", "L1", "L2")],
    "2": [("L3", 20, 10), ("B1", 40, 3), ("B3", 40, 3), ("L1", 40, 3)],
    # poor initial design: every arm starts from hard_start.json (make_hard_start.py)
    "hard": [(g, 20, 5) for g in ("B2", "B3", "L0")],
}

def job_cmd(g, run, budget, a):
    script, extra, _, _ = GROUPS[g]
    cmd = [PY, os.path.join(HERE, script)] + extra + ["--budget", str(budget)]
    if script == "supp_baselines.py":
        cmd += ["--seed", str(run)]
        out = "%s_s%d_b%d.csv" % (extra[1], run, budget)
    else:
        cmd += ["--arm", g, "--run", str(run)]
        out = "%s_r%d_b%d.csv" % (g, run, budget)
        if a.mock_llm:
            cmd.append("--mock-llm")
    if a.dry_run:
        cmd.append("--dry-run")
    if a.tier == "hard":
        cmd += ["--start", "hard"]
    d = os.path.join(DATA, "supp_runs" + ("_hard" if a.tier == "hard" else "") + ("_dry" if a.dry_run else ""))
    return cmd, os.path.join(d, out)

def n_done(path):
    if not os.path.isfile(path):
        return 0
    return sum(1 for _ in csv.DictReader(open(path, newline="")))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(TIERS), default="rec")
    ap.add_argument("--only", default="", help="comma list of group ids")
    ap.add_argument("--runs", type=int, default=None, help="override runs per group")
    ap.add_argument("--budget", type=int, default=None, help="override budget")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mock-llm", action="store_true")
    a = ap.parse_args()
    if a.tier == "hard" and not os.path.isfile(os.path.join(DATA, "hard_start.json")):
        raise SystemExit("hard_start.json missing: run make_hard_start.py first")
    only = set(s.strip() for s in a.only.split(",") if s.strip())

    spec = [(g, a.budget or b, a.runs or r) for g, b, r in TIERS[a.tier] if not only or g in only]
    jobs = []
    for run in range(max(r for _, _, r in spec)):
        for g, b, r in spec:
            if run < r:
                cmd, out = job_cmd(g, run, b, a)
                jobs.append((g, run, b, cmd, out))

    todo_s = 0
    print("%-4s %-4s %-6s %-8s %s" % ("grp", "run", "budget", "done", "csv"))
    for g, run, b, cmd, out in jobs:
        d = n_done(out)
        todo_s += max(0, b - d) * GROUPS[g][2]
        print("%-4s %-4d %-6d %3d/%-4d %s" % (g, run, b, d, b, os.path.basename(out)))
    print("\nremaining: %d evals-worth, est. %.1f h serial (real ADS timing)"
          % (sum(max(0, b - n_done(o)) for _, _, b, _, o in jobs), todo_s / 3600.0))
    for g in sorted(set(j[0] for j in jobs)):
        print("  %s: %s" % (g, GROUPS[g][3]))
    if a.plan:
        return

    log = open(os.path.join(DATA, "supp_batch.log"), "a", encoding="utf-8")
    for g, run, b, cmd, out in jobs:
        if n_done(out) >= b:
            continue
        t = time.time()
        print("\n=== %s run %d (budget %d) ===" % (g, run, b), flush=True)
        rc = subprocess.run(cmd, cwd=HERE).returncode
        msg = "%s %s run=%d budget=%d rc=%d done=%d/%d %.0fs" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), g, run, b, rc, n_done(out), b, time.time() - t)
        print(msg); log.write(msg + "\n"); log.flush()
        if rc != 0:
            print("  !! nonzero exit; continuing with next job (rerun the batch to retry)")
    log.close()
    print("\n[batch] pass finished; rerun with --plan to see what is left")

if __name__ == "__main__":
    main()
