# -*- coding: utf-8 -*-
"""Build the detuned ("hard") start point for the poor-initial-design experiment.

Every variable of the expert design is shifted by +-frac of its search range with a
random sign (fixed seed), then clamped. The first candidate whose score lies in
[--lo, --hi] (a real but clearly degraded qualifying band) is written to
hard_start.json and is then shared by every arm via `--start hard`.

  python make_hard_start.py                 # real ADS probe (about 1 min per candidate)
  python make_hard_start.py --dry-run       # synthetic objective
"""
import os, json, random, argparse
import supp_common as C

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fracs", default="0.15,0.10,0.20", help="offset sizes to try, in order")
    ap.add_argument("--seeds", default="2026,2027,2028")
    ap.add_argument("--lo", type=float, default=0.50)
    ap.add_argument("--hi", type=float, default=0.85)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="overwrite an existing hard_start.json")
    a = ap.parse_args()
    out = C.START_FILE if not a.dry_run else os.path.join(C.HERE, "hard_start_dry.json")
    if os.path.isfile(out) and not a.force:
        raise SystemExit("%s exists; use --force to rebuild it" % out)
    tried = []
    for frac in [float(f) for f in a.fracs.split(",")]:
        for seed in [int(s) for s in a.seeds.split(",")]:
            rng = random.Random(seed)
            x = C.clamp({k: C.NOMINAL[k] + rng.choice((-1, 1)) * frac * (hi - lo)
                         for k, lo, hi in zip(C.PARAMS, C.LO, C.HI)})
            ok, mn, seg = C.sp.geometry_valid(x)
            if not ok:
                print("frac=%.2f seed=%d: invalid geometry (%s)" % (frac, seed, seg)); continue
            tag = "hardstart_f%02d_s%d" % (round(frac * 100), seed)
            obj = C.mock_eval(x) if a.dry_run else C.run_hf(x, tag)
            if obj is None:
                print("frac=%.2f seed=%d: simulation failed" % (frac, seed)); continue
            sc = float(obj["score"])
            rec = {"frac": frac, "seed": seed, "score": sc, "band": [obj.get("band_lo_GHz"), obj.get("band_hi_GHz")],
                   "flat": obj.get("gain_flatness_dB"), "n_qual": obj.get("n_qual")}
            tried.append(rec)
            print("frac=%.2f seed=%d: score=%.4f band=%s flat=%s" % (frac, seed, sc, rec["band"], rec["flat"]))
            if a.lo <= sc <= a.hi and obj.get("n_qual", 0) > 0:
                rec["x"] = x; rec["tried"] = tried[:-1]
                rec["rule"] = ("x = expert + sign*frac*(hi-lo) per variable, random signs from "
                               "random.Random(seed), clamped; accepted if %.2f <= J <= %.2f" % (a.lo, a.hi))
                json.dump(rec, open(out, "w"), indent=1)
                print("-> accepted, written to %s" % out)
                return
    raise SystemExit("no candidate in [%.2f, %.2f]; widen --fracs/--seeds" % (a.lo, a.hi))

if __name__ == "__main__":
    main()
