# -*- coding: utf-8 -*-
"""Snap port coords to the ACTUAL conductor edge of a generated GDS (system python,
gdstk). The hardcoded port coords (from the original cell) can miss the generated
copper edge by a fraction of a mil, and a bare point off/at the knife-edge makes
Momentum report "pin not fully connected". For each port we march from its nominal
coord toward the copper (the direction opposite its outward angle) until inside the
conductor, then sit MARGIN mil inside the edge -- an edge port that reliably binds.

CLI: python ads27_snap_ports.py --gds f.gds --ports '[[name,x,y,ang,dir],...]'
     --margin 0.5   -> prints JSON [[name,x_snapped,y,ang],...]
dir = +1 march +x (copper to +x), -1 march -x.
"""
import json, argparse, gdstk

def _march_vec(ang):
    """outward angle -> march direction toward copper (opposite of outward)."""
    a = round(ang) % 360
    if a == 0:    return (-1.0, 0.0)   # outward +x -> copper -x
    if a == 180:  return (1.0, 0.0)    # outward -x -> copper +x
    if a == 90:   return (0.0, -1.0)   # outward +y -> copper -y
    if a == 270:  return (0.0, 1.0)    # outward -y (-90) -> copper +y
    return (-1.0, 0.0)

def snap(gds, ports, margin=0.0, step=0.1, reach=40.0):
    lib = gdstk.read_gds(gds)
    pols = lib.top_level()[0].get_polygons()
    out = []
    for p in ports:
        name, x, y, ang = p[0], p[1], p[2], p[3]
        # march direction: explicit (mdx,mdy) if given, else derived from the angle
        mdx, mdy = (p[4], p[5]) if len(p) >= 6 else _march_vec(ang)
        hit = None; k = 0.0
        while k <= reach:
            xt, yt = x + mdx * k, y + mdy * k
            if gdstk.inside([(xt, yt)], pols)[0]:
                hit = (xt, yt); break
            k += step
        if hit is None:
            out.append([name, round(x, 4), round(y, 4), ang]); continue
        xs, ys = hit[0] + mdx * margin, hit[1] + mdy * margin
        if not gdstk.inside([(xs, ys)], pols)[0]:
            xs, ys = hit
        out.append([name, round(xs, 4), round(ys, 4), ang])
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gds", required=True)
    ap.add_argument("--ports", required=True)
    ap.add_argument("--margin", type=float, default=0.5)
    a = ap.parse_args()
    print(json.dumps(snap(a.gds, json.loads(a.ports), a.margin)))

if __name__ == "__main__":
    main()
