# -*- coding: utf-8 -*-
"""Shared evaluator interface for the optimizer arms (Arm2 BO / Arm3 LLM).

eval(params) -> objective + metrics, at LF (cheap, ideal MLIN) or HF (EM).
Both fidelities score the SAME objective on the SAME base PA (Agent_c):

  per-frequency: Pout(f) dBm, DE(f) %, Gain(f) dB  (from the Agent_c HB)
  qualifying band = { f : Pout(f) >= POUT_MIN  AND  DE(f) >= DE_MIN }
  OBJECTIVE  = relative bandwidth of that band  (maximize)   + gain flatness
  GATE       = (min Pout over sweep >= POUT_MIN) AND (min DE over sweep >= DE_MIN)

params = {length_mm, width_mm, a_1, b_1, a_2, b_2}  (6 CSTL params)

NOTE: thresholds below are the locked design targets (user: Pout>=40 dBm,
DE>=60%). Bounds for the 6 params are set by the optimizer, TBD.
"""
import os, csv, argparse, re

def _safe_cid(cid):
    """ADS/OpenAccess %-encodes uppercase letters in cell names, which hangs the
    headless EM-generate step. Force lowercase + safe chars for generated cells."""
    return re.sub(r"[^a-z0-9_]", "_", str(cid).lower())

POUT_MIN = 40.0    # dBm
DE_MIN   = 60.0    # %
TARGET_LO, TARGET_HI = 1.2, 3.6   # GHz -- the design/target band the gate checks
                                   # (HB sweeps wider, 0.5-4 GHz, to measure the
                                   #  actual qualifying bandwidth beyond the target)

# Optimizer search space (default; covers the 13-candidate DOE + headroom).
# Tighten/widen after a few runs by seeing which bounds the optimizer pushes.
SEARCH_SPACE = {
    "length_mm": (5.5, 7.5),
    "width_mm":  (2.0, 3.2),
    "a_1": (-0.15, 0.15),
    "b_1": (-0.10, 0.10),
    "a_2": (-0.12, 0.12),
    "b_2": (-0.08, 0.08),
}
MIN_HALF_WIDTH_MM = 0.10   # geometry floor: reject profiles that pinch below this

def geometry_valid(params, npts=101):
    """Cheap pre-check before spending a sim: the CSTL half-width must stay above
    a floor across the line (these default bounds keep it positive, but guard)."""
    import ads27_gen_geometry as gg
    L = params["length_mm"]; W = params["width_mm"]
    a1, b1, a2, b2 = params["a_1"], params["b_1"], params["a_2"], params["b_2"]
    mn = min(gg.half_width(i / (npts - 1.0), W, a1, b1, a2, b2) for i in range(npts))
    return mn > MIN_HALF_WIDTH_MM, mn

def compute_objective(rows):
    """rows: list of dict with keys RFfreq_GHz, Pout_dBm, DE_pct, Gain_dB
    (single Pin assumed; if multiple, pass one Pin's rows). Returns dict."""
    rows = sorted(rows, key=lambda r: r["RFfreq_GHz"])
    def ok(r):
        return r["Pout_dBm"] >= POUT_MIN and r["DE_pct"] >= DE_MIN
    # The qualifying band must be CONTINUOUS: Pout>=40 AND DE>=60 at EVERY swept point
    # across it (no -999 / sub-spec gap in the middle). Split the sweep into maximal
    # runs of consecutive qualifying points; the band is the run with the largest
    # relative bandwidth. (A non-qualifying point breaks the run.)
    runs = []; cur = []
    for r in rows:
        if ok(r):
            cur.append(r)
        else:
            if cur: runs.append(cur); cur = []
    if cur: runs.append(cur)
    def run_relbw(run):
        f_lo = run[0]["RFfreq_GHz"]; f_hi = run[-1]["RFfreq_GHz"]
        fc = 0.5 * (f_lo + f_hi)
        return (f_hi - f_lo) / fc if fc > 0 else 0.0
    best_run = max(runs, key=run_relbw) if runs else []
    if best_run:
        f_lo = best_run[0]["RFfreq_GHz"]; f_hi = best_run[-1]["RFfreq_GHz"]
        rel_bw = run_relbw(best_run)
        gains = [r["Gain_dB"] for r in best_run]
        flatness = max(gains) - min(gains)    # peak-to-peak gain ripple, in-band only
        n_qual = len(best_run)
    else:
        f_lo = f_hi = 0.0; rel_bw = 0.0; n_qual = 0
        gains = [r["Gain_dB"] for r in rows]
        flatness = (max(gains) - min(gains)) if gains else 999.0
    # GATE (informational only; user dropped the hard gate): does the continuous band
    # cover the old target 1.2-3.6 GHz?
    gate = bool(best_run) and (f_lo <= TARGET_LO + 1e-9) and (f_hi >= TARGET_HI - 1e-9)
    return {"objective_rel_bw": rel_bw, "gain_flatness_dB": flatness,
            "gate_pass": gate, "band_lo_GHz": f_lo, "band_hi_GHz": f_hi,
            "n_qual": n_qual, "n_freq": len(rows), "n_runs": len(runs)}

def _read_metrics_csv(path):
    rows = []
    with open(path) as f:
        for d in csv.DictReader(f):
            rows.append({"RFfreq_GHz": float(d["RFfreq_GHz"]),
                         "Pin_dBm": float(d["Pin_dBm"]),
                         "Pout_dBm": float(d["Pout_dBm"]),
                         "DE_pct": float(d["DE_pct"]),
                         "Gain_dB": float(d["Gain_dB"])})
    # if multiple Pin, keep the highest (closest to saturation)
    if rows:
        pins = sorted(set(r["Pin_dBm"] for r in rows))
        if len(pins) > 1:
            rows = [r for r in rows if r["Pin_dBm"] == pins[-1]]
    return rows

WS  = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "F_wrk_agent"))
LIB = "F_lib"
SCH = "Agent_c"
TEMPLATE = "tl37_smoke_001"
HERE = os.path.dirname(os.path.abspath(__file__))
ADS_DIR = os.environ.get("HPEESOF_DIR", r"D:\Program Files\Keysight\ADS2027")
ADS_PY  = os.path.join(ADS_DIR, "tools", "python", "python.exe")   # has keysight.ads
SYS_PY  = os.environ.get("SYS_PY", "python")  # must point to an interpreter with gdstk

def lf_eval(params, cid, nseg=12, ws=WS, lib=LIB, sch=SCH):
    """LF: params -> geometry -> stepped-MLIN OMN_LF in Agent_c -> HB -> objective.
    In-process (reuses ads27_circuit_lf / ads27_circuit_sim)."""
    import ads27_gen_geometry as gg
    import ads27_circuit_lf as lf
    import ads27_circuit_sim as cs
    cs.WS = ws; cs.LIB = lib
    cid = _safe_cid(cid)
    gj = gg.generate_geometry(params, cid)
    segs, L = lf.profile_segments(gj, nseg)
    lf.build_omn_lf_cell(ws, lib, segs)
    cs.set_omn(ws, lib, sch, lf.LF_CELL, subview="schematic")
    dspath = cs.run_hb(ws, lib, sch)
    csvp = cs.extract_metrics(dspath, ws, cid + "_LF")
    obj = compute_objective(_read_metrics_csv(csvp))
    obj["fidelity"] = "LF"; obj["cid"] = cid
    return obj

def _write_gds(geom_json, gds_path):
    """geometry JSON polygon -> single-layer GDS (gdstk), like build_gds.py."""
    import json, gdstk
    d = json.load(open(geom_json, encoding="utf-8"))
    top = d["polygon"]["top_edge_xy_mm"]; bot = d["polygon"]["bottom_edge_xy_mm"]
    pts = [(x, y) for x, y in top] + [(x, y) for x, y in reversed(bot)]  # closed ring, mm
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    c = lib.new_cell(d["candidate_id"])
    c.add(gdstk.Polygon([(x * 1000.0, y * 1000.0) for x, y in pts], layer=1, datatype=0))  # mm->um
    lib.write_gds(gds_path, max_points=0)

def hf_eval(params, cid, ws=WS, lib=LIB, sch=SCH, template=TEMPLATE):
    """HF: params -> geometry -> GDS -> import/ports/emSetup/EM/emModel/symbol
    (ads27_flow) -> emModel OMN in Agent_c -> HB -> objective. Via subprocess
    (each step gets its own ADS session)."""
    import subprocess, ads27_gen_geometry as gg, ads27_em
    env = ads27_em.ads_env()
    cid = _safe_cid(cid)
    gj = gg.generate_geometry(params, cid)
    gpath = os.path.join(os.path.dirname(gj), cid + ".gds")
    # 1) geometry JSON -> GDS  (gdstk lives in the system python, not ADS python)
    r = subprocess.run([SYS_PY, "-c",
                        "import sys; sys.path.insert(0, r'%s'); "
                        "import ads27_eval as e; e._write_gds(r'%s', r'%s')" % (HERE, gj, gpath)])
    if r.returncode != 0 or not os.path.isfile(gpath):
        raise RuntimeError("GDS write failed for %s" % cid)
    # 2) GDS -> layout/ports/emSetup/EM/emModel/symbol  (ADS python)
    r = subprocess.run([ADS_PY, os.path.join(HERE, "ads27_flow.py"), cid,
                        "--gds", gpath, "--template", template, "--ws", ws, "--lib", lib], env=env)
    if r.returncode != 0:
        raise RuntimeError("ads27_flow failed for %s" % cid)
    # 3) emModel OMN into Agent_c + whole-circuit HB + metrics  (ADS python)
    r = subprocess.run([ADS_PY, os.path.join(HERE, "ads27_circuit_sim.py"), cid,
                        "--ws", ws, "--lib", lib, "--sch", sch], env=env)
    if r.returncode != 0:
        raise RuntimeError("ads27_circuit_sim failed for %s" % cid)
    csvp = os.path.join(ws, "data", cid + "_circuit_pa.csv")
    obj = compute_objective(_read_metrics_csv(csvp))
    obj["fidelity"] = "HF"; obj["cid"] = cid
    return obj

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fidelity", choices=["lf", "hf"], default="lf")
    p.add_argument("--cid", default="opt_test")
    p.add_argument("--length", type=float, required=True); p.add_argument("--width", type=float, required=True)
    p.add_argument("--a1", type=float, default=0.0); p.add_argument("--b1", type=float, default=0.0)
    p.add_argument("--a2", type=float, default=0.0); p.add_argument("--b2", type=float, default=0.0)
    p.add_argument("--nseg", type=int, default=12)
    a = p.parse_args()
    params = {"length_mm": a.length, "width_mm": a.width,
              "a_1": a.a1, "b_1": a.b1, "a_2": a.a2, "b_2": a.b2}
    obj = (lf_eval(params, a.cid, a.nseg) if a.fidelity == "lf"
           else hf_eval(params, a.cid))
    print("\n=== OBJECTIVE (%s) ===" % obj["fidelity"])
    for k, v in obj.items():
        print("  %-18s %s" % (k, v))

if __name__ == "__main__":
    main()

