# -*- coding: utf-8 -*-
"""Shared pieces for the supplementary (reviewer-response) experiments.

- run_hf(): same ADS subprocess evaluator as ads27_arm2_optuna / ads27_arm3_llm
- mock_eval(): cheap synthetic stand-in for --dry-run (no ADS, for testing the loop)
- Runner: budget accounting + unified CSV log + deterministic replay on resume

Budget rule (identical to the original arms): only geometry-valid candidates that are
actually simulated count toward the HF budget; geometry-invalid candidates are rejected
for free, counted in n_invalid and capped by --max-invalid.

NOTE: ads27_eval_outnet always builds into the same cell (a3_gen) and reads the newest
.ds file, so evaluations must run SERIALLY (one process at a time).
"""
import os, sys, csv, json, math, time, subprocess
import ads27_outnet_space as sp

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.environ.get("PA_DATA", os.path.join(REPO, "data"))
RESULTS = os.environ.get("PA_RESULTS", os.path.join(REPO, "results"))
ADS = os.environ.get("HPEESOF_DIR", r"D:\Program Files\Keysight\ADS2027")
WS = os.environ.get("ADS_WS", r"C:\path\to\ADS_workspace")   # ADS workspace with F_lib/Agent_lay
ADS_PY = os.path.join(ADS, "tools", "python", "python.exe")
RUNS_DIR = os.path.join(DATA, "supp_runs")
BAD = -1e9

SPACE = sp.search_space()
PARAMS = list(SPACE.keys())
NOMINAL = sp.nominal()
LO = [SPACE[k][0] for k in PARAMS]
HI = [SPACE[k][1] for k in PARAMS]

CSV_COLS = (["hf_idx", "wall_s", "score", "best_so_far", "rel_bw", "flatness_dB",
             "band_lo", "band_hi", "n_qual", "hf_failed", "n_invalid", "llm_tokens",
             "arm", "seed"] + PARAMS)


# ---------------- coordinates ----------------
def to_unit(x):
    return [(x[k] - lo) / (hi - lo) for k, lo, hi in zip(PARAMS, LO, HI)]

def from_unit(u):
    return {k: lo + min(1.0, max(0.0, float(v))) * (hi - lo)
            for k, v, lo, hi in zip(PARAMS, u, LO, HI)}

def clamp(x):
    out = {}
    for k, lo, hi in zip(PARAMS, LO, HI):
        try:
            v = float(x.get(k, START[k]))
            if not math.isfinite(v):
                v = START[k]
        except Exception:
            v = START[k]
        out[k] = min(hi, max(lo, v))
    return out


# ---------------- evaluators ----------------
def ads_env():
    e = dict(os.environ)
    e["HPEESOF_DIR"] = ADS
    e["PATH"] = os.path.join(ADS, "bin") + os.pathsep + e.get("PATH", "")
    e["ADS_PRODSEL_AUTOSTART"] = "true"
    e["ADS_PRODSEL_PREVIOUS"] = "b_ads_inclusive"
    for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "ADS_NUM_THREADS", "HPEESOF_MOM_NUM_THREADS"):
        e[v] = "1"   # single-thread -> deterministic EM/HB (same as original arms)
    return e

# The paper's objective is evaluated at a FIXED Pin = 30 dBm. Agent_lay was later changed
# (2026-11-19) to a Pin sweep 15..32 dBm and ads27_eval._read_metrics_csv keeps the
# HIGHEST Pin, which silently moves the objective to 32 dBm (nominal 0.921 instead of
# 0.98795). run_hf therefore re-reads the per-eval metrics CSV and rescores at PIN_DBM.
PIN_DBM = 30.0
EXPECTED_NOMINAL = 0.98795          # nominal score of the paper / pilot runs at 30 dBm

# Start point shared by every arm (first evaluation, search centre, LLM reference).
# "nominal" = expert design (default); "hard" = detuned design from hard_start.json
# (made by make_hard_start.py). set_start() must be called before any run starts.
START_FILE = os.path.join(DATA, "hard_start.json")
START, START_SCORE, START_NAME = dict(NOMINAL), EXPECTED_NOMINAL, "nominal"

def set_start(name):
    global START, START_SCORE, START_NAME
    if name == "nominal":
        START, START_SCORE = dict(NOMINAL), EXPECTED_NOMINAL
    elif name == "hard":
        d = json.load(open(START_FILE))
        START, START_SCORE = {k: float(d["x"][k]) for k in PARAMS}, float(d["score"])
    else:
        raise ValueError(name)
    START_NAME = name
    return START, START_SCORE

def runs_dir(dry_run):
    return RUNS_DIR + ("_hard" if START_NAME == "hard" else "") + ("_dry" if dry_run else "")
WS_DATA = os.path.join(WS, "data")       # ADS dataset/CSV output of the workspace
FLAT_MAX, FLAT_PENALTY, NOBAND_PENALTY = 2.5, 1.0, 1.0   # = ads27_eval_outnet.score_of

def score_of(o):
    rb = o.get("objective_rel_bw", 0.0)
    if o.get("n_qual", 0) <= 0:
        return rb - NOBAND_PENALTY
    return rb - FLAT_PENALTY * max(0.0, o.get("gain_flatness_dB", 0.0) - FLAT_MAX)

def rescore_at_pin(tag, pin=PIN_DBM):
    import ads27_eval as ev
    p = os.path.join(WS_DATA, tag + "_hf_circuit_pa.csv")
    rows = []
    for d in csv.DictReader(open(p, newline="")):
        if abs(float(d["Pin_dBm"]) - pin) < 1e-6:
            rows.append({k: float(d[k]) for k in ("RFfreq_GHz", "Pin_dBm", "Pout_dBm", "DE_pct", "Gain_dB")})
    if not rows:
        raise RuntimeError("no Pin=%.1f dBm rows in %s -- check the Agent_lay power sweep" % (pin, p))
    o = ev.compute_objective(rows)
    o["valid"] = True; o["score"] = score_of(o); o["pin_dBm"] = pin
    return o

def run_hf(x, tag, retries=2):
    """ADS EM + whole-PA HB via ads27_eval_outnet.py, rescored at PIN_DBM.
    Returns objective dict or None."""
    if _run_hf_raw(x, tag, retries) is None:
        return None
    return rescore_at_pin(tag)

def _run_hf_raw(x, tag, retries=2):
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

def mock_eval(x):
    """Synthetic objective for --dry-run only. Roughly mimics the real one: nominal ~0.988,
    a hidden better point nearby, upper band edge quantized to the 0.05 GHz sweep grid."""
    u = to_unit(x); u0 = to_unit(NOMINAL)
    tgt = [b + (0.06 if i % 3 == 1 else -0.03) for i, b in enumerate(u0)]
    d = sum((a - b) ** 2 for a, b in zip(u, tgt)) / len(u)
    d0 = sum((a - b) ** 2 for a, b in zip(u0, tgt)) / len(u)
    fh = 3.10 + 0.30 * (math.exp(-d / 0.004) - math.exp(-d0 / 0.004)) - 2.0 * max(0.0, d - 0.02)
    fh = round(round(fh / 0.05) * 0.05, 3)
    fl = 1.05
    flat = 2.30 + 25.0 * d
    if fh <= fl + 0.05:
        return {"valid": True, "objective_rel_bw": 0.0, "gain_flatness_dB": flat,
                "band_lo_GHz": 0.0, "band_hi_GHz": 0.0, "n_qual": 0, "score": -1.0}
    rb = 2 * (fh - fl) / (fh + fl)
    return {"valid": True, "objective_rel_bw": rb, "gain_flatness_dB": flat,
            "band_lo_GHz": fl, "band_hi_GHz": fh, "n_qual": int(round((fh - fl) / 0.05)) + 1,
            "score": rb - max(0.0, flat - 2.5)}


# ---------------- runner ----------------
class BudgetDone(Exception):
    pass

class ReplayMismatch(RuntimeError):
    pass

class Runner:
    """Budget accounting + CSV log.

    Resume, two modes:
      replay=True  (deterministic samplers): the algorithm re-runs from scratch with the
                   same seed; the first len(log) valid evaluations are served from the CSV
                   (and checked against the re-proposed x), the rest are simulated.
      replay=False (LLM arms): counters/best are restored from the CSV and the caller
                   rebuilds its own history; nothing is re-proposed.
    """
    def __init__(self, out, arm, seed, budget, max_invalid=200, dry_run=False,
                 replay=True, meta=None):
        self.out, self.arm, self.seed = out, arm, seed
        self.budget, self.max_invalid = budget, max_invalid
        self.dry_run, self.replay = dry_run, replay
        self.n_hf = 0; self.n_invalid = 0; self.best = BAD; self.best_x = None
        self.t0 = time.time(); self.wall_prev = 0.0
        self.cached = []
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        if os.path.isfile(out):
            self.cached = list(csv.DictReader(open(out, newline="")))
        if self.cached:
            self.wall_prev = float(self.cached[-1]["wall_s"])
            if not replay:
                self.n_hf = len(self.cached)
                self.n_invalid = int(self.cached[-1]["n_invalid"])
                for r in self.cached:
                    if float(r["score"]) > self.best:
                        self.best = float(r["score"]); self.best_x = {k: float(r[k]) for k in PARAMS}
            print("[%s] RESUME from %s: %d evals logged" % (arm, os.path.basename(out), len(self.cached)))
        self.f = open(out, "a" if self.cached else "w", newline="")
        self.wr = csv.DictWriter(self.f, fieldnames=CSV_COLS)
        if not self.cached:
            self.wr.writeheader(); self.f.flush()
        if meta is not None:
            mp = os.path.splitext(out)[0] + ".meta.json"
            hist = json.load(open(mp)) if os.path.isfile(mp) else []
            if isinstance(hist, dict):
                hist = [hist]
            meta = dict(meta); meta["launched"] = time.strftime("%Y-%m-%d %H:%M:%S")
            meta["resumed_from_evals"] = len(self.cached)
            hist.append(meta)
            json.dump(hist, open(mp, "w"), indent=1)

    @property
    def done(self):
        return self.n_hf >= self.budget or self.n_invalid >= self.max_invalid

    def evaluate(self, x, llm_tokens=0):
        """Returns (score, info). score=None for a geometry-invalid (free) candidate.
        Raises BudgetDone when the budget/invalid cap is already exhausted."""
        if self.done:
            raise BudgetDone()
        x = clamp(x)
        ok, mn, seg = sp.geometry_valid(x)
        if not ok:
            self.n_invalid += 1
            return None, {"invalid": True, "tightest_seg": seg, "min_half_width_mm": mn}
        self.n_hf += 1
        i = self.n_hf
        if self.replay and i <= len(self.cached):
            r = self.cached[i - 1]
            for k in PARAMS:
                if abs(float(r[k]) - x[k]) > 1e-4 * max(1.0, abs(x[k])):
                    raise ReplayMismatch("eval %d, %s: log %.6f vs replay %.6f -- sampler not "
                                         "deterministic (library version changed?). Move %s "
                                         "away and rerun." % (i, k, float(r[k]), x[k], self.out))
            score = float(r["score"])
            info = {"objective_rel_bw": float(r["rel_bw"]), "gain_flatness_dB": float(r["flatness_dB"]),
                    "band_lo_GHz": float(r["band_lo"]), "band_hi_GHz": float(r["band_hi"]),
                    "n_qual": int(float(r["n_qual"])), "replayed": True}
            if score > self.best:
                self.best = score; self.best_x = dict(x)
            return score, info
        obj = mock_eval(x) if self.dry_run else run_hf(x, "%s%s_s%s_%02d" % ("hard_" if START_NAME == "hard" else "", self.arm, self.seed, i))
        failed = obj is None or not obj.get("valid", False)
        if failed:
            obj = {}; score = BAD
        else:
            score = float(obj["score"])
        if (i == 1 and not self.dry_run and all(abs(x[k] - START[k]) < 1e-9 for k in PARAMS)
                and abs(score - START_SCORE) > 1e-4):
            self.f.close()
            raise RuntimeError("nominal scored %.5f, expected %.5f: the evaluator/testbench no "
                               "longer matches the paper setup. Fix it, then delete %s and rerun."
                               % (score, START_SCORE, self.out))
        if score > self.best:
            self.best = score; self.best_x = dict(x)
        row = {"hf_idx": i, "wall_s": round(self.wall_prev + time.time() - self.t0, 1),
               "score": round(score, 6), "best_so_far": round(self.best, 6),
               "rel_bw": obj.get("objective_rel_bw", 0.0), "flatness_dB": obj.get("gain_flatness_dB", 999.0),
               "band_lo": obj.get("band_lo_GHz", 0.0), "band_hi": obj.get("band_hi_GHz", 0.0),
               "n_qual": obj.get("n_qual", 0), "hf_failed": int(failed), "n_invalid": self.n_invalid,
               "llm_tokens": llm_tokens, "arm": self.arm, "seed": self.seed}
        row.update({k: round(x[k], 6) for k in PARAMS})
        self.wr.writerow(row); self.f.flush()
        print("[%s s%s %2d/%d] score=%.4f band=%s-%s flat=%s | best=%.4f invalid=%d"
              % (self.arm, self.seed, i, self.budget, score, row["band_lo"], row["band_hi"],
                 row["flatness_dB"] if failed else round(row["flatness_dB"], 2), self.best, self.n_invalid))
        info = dict(obj); info["replayed"] = False
        return score, info

    def close(self):
        self.f.close()
        print("[%s s%s DONE] HF=%d invalid=%d best=%.4f -> %s"
              % (self.arm, self.seed, self.n_hf, self.n_invalid, self.best, self.out))
