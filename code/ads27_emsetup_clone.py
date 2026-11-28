# -*- coding: utf-8 -*-
"""Clone a template cell's EM Setup view onto a target cell (headless, file-level).

The classic Momentum "emSetup" view is 3 plain files on disk
(<lib>/<cell>/em%Setup/: master.tag, eesof_em_setup.file, emStateFile.xml).
We copy them to the target cell and rewrite every occurrence of the template
cell name inside emStateFile.xml. The substrate reference does not contain the
cell name, so it is preserved (target must live in the same library and see the
same substrate).

Run with the ADS workspace CLOSED (pure filesystem op).

CLI:  python ads27_emsetup_clone.py <target_cell> [--template cell_1 --ws W --lib L --view emSetup]
"""
import os, shutil

WS  = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "ads27_tl37_wrk"))
LIB = "F_lib"

def _enc_cell(cell):
    """ADS on-disk cell dir encoding: uppercase -> %<L>, space -> #20, other non
    [a-z0-9_.-] -> #<hexbyte>; lowercase/digits unchanged. (Agent_out_test ->
    %Agent_out_test ; 'EFJ2 LAYOUT' -> %E%F%J2#20%L%A%Y%O%U%T)."""
    out = []
    for c in cell:
        if c.isupper(): out.append("%" + c)
        elif c == " ": out.append("#20")
        elif c.isalnum() or c in "_.-": out.append(c)
        else: out.append("#%02x" % ord(c))
    return "".join(out)

def _view_dir(ws, lib, cell, view):
    # view name "emSetup" lives on disk as "em%Setup"; cell dir is %-encoded
    disk = view.replace("S", "%S", 1) if view == "emSetup" else view
    return os.path.join(ws, lib, _enc_cell(cell), "em%Setup" if view == "emSetup" else disk)

import re

# user_units string -> meters per 1 user unit (emStateFile pin coords are meters)
UU_TO_M_BY_UNIT = {"micron": 1e-6, "um": 1e-6, "mil": 25.4e-6, "mm": 1e-3,
                   "millimeter": 1e-3, "inch": 0.0254, "meter": 1.0, "m": 1.0}

def _rewrite_pin_coords(txt, port_coords_uu, uu_to_m=1e-6):
    """Replace the template's pin coordinates (<PinShapeDef>...<points>
    <stdItem>x:y</stdItem>) with the target's actual port coords. Without this,
    a name-only clone keeps the TEMPLATE cell's port positions -> the bug the
    user hit. port_coords_uu = [(x,y), ...] in user units (pin order P1,P2);
    uu_to_m converts those user units to meters (depends on the library:
    micron->1e-6, mil->25.4e-6, ...)."""
    coord_pat = re.compile(r"(<stdItem>)(-?\d[-+0-9.eE]*:-?\d[-+0-9.eE]*)(</stdItem>)")
    repl = ["%g:%g" % (x * uu_to_m, y * uu_to_m) for (x, y) in port_coords_uu]
    idx = [0]
    def sub(m):
        i = idx[0]; idx[0] += 1
        return m.group(1) + (repl[i] if i < len(repl) else m.group(2)) + m.group(3)
    return coord_pat.sub(sub, txt), idx[0]

def clone_emsetup(ws, lib, template, target, view="emSetup", port_coords_uu=None, uu_to_m=1e-6):
    src = _view_dir(ws, lib, template, view)
    dst = _view_dir(ws, lib, target, view)
    if not os.path.isdir(src):
        raise RuntimeError("template EM Setup not found: %s" % src)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    for fn in os.listdir(src):
        s = os.path.join(src, fn); d = os.path.join(dst, fn)
        if fn.lower() == "emstatefile.xml":
            txt = open(s, "r", encoding="utf-8", errors="ignore").read()
            # 1) template cell name -> target cell name (topLibCellView,
            #    intermediateCellName=<cell>_emCosim, dataset/dds names, overview)
            txt = txt.replace(template, target)
            # 2) rewrite the stored pin coordinates to the target's real ports
            if port_coords_uu:
                txt, n = _rewrite_pin_coords(txt, port_coords_uu, uu_to_m)
                print("  rewrote %d pin coordinate(s) to target ports (uu_to_m=%g)" % (n, uu_to_m))
            else:
                print("  WARN no port_coords given: emStateFile keeps TEMPLATE pin "
                      "positions (may mismatch target geometry)")
            open(d, "w", encoding="utf-8").write(txt)
        else:
            shutil.copy2(s, d)
    print("cloned EM Setup: %s -> %s" % (template, target))
    return dst

def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("target")
    p.add_argument("--template", default="cell_1")
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    p.add_argument("--view", default="emSetup")
    a = p.parse_args()
    clone_emsetup(a.ws, a.lib, a.template, a.target, a.view)

if __name__ == "__main__":
    main()
