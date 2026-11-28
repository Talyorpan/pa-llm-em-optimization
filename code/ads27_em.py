# -*- coding: utf-8 -*-
"""SCRIPT (EM) -- Fully headless Momentum EM for a prepared cell. NO manual click.

Pipeline (all headless):
  1) ads -nw -m <macro.ael>  : dex_em_writeSimulationFiles(lib,cell,emSetup,simDir)
                               writes the Momentum input seed (proj_a, emStateFile.xml, ...)
  2) adsMomWrapper -O -3D --objMode=RF --dsName --dsDir proj proj
                               solves (builds proj.gdf geometry + mesh + S-params) and
                               writes the dataset directly
  3) read dataset -> print S-params + write CSV

Requires (one-time): in the ADS GUI Product Selector, pick a product that includes
Momentum and UNCHECK "start with this selection this time only", so the license
prompt never blocks the -nw batch. We also set ADS_PRODSEL_* env vars to be safe.

The cell must already have (in the GUI): layout + ports + an EM Setup ("emSetup")
referencing the substrate. It does NOT need a pre-run EM model.

Usage:  <ADS2027>\\tools\\python\\python.exe ads27_em.py <cell> [--ws W --lib L --view emSetup]
"""
import os, sys, time, subprocess, argparse, math

ADS = os.environ.get("HPEESOF_DIR", r"D:\Program Files\Keysight\ADS2027")
WS  = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "ads27_tl37_wrk"))
LIB = "F_lib"
PRODUCT = "b_ads_inclusive"   # from ADS_PRODSEL_PREVIOUS (ADS Inclusive, has Momentum)

def ads_env():
    e = dict(os.environ)
    e["HPEESOF_DIR"] = ADS
    e["PATH"] = os.path.join(ADS, "bin") + os.pathsep + e.get("PATH", "")
    e["ADS_PRODSEL_AUTOSTART"] = "true"
    e["ADS_PRODSEL_PREVIOUS"] = PRODUCT
    # DETERMINISM: force single-threaded solve. Multi-threaded Momentum/HB floating-
    # point reduction order varies run-to-run; for ill-conditioned (near-resonant)
    # geometries this flips the PA between delivering power and not -> the SAME params
    # gave rel_bw anywhere in 0.0..1.5. Single-thread makes every eval reproducible
    # (verified: 3/3 identical). Slower, but the optimization comparison needs it.
    for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "ADS_NUM_THREADS", "HPEESOF_MOM_NUM_THREADS"):
        e[v] = "1"
    return e

def write_macro(ael_path, ws, lib, cell, view, simdir, sentinel):
    s = simdir.replace("\\", "/"); w = ws.replace("\\", "/"); sen = sentinel.replace("\\", "/")
    ael = (
        'decl lf = "%s";\n' % sen +
        'de_open_workspace("%s");\n' % w +
        'dex_em_writeSimulationFiles("%s", "%s", "%s", "%s");\n' % (lib, cell, view, s) +
        'decl fp = fopen(lf, "w"); fputs(fp, "done\\n"); fclose(fp);\n' +
        'de_exit(0);\n'
    )
    open(ael_path, "w").write(ael)

def generate_proj(ws, lib, cell, view, simdir, timeout=600):
    """Step 1: write the Momentum input seed via a headless DE macro."""
    if not os.path.isdir(simdir):
        os.makedirs(simdir)
    ael = os.path.join(simdir, "_gen.ael")
    sentinel = os.path.join(simdir, ".gen_done")
    for p in (sentinel, os.path.join(simdir, "emStateFile.xml")):
        if os.path.isfile(p):
            os.remove(p)
    write_macro(ael, ws, lib, cell, view, simdir, sentinel)
    print("[1/3] generating proj (ads -nw) ...")
    subprocess.Popen(['%s\\bin\\ads.exe' % ADS, "-nw", "-m", ael],
                     env=ads_env(), cwd=ws)
    t0 = time.time()
    while time.time() - t0 < timeout:
        if os.path.isfile(sentinel):
            break
        time.sleep(3)
    else:
        raise RuntimeError("proj generation timed out (license prompt? run GUI once to persist selection)")
    if not os.path.isfile(os.path.join(simdir, "emStateFile.xml")):
        raise RuntimeError("generation finished but emStateFile.xml missing")
    time.sleep(2)
    print("      proj seed written (%s)" % simdir)

def solve(simdir, ws, cell, timeout=1800):
    """Step 2: run the Momentum engine on the generated proj; write dataset."""
    dsname = cell + "_MomUW"
    dsdir = os.path.join(ws, "data")
    bat = os.path.join(ADS, "bin", "adsMomWrapper.bat")
    cmd = '"%s" -O -3D --objMode=RF --dsName=%s --dsDir="%s" proj proj' % (bat, dsname, dsdir)
    print("[2/3] solving (adsMomWrapper) ...")
    r = subprocess.run(cmd, cwd=simdir, env=ads_env(), shell=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = r.stdout.decode("utf-8", "ignore")
    ok = "simulation finished" in out.lower() or "have been saved in dataset" in out.lower()
    if not ok:
        print(out[-1500:]); raise RuntimeError("Momentum did not finish (exit %d)" % r.returncode)
    print("      %s" % [l for l in out.splitlines() if "saved in dataset" in l.lower()][-1:])
    return os.path.join(dsdir, dsname + ".ds")

def read_sparams(dspath, cell, ws):
    """Step 3: read the EM dataset, print and write CSV."""
    import keysight.ads.dataset as ds
    d = ds.open_dataset_for_reading(dspath)
    vb = [v for v in d.varblock_names][0]
    df = d.get(vb).to_dataframe()
    def dB(c):
        a = abs(c); return 20 * math.log10(a) if a > 0 else -999
    csv = os.path.join(ws, "data", cell + "_em_sparams.csv")
    with open(csv, "w") as f:
        f.write("freq_Hz,S11_dB,S21_dB,S11_deg,S21_deg\n")
        for fr in df.index:
            s11 = df.loc[fr, "S[1,1]"]; s21 = df.loc[fr, "S[2,1]"]
            f.write("%g,%.4f,%.4f,%.2f,%.2f\n" % (fr, dB(s11), dB(s21),
                     math.degrees(math.atan2(s11.imag, s11.real)),
                     math.degrees(math.atan2(s21.imag, s21.real))))
    print("[3/3] S-parameters (EM):")
    print("  freq(GHz)  S11(dB)  S21(dB)")
    idx = list(df.index)
    for fr in idx[::max(1, len(idx) // 8)]:
        print("  %7.2f  %7.2f  %7.2f" % (fr / 1e9, dB(df.loc[fr, "S[1,1]"]), dB(df.loc[fr, "S[2,1]"])))
    print("  CSV: %s" % csv)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("cell", help="cell name (needs layout + ports + emSetup)")
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    p.add_argument("--view", default="emSetup", help="EM Setup view name")
    a = p.parse_args()
    simdir = os.path.join(a.ws, "simulation", a.lib, a.cell, "layout", "emSetup_MoM")
    generate_proj(a.ws, a.lib, a.cell, a.view, simdir)
    dspath = solve(simdir, a.ws, a.cell)
    read_sparams(dspath, a.cell, a.ws)
    print("DONE (headless EM, no manual click).")

if __name__ == "__main__":
    main()

