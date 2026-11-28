# -*- coding: utf-8 -*-
"""22-param whole-output-network evaluator for the optimizer arms (Arm2 BO / Arm3 LLM).

hf_eval(x) -> objective dict, where x is the 22-var flat dict from ads27_outnet_space:
  geometry_valid pre-check -> generate GDS -> agent_out_gen EM (corrected ports)
  -> transplant em%Model into agent_out_real -> Agent_lay whole-PA HB -> PA metrics
  -> compute_objective (gate 1.2-3.6GHz Pout>=40 & DE>=60 ; maximize rel-bandwidth of
     the Pout>=40 & DE>=60 band ; minimize in-band gain flatness).

Validated nominal reference: rel_bw=1.385, works 0.6-3.5GHz (~= real 1.47). One HF
eval = one ~2-min EM + HB. Serial (reuses the agent_out_gen compute cell).

SCORE (optimizer maximizes): rel_bw - LAMBDA_FLAT*flatness_dB + (GATE_BONUS if gate).
Raw metrics are returned too so an arm can do constrained / multi-objective instead.
"""
import os, glob, argparse, json
import ads27_outnet_space as sp
import ads27_a3_build as bld          # agent_out3 strong base (16-port, SIO, ~0.96 nominal)
import ads27_circuit_sim as cs
import ads27_eval as ev   # reuse compute_objective + _read_metrics_csv

WS = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "F_wrk_agent"))
LIB = "F_lib"
SCH = "Agent_lay"                 # whole-PA testbench (output net = agent_out3)
COMPUTE_CID = "a3_gen"            # lowercase EM compute cell; build transplants into agent_out3

FLAT_MAX = 2.5                   # dB: flatness at/below this is fully acceptable (no penalty)
FLAT_PENALTY = 1.0               # score penalty per dB of flatness ABOVE FLAT_MAX
NOBAND_PENALTY = 1.0             # fixed penalty when there is NO qualifying band

def score_of(obj):
    """Objective (user-locked 2026-11-17): MAXIMIZE relative bandwidth (want >1.05);
    gain flatness is a constraint -- fine up to FLAT_MAX=2.5 dB (no penalty), penalized
    FLAT_PENALTY per dB only when it exceeds 2.5. A point with no continuous qualifying
    band (Pout>=40 & DE>=60) gets a fixed -1."""
    rb = obj.get("objective_rel_bw", 0.0)
    if obj.get("n_qual", 0) <= 0:
        return rb - NOBAND_PENALTY
    flat = obj.get("gain_flatness_dB", 0.0)
    return rb - FLAT_PENALTY * max(0.0, flat - FLAT_MAX)

def hf_eval(x, cid=COMPUTE_CID, ws=WS, lib=LIB, sch=SCH, tag=None):
    """x: 22-var flat dict (ads27_outnet_space). Returns objective dict + 'score'.
    Invalid geometry -> returned with score=-1e9 and no simulation spent."""
    ok, mn, bad = sp.geometry_valid(x)
    if not ok:
        return {"valid": False, "min_half_width_mm": mn, "tightest_seg": bad,
                "score": -1e9, "objective_rel_bw": 0.0, "gain_flatness_dB": 999.0,
                "gate_pass": False}
    params = sp.to_generator_params(x)   # includes TL17 key; the a3 generator ignores it
    # build EM on a3_gen (16 ports, edge-snapped) + transplant into agent_out3's emModel,
    # which Agent_lay's HB reads.
    bld.build(params, cid, ws, lib)
    # whole-PA HB + PA metrics + objective
    cs.run_hb(ws, lib, sch)
    dspath = max(glob.glob(os.path.join(ws, "data", "*.ds")), key=os.path.getmtime)
    csvp = cs.extract_metrics(dspath, ws, (tag or cid) + "_hf")
    obj = ev.compute_objective(ev._read_metrics_csv(csvp))
    obj["valid"] = True
    obj["min_half_width_mm"] = mn
    obj["score"] = score_of(obj)
    obj["fidelity"] = "HF"
    return obj

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--x", default=None, help="22-var JSON; default = nominal")
    p.add_argument("--tag", default="nom")
    a = p.parse_args()
    x = json.loads(a.x) if a.x else sp.nominal()
    obj = hf_eval(x, tag=a.tag)
    print("\n=== HF OBJECTIVE (%s) ===" % a.tag)
    for k in ["valid", "gate_pass", "objective_rel_bw", "gain_flatness_dB",
              "band_lo_GHz", "band_hi_GHz", "n_qual", "score"]:
        if k in obj:
            print("  %-18s %s" % (k, obj[k]))
    # machine-parseable line for the optimizer driver (subprocess captures this)
    print("RESULT_JSON: " + json.dumps({k: (bool(v) if isinstance(v, bool) else v)
                                         for k, v in obj.items()}))

if __name__ == "__main__":
    main()
