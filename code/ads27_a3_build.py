# -*- coding: utf-8 -*-
"""Build agent_out3 (16-port strong base) EM for a param point; transplant the solved
EM into agent_out3's em%Model so Agent_lay's HB reads it. agent_out3 is SIO-based
(matches our EM) and lowercase (no %-encode hang), 2027-EM'd to ~0.96.

a3_gen (compute cell): gen GDS (ads27_gen_a3) -> import -> place 16 ports (snapped,
x/y march per angle) -> clone agent_out3 emSetup -> single-thread EM -> copy
proj.sio/.sam into agent_out3/em%Model as data.000.* (remove stale .smo). Then
Agent_lay HB.

Usage: python ads27_a3_build.py [--params '{...}'] [--cid a3_gen] [--no-transplant]
"""
import os, json, shutil, subprocess, argparse
import ads27_emsetup_clone as emclone, ads27_em
from ads27_outnet_build import import_gds, place_ports_fixed, _enc

WS = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "F_wrk_agent"))
LIB = "F_lib"
TEMPLATE = "agent_out3"          # SIO, lowercase, in Agent_lay; EM template + transplant target
HERE = os.path.dirname(os.path.abspath(__file__))
SYS_PY = os.environ.get("SYS_PY", "python")

# 16 ports: name, x, y, angle (mil, agent_out3 frame; emStateFile order P1..P16)
PORTS = [("P1", 0.0, 0.0, 180.0), ("P2", 118.1, 0.0, 180.0), ("P3", 78.7, 0.0, 0.0),
         ("P4", 716.5, 0.0, 0.0), ("P5", 755.9, 0.0, 180.0), ("P6", 1025.6, 202.8, 90.0),
         ("P7", 1025.6, 242.1, -90.0), ("P8", 913.4, 712.6, 180.0), ("P9", 887.8, 820.9, 180.0),
         ("P10", 1261.8, 0.0, 180.0), ("P11", 1065.0, 0.0, 0.0), ("P12", 1604.3, 529.5, 0.0),
         ("P13", 1663.4, 631.9, 0.0), ("P14", 2584.6, 0.0, 0.0), ("P15", 2624.0, 0.0, 180.0),
         ("P16", 2683.1, 0.0, 0.0)]

def gen_gds(params, cid, out_gds):
    r = subprocess.run([SYS_PY, os.path.join(HERE, "ads27_gen_a3.py"),
                        "--out", out_gds, "--cell", cid, "--params", json.dumps(params)])
    if r.returncode != 0 or not os.path.isfile(out_gds):
        raise RuntimeError("a3 GDS generation failed for %s" % cid)

MARGIN = 1.0   # mil inside the edge for snapped ports (1.0 validated: EM OK + nominal 0.99)

def snap_ports(gds, margin=None):
    if margin is None:
        margin = MARGIN
    ports = [[nm, x, y, ang] for nm, x, y, ang in PORTS]
    r = subprocess.run([SYS_PY, os.path.join(HERE, "ads27_snap_ports.py"),
                        "--gds", gds, "--ports", json.dumps(ports), "--margin", str(margin)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("snap failed: %s" % r.stderr[-500:])
    return [tuple(c) for c in json.loads(r.stdout.strip().splitlines()[-1])]

def transplant(ws, lib, src_cell, dst_cell, simdir):
    """Copy EM result into dst (agent_out3) em%Model as data.000.sio/.sam (both already
    SIO -> no format conversion), remove stale compiled .smo so HB recompiles."""
    dstd = os.path.join(ws, lib, _enc(dst_cell), "em%Model")
    shutil.copy2(os.path.join(simdir, "proj.sio"), os.path.join(dstd, "data.000.sio"))
    shutil.copy2(os.path.join(simdir, "proj.sam"), os.path.join(dstd, "data.000.sam"))
    smo = os.path.join(dstd, "data.000.smo")
    if os.path.isfile(smo):
        os.remove(smo)
    print("[transplant] %s -> %s em%%Model (data.000.sio)" % (src_cell, dst_cell))

def build(params, cid, ws, lib, view="emSetup", do_transplant=True):
    out_gds = os.path.join(HERE, cid + ".gds")
    print("[1/5] generate a3 GDS"); gen_gds(params, cid, out_gds)
    print("[2/5] import -> %s:layout" % cid); import_gds(ws, lib, out_gds)
    print("[3/5] snap + place 16 ports")
    coords = snap_ports(out_gds); place_ports_fixed(ws, lib, cid, coords)
    print("[4/5] clone emSetup from '%s'" % TEMPLATE)
    coords_uu = [(x, y) for _, x, y, _ in coords]
    emclone.clone_emsetup(ws, lib, TEMPLATE, cid, view, port_coords_uu=coords_uu, uu_to_m=25.4e-6)
    print("[5/5] headless EM (single-thread)")
    simdir = os.path.join(ws, "simulation", lib, cid, "layout", "emSetup_MoM")
    if os.path.isdir(simdir):
        shutil.rmtree(simdir, ignore_errors=True)
    ads27_em.generate_proj(ws, lib, cid, view, simdir)
    ads27_em.solve(simdir, ws, cid)
    if do_transplant:
        transplant(ws, lib, cid, TEMPLATE, simdir)
    print("A3 BUILD DONE: %s" % cid)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--params", default=None); p.add_argument("--cid", default="a3_gen")
    p.add_argument("--no-transplant", action="store_true")
    p.add_argument("--margin", type=float, default=None, help="mil inside edge for snapped ports")
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    a = p.parse_args()
    if a.margin is not None:
        globals()["MARGIN"] = a.margin
    ads27_em.WS = a.ws; ads27_em.LIB = a.lib
    params = json.loads(a.params) if a.params else {}
    build(params, a.cid, a.ws, a.lib, do_transplant=not a.no_transplant)
    print("ALL DONE (cid=%s, transplant=%s)" % (a.cid, not a.no_transplant))

if __name__ == "__main__":
    main()
