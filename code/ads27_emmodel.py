# -*- coding: utf-8 -*-
"""Build a cell's EM Model view (em%Model) from solved Momentum results, headless.

The GUI "Simulate" auto-creates em%Model; our headless adsMomWrapper path only
produced the dataset, so cosim (ads27_simulate.py) saw an empty DUT. This
assembles em%Model at the file level, which is how the view is actually stored:

  em%Model/
    data.000.sio  <- proj.sio   (the S-parameter samples)
    data.000.sam  <- proj.sam
    data.000.log.zip <- zip(proj.log)
    emDataIndex.xml / emDataOptions.xml / model.ndx / eesof_em_model.file /
    master.tag      <- copied from a template cell's em%Model (cell-agnostic)
    emStateFile.xml <- the cell's own em%Setup/emStateFile.xml

(emDataIndex.xml itself documents data.000.* <- proj.* .) First-pass caveat:
model.ndx carries the template's frequency metadata; the real samples live in
data.000.sio, but if the sweep differs a lot this metadata may need regen.

CLI:  python ads27_emmodel.py <cell> --template cell_1 [--ws W --lib L]
"""
import os, shutil, zipfile

WS  = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "ads27_tl37_wrk"))
LIB = "F_lib"
STRUCT = ["eesof_em_model.file", "master.tag", "emDataOptions.xml",
          "model.ndx", "emDataIndex.xml"]

def _enc_cell(cell):
    """ADS on-disk cell dir encoding: uppercase -> %<L>, space -> #20, other specials
    -> #<hexbyte>; lowercase/digits unchanged."""
    out = []
    for c in cell:
        if c.isupper(): out.append("%" + c)
        elif c == " ": out.append("#20")
        elif c.isalnum() or c in "_.-": out.append(c)
        else: out.append("#%02x" % ord(c))
    return "".join(out)

def _dir(ws, lib, cell, view):
    return os.path.join(ws, lib, _enc_cell(cell), "em%Model" if view == "emModel" else view)

def build_emmodel(ws, lib, cell, template, simdir):
    src = _dir(ws, lib, template, "emModel")
    dst = _dir(ws, lib, cell, "emModel")
    setup_state = os.path.join(ws, lib, cell, "em%Setup", "emStateFile.xml")
    if not os.path.isdir(src):
        raise RuntimeError("template em%%Model not found: %s" % src)
    for f in ("proj.sio", "proj.sam"):
        if not os.path.isfile(os.path.join(simdir, f)):
            raise RuntimeError("solved result %s missing in %s (run EM first)" % (f, simdir))
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    for f in STRUCT:
        s = os.path.join(src, f)
        if not os.path.isfile(s):
            continue
        if f in ("model.ndx", "emDataIndex.xml"):
            # the template may index its data as data.001/002/... ; we always
            # write data.000.* , so normalize every data.00N reference to data.000
            # (mismatch here = model can't find its samples -> cosim errors).
            import re
            txt = open(s, "r", encoding="utf-8", errors="ignore").read()
            txt = re.sub(r"data\.0*\d+", "data.000", txt)
            txt = re.sub(r'(name=")data\.0*\d+(")', r"\g<1>data.000\g<2>", txt)
            txt = re.sub(r'(index=")\d+(")', r'\g<1>0\g<2>', txt)
            open(os.path.join(dst, f), "w", encoding="utf-8").write(txt)
        else:
            shutil.copy2(s, os.path.join(dst, f))
    # emStateFile from the cell's own emSetup (already name-correct + right ports)
    if os.path.isfile(setup_state):
        shutil.copy2(setup_state, os.path.join(dst, "emStateFile.xml"))
    else:
        shutil.copy2(os.path.join(src, "emStateFile.xml"), os.path.join(dst, "emStateFile.xml"))
    # the actual EM results: proj.* -> data.000.*
    shutil.copy2(os.path.join(simdir, "proj.sio"), os.path.join(dst, "data.000.sio"))
    shutil.copy2(os.path.join(simdir, "proj.sam"), os.path.join(dst, "data.000.sam"))
    projlog = os.path.join(simdir, "proj.log")
    if os.path.isfile(projlog):
        with zipfile.ZipFile(os.path.join(dst, "data.000.log.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            z.write(projlog, "proj.log")
    # detachedSimulation.xml: lets the ADS GUI recognize that this emModel has a
    # backing simulation result (otherwise the EM Setup panel shows "no result"
    # even though the data is present). Points at the simulation proj dir.
    sd = simdir.replace("\\", "/")
    open(os.path.join(dst, "detachedSimulation.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<emDataPacket dir="%s" simIdFile=".simtag.headless" simLockFile=".simlock">\n'
        '  <parameters/>\n  <files/>\n</emDataPacket>\n' % sd)
    print("built em%%Model for %s (from results in %s)" % (cell, os.path.basename(simdir)))
    return dst

def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("cell")
    p.add_argument("--template", default="cell_1")
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    a = p.parse_args()
    simdir = os.path.join(a.ws, "simulation", a.lib, a.cell, "layout", "emSetup_MoM")
    build_emmodel(a.ws, a.lib, a.cell, a.template, simdir)

if __name__ == "__main__":
    main()
