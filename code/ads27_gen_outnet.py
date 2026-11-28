# -*- coding: utf-8 -*-
"""params -> whole OUTPUT-network GDS (Agent_out_test), rebuilt in Python.

7 MAIN segments drawn with a 1-harmonic CSTL half-width profile fitted to each
segment's bbox centerline:  hw(t)=W/2*[1+a1*sin(pi t)+b1*(1-cos(2pi t))].
Junctions (Cros1/Tee13/Tee15) are NOT fixed blocks: each is built from per-arm
rectangles whose width = the connected segment's CURRENT width, so the junctions
track the segments (no steps when a segment widens/CSTL-bulges).
TL17 is a fixed-width (WP1) uniform feed whose length LP1 is a DOF; the bias/bend
block (Tee14+TL30+Curve2+TL29, real pcell geometry) is read verbatim from
out_bias.gds and translated to meet TL17's top (shifts with LP1). TL34 is the
fixed output open stub. Union -> one net.
Zero-equivalent: all a1=b1=0 W=nominal, LP1=nominal -> reproduces the layout.
Units: MIL. Run with SYSTEM python (gdstk). W params in mm, LP1 in mm.

CLI:  python ads27_gen_outnet.py --out <gds>
        [--params '{"TL22":[W,a1,b1],...,"TL17":[LP1_mm]}']
"""
import os, json, math, argparse

MIL = 1.0 / 0.0254
MAIN = {   # 7 optimized CSTL segments: name -> bbox (x1,y1,x2,y2) MIL
    "TL22": (-1421.3, -104.3, -1118.1, 104.3),
    "TL39": (-1055.1,  -61.0,  -913.4,  61.0),
    "TL37": ( -870.1,  -80.7,  -669.3,  80.7),
    "TL36": ( -629.9,  -55.1,   -98.4,  55.1),
    "TL35": (-1118.1, -313.0, -1055.1,-104.3),
    "TL38": ( -913.4, -387.8,  -870.1, -80.7),
    "TL40": ( -669.3, -167.3,  -629.9, -80.7),
}
# junctions: centre(mil) + arms [(seg, (dx,dy), reach_mil)]; arm width = seg current width
# (TL17 is not a CSTL seg: its arm width is fixed WP1 -- handled in generate())
JARMS = {
    "Cros1": ((-1086.6, 0.0), [("TL22",(-1,0),47),("TL39",(1,0),47),("TL17",(0,1),120),("TL35",(0,-1),120)]),
    "Tee13": ((-891.75,0.0), [("TL39",(-1,0),37),("TL37",(1,0),37),("TL38",(0,-1),96)]),
    "Tee15": ((-649.6, 0.0), [("TL37",(-1,0),35),("TL36",(1,0),35),("TL40",(0,-1),96)]),
}
FIXED_RECTS = {"TL34": (-59.1, -31.5, 0.0, 31.5)}   # output open stub (not optimized)

# TL17: fixed-width (WP1) uniform feed to the bias block; only LP1 (length) is a DOF.
WP1_MIL   = 63.0          # TL17 width, LOCKED (= 1.6 mm, Agent_c2)
TL17_XC   = -1086.6       # TL17 centre x
TL17_Y0   = 104.3         # TL17 bottom (meets Cros1 up-arm)
LP1_NOM_MM = 11.5         # TL17 nominal length (= 452.8 mil, Agent_c2)
# bias/bend block (Tee14+TL30+Curve2+TL29) taken verbatim from this real-pcell GDS;
# its local frame: x starts at 0, y already global. Placed at (BIAS_DX, dy=LP1 delta).
BIAS_GDS = os.environ.get(
    "BIAS_GDS",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "out_bias.gds"),
)
BIAS_DX   = -1118.1       # local x=0 -> global x of Tee14 left edge
BIAS_Y_IN = 557.1         # block's TL17-side edge (nominal); shifts with LP1

def hw(t, W, a1, b1):
    return (W / 2.0) * (1.0 + a1 * math.sin(math.pi * t) + b1 * (1 - math.cos(2 * math.pi * t)))

def cstl_poly(bb, W_mil, a1, b1, n=60):
    x1, y1, x2, y2 = bb
    horiz = (x2 - x1) >= (y2 - y1)
    top, bot = [], []
    if horiz:
        yc = 0.5 * (y1 + y2)
        for i in range(n + 1):
            t = i / float(n); x = x1 + t * (x2 - x1); h = hw(t, W_mil, a1, b1)
            top.append((x, yc + h)); bot.append((x, yc - h))
    else:
        xc = 0.5 * (x1 + x2)
        for i in range(n + 1):
            t = i / float(n); y = y1 + t * (y2 - y1); h = hw(t, W_mil, a1, b1)
            top.append((xc + h, y)); bot.append((xc - h, y))
    return top + bot[::-1]

def _rect(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

def _arm_rect(cx, cy, dx, dy, reach, w):
    """arm from junction centre outward along (dx,dy) for `reach`, width w (perp)."""
    if dx != 0:
        xa, xb = sorted([cx, cx + dx * reach])
        return _rect(xa, cy - w / 2.0, xb, cy + w / 2.0)
    ya, yb = sorted([cy, cy + dy * reach])
    return _rect(cx - w / 2.0, ya, cx + w / 2.0, yb)

def generate(params, out_gds, cell="Agent_out_gen"):
    """params = {segname: (W_mm, a1, b1)} for any subset of MAIN; missing -> nominal
    (W = bbox short side, a1=b1=0). Returns (minx,miny,maxx,maxy,area_mil2,npolys)."""
    import gdstk
    params = params or {}
    # current width (mil) of each MAIN segment (param override, else nominal bbox)
    Wmil = {}
    for nm, bb in MAIN.items():
        nomW = min(bb[2] - bb[0], bb[3] - bb[1])
        Wmil[nm] = params[nm][0] * MIL if nm in params else nomW
    polys = []
    # 8 MAIN segments as CSTL polygons
    for nm, bb in MAIN.items():
        if nm in params:
            W = params[nm][0] * MIL; a1 = params[nm][1]; b1 = params[nm][2]
        else:
            W = min(bb[2] - bb[0], bb[3] - bb[1]); a1 = b1 = 0.0
        polys.append(gdstk.Polygon(cstl_poly(bb, W, a1, b1)))
    # TL17: uniform feed, fixed width WP1, length LP1 (DOF). LP1 shifts bias block up.
    lp1_mm = params["TL17"][0] if "TL17" in params else LP1_NOM_MM
    tl17_top = TL17_Y0 + lp1_mm * MIL
    polys.append(gdstk.Polygon(_rect(TL17_XC - WP1_MIL / 2.0, TL17_Y0,
                                     TL17_XC + WP1_MIL / 2.0, tl17_top)))
    # junctions: per-arm rectangles at the CURRENT connected segment width -> track widths
    # (TL17 arm uses the locked WP1 and must reach the LP1-shifted TL17 bottom)
    for jn, (ctr, arms) in JARMS.items():
        cx, cy = ctr
        for seg, (dx, dy), reach in arms:
            w = WP1_MIL if seg == "TL17" else Wmil.get(seg, 63.0)
            polys.append(gdstk.Polygon(_arm_rect(cx, cy, dx, dy, reach, w)))
    # fixed output stub
    for nm, (x1, y1, x2, y2) in FIXED_RECTS.items():
        polys.append(gdstk.Polygon(_rect(x1, y1, x2, y2)))
    # bias/bend block: real pcell geometry, translated (BIAS_DX, dy) to connect to TL17 top
    dy = tl17_top - BIAS_Y_IN
    if not os.path.isfile(BIAS_GDS):
        raise RuntimeError(
            "BIAS_GDS not found. Set the BIAS_GDS environment variable to the "
            "author-provided out_bias.gds file."
        )
    blib = gdstk.read_gds(BIAS_GDS)
    bflat = blib.top_level()[0].copy("_bias").flatten()
    for p in bflat.polygons:
        polys.append(gdstk.Polygon([(x + BIAS_DX, y + dy) for x, y in p.points], layer=1, datatype=0))
    merged = gdstk.boolean(polys, [], "or", layer=1, datatype=0)
    lib = gdstk.Library(unit=2.54e-5, precision=2.54e-8)   # 1 db-unit = 1 mil
    c = lib.new_cell(cell)
    for p in merged:
        c.add(p)
    lib.write_gds(out_gds, max_points=0)
    (minx, miny), (maxx, maxy) = c.bounding_box()
    area = sum(p.area() for p in merged)
    return (minx, miny, maxx, maxy, area, len(merged))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cell", default="Agent_out_gen")
    ap.add_argument("--params", default="{}", help='JSON {"TL22":[W_mm,a1,b1],...}')
    a = ap.parse_args()
    params = json.loads(a.params)
    r = generate(params, a.out, a.cell)
    print("wrote %s  cell=%s" % (a.out, a.cell))
    print("bbox mil: x %.1f..%.1f  y %.1f..%.1f  area=%.1f mil^2  npolys=%d"
          % (r[0], r[2], r[1], r[3], r[4], r[5]))

if __name__ == "__main__":
    main()
