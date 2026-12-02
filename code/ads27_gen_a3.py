# -*- coding: utf-8 -*-
"""params -> agent_out3 whole-network GDS (the strong base, 2027 EM rel_bw~0.96).

agent_out3 = the user's good combined input+output passive network (29 segments,
16 ports), exported authoritative + EM'd in ADS 2027 to ~0.96 (SIO emModel). We
optimize only the 7 output CSTL segments: start from the REAL flattened copper
(a3_base.gds) and, per segment, SUBTRACT its rectangle + ADD a CSTL-modulated poly
of the same bbox. Nominal (a1=b1=0, W=bbox-nominal) == real geometry -> ~0.96.
Everything else (input stage, junctions, bias, 16 ports) stays fixed & real.

Bboxes are in the agent_out3 frame (mil). Units MIL. Run with SYSTEM python.
CLI: python ads27_gen_a3.py --out <gds> [--cell a3_gen] [--params '{"TL22":[W,a1,b1],...}']
"""
import os, json, argparse, gdstk
from ads27_gen_outnet import cstl_poly, _rect, MIL

HERE = os.path.dirname(os.path.abspath(__file__))
BASE_GDS = os.path.join(HERE, "a3_base.gds")

# 7 optimized CSTL segments: name -> bbox (x1,y1,x2,y2) MIL, agent_out3 frame.
# (widths here are the EFJ2 good-design values, != agent_out_test nominal)
MAIN = {
    "TL22": (1261.8, -76.8, 1478.3, 76.8),
    "TL39": (1533.5, -61.0, 1667.3, 61.0),
    "TL37": (1722.4, -55.1, 1962.6, 55.1),
    "TL36": (2013.8, -43.3, 2584.6, 43.3),
    "TL35": (1478.3, -324.8, 1533.5, -76.8),
    "TL38": (1667.3, -324.8, 1722.4, -61.0),
    "TL40": (1962.6, -141.7, 2013.8, -55.1),
}

# shunt OPEN stubs: junction-side (fixed) y = top of the bbox; the open bottom extends
# with the length DOF. (TL35/TL38/TL40 hang DOWN from their junctions.)
STUB_TOP = {"TL35": -76.8, "TL38": -61.0, "TL40": -55.1}

def generate(params, out_gds, cell="a3_gen"):
    params = params or {}
    base = gdstk.read_gds(BASE_GDS).top_level()[0].get_polygons()
    cut, add = [], []
    for nm, bb in MAIN.items():
        nomW = min(bb[2] - bb[0], bb[3] - bb[1])
        if nm in params:
            pr = params[nm]
            W = pr[0] * MIL; a1 = pr[1]; b1 = pr[2]
            if nm in STUB_TOP and len(pr) >= 4:    # variable-length open stub
                top = STUB_TOP[nm]
                drawbb = (bb[0], top - pr[3] * MIL, bb[2], top)
            else:
                drawbb = bb
        else:
            W = nomW; a1 = b1 = 0.0; drawbb = bb
        cut.append(gdstk.Polygon(_rect(*bb)))            # remove the ORIGINAL real segment
        add.append(gdstk.Polygon(cstl_poly(drawbb, W, a1, b1)))   # add (possibly re-lengthened)
    base_minus = gdstk.boolean(base, cut, "not", layer=1, datatype=0)
    merged = gdstk.boolean(base_minus + add, [], "or", layer=1, datatype=0)
    lib = gdstk.Library(unit=2.54e-5, precision=2.54e-8)
    c = lib.new_cell(cell)
    for p in merged:
        c.add(p)
    lib.write_gds(out_gds, max_points=0)
    (minx, miny), (maxx, maxy) = c.bounding_box()
    return (minx, miny, maxx, maxy, sum(p.area() for p in merged), len(merged))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cell", default="a3_gen")
    ap.add_argument("--params", default="{}")
    a = ap.parse_args()
    r = generate(json.loads(a.params), a.out, a.cell)
    print("wrote %s cell=%s" % (a.out, a.cell))
    print("bbox mil: x %.1f..%.1f y %.1f..%.1f area=%.0f npolys=%d"
          % (r[0], r[2], r[1], r[3], r[4], r[5]))

if __name__ == "__main__":
    main()
