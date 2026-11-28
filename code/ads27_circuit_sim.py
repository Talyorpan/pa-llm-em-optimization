# -*- coding: utf-8 -*-
"""FRAMEWORK: put ONE OMN into the PA schematic and run whole-circuit HB.

This is the "symbol in a full circuit" counterpart to ads27_simulate.py (which
S-parameter-sims a single OMN standalone). Here the chosen OMN sits in its slot
inside the Agent_c PA (CGH40010F + bias + HB), and we extract PA metrics
(Pout / DE / PAE / Gain) exactly as the Agent_c.dds data display does.

*** FRAMEWORK v1 -- the slot is found dynamically (not by hardcoded net names,
which ADS renumbers). Assumption to refine later: the OMN slot = the pair of
nets shared by the existing OMN-candidate symbols (currently the tl37_* cells,
i.e. where TL37 / N__58-N__59 sit). Adjust CANDIDATE_LIB / the slot rule when
the real OMN position is finalized. Modifies the schematic IN PLACE -- copy the
workspace/project first. ***

Usage:
  python ads27_circuit_sim.py <omn_cell> [--ws W --lib L --sch Agent_c]
"""
import os, math, argparse
from keysight.ads import de
from keysight.ads.de import db_uu
from keysight.ads.experimental_simulation import hpc
import keysight.ads.dataset as ds

WS  = os.environ.get("ADS_WS", os.path.join(os.path.expanduser("~"), "ADS_workspaces", "F_wrk_agent"))
LIB = "F_lib"
SCH = "Agent_c"            # the PA testbench schematic cell
SLOT_LABELS = ("OMN_IN", "OMN_OUT")   # stable wire labels marking the OMN slot
                                       # (add these in the GUI once; survive net renumbering)

def _pin_nets(inst):
    return [getattr(getattr(p, "net", None), "name", None) for p in inst.inst_pins]

def find_omn_slot(design):
    """Find the OMN slot via the stable wire labels OMN_IN / OMN_OUT (NOT the
    volatile auto N__xx names). Returns (omn_instance, origin, orient) where
    omn_instance is the 2-pin instance currently bridging the two labelled nets.
    Raises if the labels aren't present (add them once in the GUI)."""
    a, b = SLOT_LABELS
    both, either = None, None
    for i in design.instances:
        if len(i.inst_pins) != 2:
            continue
        if not str(i.master).startswith('<Design "%s:' % LIB):
            continue   # OMN is an F_lib cell; Tees are ads_tlines -> skipped
        nets = set(_pin_nets(i))
        if a in nets and b in nets:
            both = i; break
        if a in nets or b in nets:
            either = either or i
    cur = both or either
    if cur is None:
        raise RuntimeError("no F_lib 2-pin OMN instance found touching %s/%s -- are the "
                           "wire labels present with an OMN across them?" % (a, b))
    print("[slot] OMN slot = nets %s/%s ; current OMN instance '%s' (%s)"
          % (a, b, getattr(cur, "name", "?"), str(cur.master).split(':')[1]))
    return cur, cur.origin, cur.orient

def set_omn(ws, lib, sch, omn_cell, inst_name="XOMN", subview="emModel"):
    """Put omn_cell into the slot: delete whatever OMN instance currently bridges
    OMN_IN/OMN_OUT, drop a FRESH instance of omn_cell at the same origin (so a
    fresh instance resolves to emModel -- a pre-placed one netlists as an empty
    symbol), force its sim view to emModel, and bind its two pins to OMN_IN /
    OMN_OUT by net-connection labels (name-based = reliable, not geometry). In place."""
    a, b = SLOT_LABELS
    if de.workspace_is_open(): de.close_workspace()
    de.open_workspace(ws)
    d = db_uu.open_design("%s:%s:schematic" % (lib, sch), db_uu.DesignMode.APPEND)
    cur, origin, orient = find_omn_slot(d)
    tr = de.db.Transaction(d, "set omn")
    cur.delete_object()
    xo = d.add_instance(de.LCVName(lib, omn_cell, "symbol"), (origin.x, origin.y),
                        name=inst_name, angle=0.0)
    try: xo.orient = orient
    except Exception as e: print("  warn orient: %s" % e)
    try: xo.specialized_subview = subview
    except Exception as e: print("  warn subview: %s" % e)
    # The OMN_IN/OMN_OUT wire labels already live on those nets (persistent). A
    # fresh instance dropped at the same origin lands its pins exactly on those
    # labelled points, so it connects by coincidence -- we must NOT add new
    # labels (a net that already has a NetConnectDef rejects a second one and the
    # whole transaction rolls back). Same-family OMN symbols share pin geometry.
    tr.commit(); d.save_design()
    nets = [getattr(getattr(p, "net", None), "name", None) for p in xo.inst_pins]
    de.close_workspace()
    print("[set] placed %s as '%s'; pins -> %s" % (omn_cell, inst_name, nets))
    if set(nets) != {a, b}:
        print("[WARN] OMN pins are on %s, expected %s/%s -- connection may be off" % (nets, a, b))

def run_hb(ws, lib, sch, timeout=30 * 60):
    """Run the whole-circuit HB (the schematic already contains HB1)."""
    if de.workspace_is_open(): de.close_workspace()
    de.open_workspace(ws)
    # clear stale hpc jobs first: a HB killed mid-submit (e.g. a background task hitting
    # its time cap) leaves a "Submitted" job that blocks every later submit with
    # "Design Cloud job ... is already running". Cancel+remove any leftover jobs.
    try:
        for _j in list(hpc.get_jobs()):
            try:
                if _j.get_status().value != "Completed":
                    _j.cancel()
            except Exception:
                pass
            try:
                _j.remove()
            except Exception:
                pass
    except Exception:
        pass
    d = db_uu.open_design("%s:%s:schematic" % (lib, sch), db_uu.DesignMode.READ_ONLY)
    print("[hb] submitting whole-circuit HB for %s ..." % sch)
    job = hpc.submit_design_with_settings(d, hpc.LocalResourceSettings(
        parallel_jobs=1, max_threads_per_job=1, queue_job_locally=False))  # 1 thread = deterministic
    job.await_job(timeout)
    st = job.get_status().value
    print("[hb] status:", st)
    de.close_workspace()
    dspath = os.path.join(ws, "data", sch + ".ds")
    if st != "Completed":
        try: print(job.get_output()[-1500:])
        except Exception: pass
        raise RuntimeError("HB not completed (status=%s)" % st)
    return dspath

def extract_metrics(dspath, ws, omn_cell):
    """Compute Pout/DE/PAE/Gain per (RFfreq, Pin) using the Agent_c.dds equations:
      Pdel_W = real(0.5*Vload[1]*conj(Iload.i[1])) ; Pavs_W = 10^((Pin-30)/10)
      Pdc = real(Is_low.i[0])*real(VG[0]) + real(Is_high.i[0])*real(VD[0])
      Pout_dBm=10log10(Pdel_W)+30 ; DE=100*Pdel_W/Pdc ; PAE=100*(Pdel_W-Pavs_W)/Pdc ; Gain=Pout_dBm-Pin
    """
    d = ds.open_dataset_for_reading(dspath)
    vb = next((v for v in d.varblock_names if v.endswith(".HB") or "HB" in v), list(d.varblock_names)[0])
    df = d.get(vb).to_dataframe()
    lv = df.index.names                      # expect ('RFfreq','Pin','harmindex')
    hi = lv.index("harmindex") if "harmindex" in lv else len(lv) - 1
    def cell(rf, pin, h, col):
        return df.xs((rf, pin, h), level=(0, 1, hi))[col].iloc[0]
    keys = sorted(set((k[0], k[1]) for k in df.index))
    rows = []
    for rf, pin in keys:
        try:
            Vl = cell(rf, pin, 1, "Vload"); Il = cell(rf, pin, 1, "Iload.i")
            VGdc = cell(rf, pin, 0, "VG").real; VDdc = cell(rf, pin, 0, "VD").real
            Isl = cell(rf, pin, 0, "Is_low.i").real; Ish = cell(rf, pin, 0, "Is_high.i").real
        except Exception as e:
            print("  skip rf=%g pin=%g: %s" % (rf, pin, e)); continue
        Pdel = (0.5 * Vl * (Il.conjugate())).real
        Pdc = Isl * VGdc + Ish * VDdc + 1e-20
        Pavs = 10 ** ((pin - 30) / 10.0)
        Pout_dBm = 10 * math.log10(Pdel) + 30 if Pdel > 0 else -999
        rows.append((rf / 1e9, pin, Pout_dBm, 100 * Pdel / Pdc, 100 * (Pdel - Pavs) / Pdc, Pout_dBm - pin))
    csv = os.path.join(ws, "data", omn_cell + "_circuit_pa.csv")
    with open(csv, "w") as f:
        f.write("RFfreq_GHz,Pin_dBm,Pout_dBm,DE_pct,PAE_pct,Gain_dB\n")
        for r in rows: f.write("%.4g,%.4g,%.3f,%.2f,%.2f,%.3f\n" % r)
    print("[metrics] RFfreq(GHz) Pin(dBm)  Pout(dBm)  DE(%)  PAE(%)  Gain(dB)")
    for r in rows[:: max(1, len(rows) // 12)]:
        print("          %7.3f   %6.1f   %7.2f  %6.2f %6.2f  %6.2f" % r)
    print("[metrics] CSV: %s" % csv)
    return csv

def main():
    p = argparse.ArgumentParser()
    p.add_argument("omn_cell", help="OMN cell to drop into the PA (needs symbol+emModel)")
    p.add_argument("--ws", default=WS); p.add_argument("--lib", default=LIB)
    p.add_argument("--sch", default=SCH, help="PA testbench schematic cell")
    p.add_argument("--no-sim", action="store_true", help="only set OMN, skip HB")
    a = p.parse_args()
    set_omn(a.ws, a.lib, a.sch, a.omn_cell)
    if a.no_sim:
        print("DONE (OMN set; --no-sim)"); return
    dspath = run_hb(a.ws, a.lib, a.sch)
    extract_metrics(dspath, a.ws, a.omn_cell)
    print("CIRCUIT SIM DONE: OMN=%s in %s (whole-circuit HB, PA metrics extracted)" % (a.omn_cell, a.sch))

if __name__ == "__main__":
    main()


