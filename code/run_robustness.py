# -*- coding: utf-8 -*-
"""Robustness batch: run Arm2 (Optuna) over several seeds and Arm3 (DeepSeek LLM)
over several independent runs, each a 20-eval optimization on the same 24-dim space.
Each run writes its own CSV; a run whose CSV already has BUDGET rows is skipped, so
the batch is relaunchable after the 30-min background cap (it resumes where it left
off). Runs in SYSTEM python; each driver shells out to ADS python for hf_eval.
"""
import os, sys, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
BUDGET = 20
ARM2 = [(42, "arm2_s42.csv"), (1, "arm2_s1.csv"), (2, "arm2_s2.csv"),
        (3, "arm2_s3.csv"), (4, "arm2_s4.csv")]
ARM3 = ["arm3_r1.csv", "arm3_r2.csv", "arm3_r3.csv", "arm3_r4.csv", "arm3_r5.csv"]

def nrows(f):
    p = os.path.join(HERE, f)
    return (sum(1 for _ in open(p)) - 1) if os.path.isfile(p) else 0

def done(f):
    return nrows(f) >= BUDGET

def main():
    for seed, out in ARM2:
        if done(out):
            print("[skip] %s (%d rows)" % (out, nrows(out))); continue
        print("=== Arm2 Optuna seed=%d -> %s (have %d/%d) ===" % (seed, out, nrows(out), BUDGET))
        subprocess.run([PY, os.path.join(HERE, "ads27_arm2_optuna.py"),
                        "--budget", str(BUDGET), "--seed", str(seed), "--out", out], cwd=HERE)
    for out in ARM3:
        if done(out):
            print("[skip] %s (%d rows)" % (out, nrows(out))); continue
        print("=== Arm3 DeepSeek -> %s (have %d/%d) ===" % (out, nrows(out), BUDGET))
        subprocess.run([PY, os.path.join(HERE, "ads27_arm3_llm.py"),
                        "--budget", str(BUDGET), "--model", "deepseek-flash", "--out", out], cwd=HERE)
    # report completion status
    print("\n[robustness status]")
    for _, o in ARM2: print("  %-14s %d/%d" % (o, nrows(o), BUDGET))
    for o in ARM3:    print("  %-14s %d/%d" % (o, nrows(o), BUDGET))
    if all(done(o) for _, o in ARM2) and all(done(o) for o in ARM3):
        print("ALL ROBUSTNESS RUNS DONE")

if __name__ == "__main__":
    main()
