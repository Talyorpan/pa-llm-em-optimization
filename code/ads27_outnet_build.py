# -*- coding: utf-8 -*-
"""Build the whole-output-network EM cell `agent_out_gen` (lowercase -> no %-encode
EM hang), then TRANSPLANT its solved em%Model into Agent_out_test so Agent_lay's
existing X4 instance simulates the new geometry with ZERO schematic edits.

Steps (all headless):
  1) params -> whole-net GDS          (SYS_PY, gdstk; ads27_gen_outnet)
  2) import GDS -> agent_out_gen:layout
  3) place the 6 ports P1..P6 at Agent_out_test's known coords (P2/P3 ride +dy with LP1)
  4) clone Agent_out_test's 6-port emSetup, rewriting the 6 pin coords (P1..P6 order)
  5) headless EM (generate proj + adsMomWrapper) -> em S-params
  6) build agent_out_gen em%Model from the solved results
  7) (--transplant) copy data.000.* into Agent_out_test/em%Model  (keep its structural
     files: same 6 ports, same freq plan -> index stays valid)

Usage:
  python ads27_outnet_build.py [--params '{...}'] [--cid agent_out_gen] [--lp1 11.5]
                               [--transplant] [--ws W --lib L]
"""
import os, sys, json, shutil, subprocess, argparse
from keysight.ads import de
from keysight.ads.de import db_uu
import ads27_emsetup_clone as emclone, ads27_em, ads27_emmodel

WS = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "F_wrk_agent"))
LIB = "F_lib"
TEMPLATE = "agent_out_real"          # user's working 6-port cell (in Agent_lay as X6):
                                     # clone its emSetup, build emModel from it, and
                                     # transplant the new data.000.* into it
HERE = os.path.dirname(os.path.abspath(__file__))
SYS_PY = os.environ.get("SYS_PY", "python")
MIL = 1.0 / 0.0254
LP1_NOM_MM = 11.5

# P1..P6: name, x, y, angle, ride-with-LP1. Coords are nominal edge points (from the
# emStateFile); snap_ports() then snaps each x to the ACTUAL conductor edge of the
# generated GDS (the hardcoded coord can miss the real copper edge by a fraction of a
# mil -> "pin not connected"). Angle points OUTWARD along the trace axis (user-verified
# on agent_out_real): copper to +x -> 180, copper to -x -> 0. P5/P6 positions+angles
# are the user's fixed values. ORDER = P1..P6 = emStateFile PinShapeDef order.
PORTS = [("P1", -1421.3,   0.0,  180.0, False),
         ("P2",  -929.1, 694.9,    0.0, True),
         ("P3", -1031.5, 586.6,    0.0, True),
         ("P4",     0.0,   0.0,    0.0, False),
         ("P5",   -59.1,   0.0, -180.0, False),
         ("P6",   -98.4,   0.0,    0.0, False)]

def port_coords(lp1_mm):
    dy = (lp1_mm - LP1_NOM_MM) * MIL
    return [(nm, x, (y + dy if ride else y), ang) for nm, x, y, ang, ride in PORTS]

def snap_ports(gds, coords, margin=0.0):
    """Snap each port's x to the actual conductor EDGE of `gds` (ON the boundary, not
    inside), via the gdstk helper in system python. margin=0 -> the first-inside point
    (~0.1mil inside the true edge) = an edge port, like the ports whose hardcoded coord
    already sits on their edge. A larger margin pushes the port INTERIOR, which Momentum
    treats as a different (internal) port and gives wrong results. March dir toward
    copper (+x if |angle|==180 else -x). Returns [(name, x, y, angle), ...]."""
    ports = [[nm, x, y, ang, (1 if abs(ang) == 180 else -1)] for nm, x, y, ang in coords]
    r = subprocess.run([SYS_PY, os.path.join(HERE, "ads27_snap_ports.py"),
                        "--gds", gds, "--ports", json.dumps(ports), "--margin", str(margin)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("snap_ports failed: %s" % (r.stderr[-500:]))
    snapped = json.loads(r.stdout.strip().splitlines()[-1])
    for (nm, x, y, ang), s in zip(coords, snapped):
        if abs(s[1] - x) > 1e-6:
            print("  snap %s x %.2f -> %.2f (real edge)" % (nm, x, s[1]))
    return [tuple(c) for c in snapped]

def _enc(cell):
    """ADS on-disk dir name: uppercase -> %<L>, space -> #20, other specials -> #<hex>;
    lowercase/digits unchanged. (agent_out_gen stays plain; 'EFJ2 LAYOUT' -> %E%F%J2#20%L...)"""
    out = []
    for c in cell:
        if c.isupper(): out.append("%" + c)
        elif c == " ": out.append("#20")
        elif c.isalnum() or c in "_.-": out.append(c)
        else: out.append("#%02x" % ord(c))
    return "".join(out)

def gen_gds(params, cid, out_gds):
    r = subprocess.run([SYS_PY, os.path.join(HERE, "ads27_gen_outnet.py"),
                        "--out", out_gds, "--cell", cid, "--params", json.dumps(params)])
    if r.returncode != 0 or not os.path.isfile(out_gds):
        raise RuntimeError("GDS generation failed for %s" % cid)

def import_gds(ws, lib, gds):
    r = subprocess.run([ads27_em.ADS + r"\tools\python\python.exe",
                        os.path.join(HERE, "ads27_import_gds.py"), gds, "--ws", ws, "--lib", lib],
                       env=ads27_em.ads_env())
    if r.returncode != 0:
        raise RuntimeError("GDS import failed")

def place_ports_fixed(ws, lib, cell, coords, layer=1):
    print("[ports] placing 6 ports on %s:layout" % cell)
    if de.workspace_is_open(): de.close_workspace()
    de.open_workspace(ws)
    d = db_uu.open_design("%s:%s:layout" % (lib, cell), db_uu.DesignMode.APPEND)
    lid = db_uu.LayerId(layer)
    have = {t.name for t in d.get_term_iter()}
    tr = de.db.Transaction(d, "place 6 ports")
    for nm, x, y, ang in coords:
        if nm in have:
            print("  %s exists, skip" % nm); continue
        net = d.find_or_add_net(nm)
        term = d.add_term(net, nm, db_uu.TermType.INPUT_OUTPUT)
        dot = d.add_dot(lid, (float(x), float(y)))
        d.add_pin(term, dot, angle=float(ang))
        print("  %s @ (%.1f, %.1f) ang=%g" % (nm, x, y, ang))
    tr.commit(); d.save_design(); de.close_workspace()

def transplant_emmodel(ws, lib, src_cell, dst_cell):
    """Copy the solved S-param data (data.000.*) from src cell's em%Model into dst
    cell's em%Model, keeping dst's structural files (same ports/freq -> index valid)."""
    srcd = os.path.join(ws, lib, _enc(src_cell), "em%Model")
    dstd = os.path.join(ws, lib, _enc(dst_cell), "em%Model")
    if not os.path.isdir(dstd):
        raise RuntimeError("dst em%%Model missing: %s" % dstd)
    src_names = set(os.listdir(srcd))
    n = 0
    for fn in src_names:
        if fn.startswith("data.000."):
            shutil.copy2(os.path.join(srcd, fn), os.path.join(dstd, fn)); n += 1
    # remove any stale data.000.* the dst had but the src doesn't (e.g. a compiled
    # .smo from the old geometry) so ADS recompiles the model from the new .sio
    removed = []
    for fn in os.listdir(dstd):
        if fn.startswith("data.000.") and fn not in src_names:
            os.remove(os.path.join(dstd, fn)); removed.append(fn)
    print("[transplant] copied %d data.000.* %s -> %s ; removed stale %s"
          % (n, src_cell, dst_cell, removed))
    return n

def build(params, cid, lp1_mm, ws, lib, view="emSetup"):
    out_gds = os.path.join(HERE, cid + ".gds")
    print("[1/6] generate GDS")
    gen_gds(params, cid, out_gds)
    print("[2/6] import GDS -> %s:layout" % cid)
    import_gds(ws, lib, out_gds)
    print("[3/6] snap ports to real edges + place 6 ports")
    coords = snap_ports(out_gds, port_coords(lp1_mm))   # snap x to actual copper edge
    place_ports_fixed(ws, lib, cid, coords)
    print("[4/6] clone emSetup from %s (rewrite 6 pin coords, mil)" % TEMPLATE)
    coords_uu = [(x, y) for _, x, y, _ in coords]
    emclone.clone_emsetup(ws, lib, TEMPLATE, cid, view,
                          port_coords_uu=coords_uu, uu_to_m=25.4e-6)
    print("[5/6] headless EM")
    simdir = os.path.join(ws, "simulation", lib, cid, "layout", "emSetup_MoM")
    # CLEAN the sim dir first: stale proj.*/mesh/S-param files from a previous geometry
    # would be reused by adsMomWrapper and contaminate this run (non-deterministic /
    # wrong results across a sweep). Every build must EM from scratch.
    if os.path.isdir(simdir):
        shutil.rmtree(simdir, ignore_errors=True)
    ads27_em.generate_proj(ws, lib, cid, view, simdir)
    dspath = ads27_em.solve(simdir, ws, cid)
    ads27_em.read_sparams(dspath, cid, ws)
    print("[6/6] build em%%Model")
    ads27_emmodel.build_emmodel(ws, lib, cid, TEMPLATE, simdir)
    print("BUILD DONE: %s" % cid)

def main():
    import ads27_outnet_space as sp
    p = argparse.ArgumentParser()
    p.add_argument("--params", default=None, help="generator params JSON {seg:[W,a1,b1],'TL17':[LP1]}")
    p.add_argument("--cid", default="agent_out_gen")
    p.add_argument("--lp1", type=float, default=None, help="LP1 mm (overrides params TL17)")
    p.add_argument("--transplant", action="store_true", help="copy emModel data into %s" % TEMPLATE)
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    a = p.parse_args()
    ads27_em.WS = a.ws; ads27_em.LIB = a.lib
    if a.params:
        params = json.loads(a.params)
    else:
        params = sp.to_generator_params(sp.nominal())
    lp1 = a.lp1 if a.lp1 is not None else (params.get("TL17", [LP1_NOM_MM])[0])
    params["TL17"] = [lp1]
    build(params, a.cid, lp1, a.ws, a.lib)
    if a.transplant:
        transplant_emmodel(a.ws, a.lib, a.cid, TEMPLATE)
    print("ALL DONE (cid=%s, lp1=%.3f, transplant=%s)" % (a.cid, lp1, a.transplant))

if __name__ == "__main__":
    main()
