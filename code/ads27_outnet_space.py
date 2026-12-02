# -*- coding: utf-8 -*-
"""The optimization contract for the WHOLE output-network OMN (Agent_lay base PA).

22 design variables:
  7 CSTL segments x (W_mm, a1, b1)  = 21
  TL17 feed length LP1_mm           =  1    (TL17 width locked at WP1)
Everything else (bias/bend block, TL34 output stub, ports) is fixed.

Objective (locked, scored identically at LF and HF in ads27_eval):
  gate  : over 1.2-3.6 GHz, min Pout >= 40 dBm AND min DE >= 60%
  maximize: relative bandwidth 2(FH-FL)/(FH+FL) of the Pout>=40 & DE>=60 band
  + minimize in-band gain flatness (peak-to-peak)

Both fidelities drive the generator in ads27_gen_outnet (HF->EM, LF->ideal MLIN).
"""
import math

# nominal segment widths (mm). NOW the agent_out3 strong-base values (EFJ2 good design,
# read from agent_out3:layout bboxes) -- the optimization centers on this ~0.96 design.
# (old agent_out_test base was 5.3/3.1/4.1/2.8/1.6/1.1/1.0)
W_NOM = {"TL22": 3.9, "TL39": 3.1, "TL37": 2.8, "TL36": 2.2,
         "TL35": 1.4, "TL38": 1.4, "TL40": 1.3}
CSTL_SEGS = list(W_NOM.keys())          # the 7 optimized CSTL segments (W,a1,b1)
LP1_NOM_MM = 10.9                        # TL17 nominal length (fixed; LP1 not a DOF on this base)

# the 3 shunt OPEN stubs also get a LENGTH DOF (top fixed at the junction, open bottom
# extends). +-60% range. nominal lengths (mm) from agent_out3 bboxes.
STUB_SEGS = ["TL35", "TL38", "TL40"]
L_NOM = {"TL35": 6.30, "TL38": 6.70, "TL40": 2.20}
L_REL_LO, L_REL_HI = 0.40, 1.60          # +-60% of nominal stub length

# amplitude bounds (user-locked 2026-11-16): bigger undulation than the first draft
A1_LO, A1_HI = -0.30, 0.30
B1_LO, B1_HI = -0.20, 0.20
# per-segment width range: relative band around nominal, clamped to fab limits
W_REL_LO, W_REL_HI = 0.60, 1.50          # 60%..150% of nominal
W_ABS_LO, W_ABS_HI = 0.40, 8.00          # mm, hard microstrip/substrate limits
LP1_LO, LP1_HI = 8.0, 16.0               # mm

MIN_HALF_WIDTH_MM = 0.10                 # CSTL pinch floor (reject below this)

def _w_bounds(seg):
    lo = max(W_ABS_LO, W_REL_LO * W_NOM[seg])
    hi = min(W_ABS_HI, W_REL_HI * W_NOM[seg])
    return lo, hi

def search_space():
    """Flat dict {var_name: (lo, hi)} for the optimizer. var names:
    <seg>_W, <seg>_a1, <seg>_b1 for each CSTL seg, plus LP1."""
    sp = {}
    for s in CSTL_SEGS:
        lo, hi = _w_bounds(s)
        sp["%s_W" % s] = (lo, hi)
        sp["%s_a1" % s] = (A1_LO, A1_HI)
        sp["%s_b1" % s] = (B1_LO, B1_HI)
    for s in STUB_SEGS:                      # + 3 shunt-stub lengths -> 24-dim
        sp["%s_L" % s] = (L_REL_LO * L_NOM[s], L_REL_HI * L_NOM[s])
    return sp

def nominal():
    """The nominal (agent_out3 good-design) point as a flat var dict -- optimizer center."""
    x = {}
    for s in CSTL_SEGS:
        x["%s_W" % s] = W_NOM[s]; x["%s_a1" % s] = 0.0; x["%s_b1" % s] = 0.0
    for s in STUB_SEGS:
        x["%s_L" % s] = L_NOM[s]
    return x

def to_generator_params(x):
    """Flat var dict -> generator params. Main segs -> (W,a1,b1); shunt stubs with a
    length DOF -> (W,a1,b1,L_mm)."""
    p = {}
    for s in CSTL_SEGS:
        t = (x["%s_W" % s], x["%s_a1" % s], x["%s_b1" % s])
        if ("%s_L" % s) in x:
            t = t + (x["%s_L" % s],)
        p[s] = t
    return p

def _hw(t, W, a1, b1):
    return (W / 2.0) * (1.0 + a1 * math.sin(math.pi * t) + b1 * (1 - math.cos(2 * math.pi * t)))

def geometry_valid(x, npts=101):
    """Cheap pre-sim check: every CSTL seg's half-width stays above the floor."""
    worst = 1e9; bad = None
    for s in CSTL_SEGS:
        W = x["%s_W" % s]; a1 = x["%s_a1" % s]; b1 = x["%s_b1" % s]
        mn = min(_hw(i / (npts - 1.0), W, a1, b1) for i in range(npts))
        if mn < worst:
            worst = mn; bad = s
    return worst > MIN_HALF_WIDTH_MM, worst, bad

if __name__ == "__main__":
    sp = search_space()
    print("dims =", len(sp))
    for k, v in sp.items():
        print("  %-10s [%.3f, %.3f]" % (k, v[0], v[1]))
    ok, mn, bad = geometry_valid(nominal())
    print("nominal geometry_valid=%s (min half-width=%.3f mm, tightest=%s)" % (ok, mn, bad))