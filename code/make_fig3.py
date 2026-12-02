# -*- coding: utf-8 -*-
"""Fig. 3 of the letter (single IEEE column, two stacked panels).

(a) best score so far vs. HF evaluation, mean of 5 runs, expert start, 6 arms
(b) mean J of the 19 proposed candidates in each run (one marker per run),
    expert start (6 arms) and detuned start (3 arms); short bar = median

  python make_fig3.py [--out <dir>]   (default: results/fig3)
"""
import os, csv, glob, argparse
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.environ.get("PA_DATA", os.path.join(REPO, "data"))
RESULTS = os.environ.get("PA_RESULTS", os.path.join(REPO, "results"))
EXPERT = 0.98795
BUDGET = 20
# id: (label, csv glob relative to HERE, colour, linestyle, marker)
ARMS = {
    "B0": ("TPE", "paper_runs/arm2_s*.csv", "#2a78d6", (0, (4, 2)), "o"),
    "B2": ("Perturbation", "supp_runs/perturb_s*_b20.csv", "#1baf7a", (0, (1.2, 1.2)), "s"),
    "B3": ("CMA-ES", "supp_runs/cmaes_s*_b20.csv", "#eda100", (0, (6, 1.5, 1.2, 1.5)), "^"),
    "L0": ("LLM", "supp_runs/L0_r*_b20.csv", "#e87ba4", "-", "D"),
    "L1": ("LLM, scalar fb.", "supp_runs/L1_r*_b20.csv", "#008300", "-", "v"),
    "L2": ("LLM, no history", "supp_runs/L2_r*_b20.csv", "#6250d6", "-", "P"),
}
HARD = {"B2": "supp_runs_hard/perturb_s*_b20.csv", "B3": "supp_runs_hard/cmaes_s*_b20.csv",
        "L0": "supp_runs_hard/L0_r*_b20.csv"}
XLAB = {"B0": "TPE", "B2": "Pert.", "B3": "CMA-\nES", "L0": "LLM", "L1": "LLM\nscalar", "L2": "LLM\nno hist."}
STEP = 1.25   # x spacing between arms in panel (b)


def runs(pattern):
    out = []
    for p in sorted(glob.glob(os.path.join(DATA, pattern))):
        sc = np.array([float(r["score"]) for r in csv.DictReader(open(p, newline=""))][:BUDGET])
        if len(sc) < BUDGET:
            raise SystemExit("incomplete run: %s" % p)
        out.append(sc)
    if len(out) != 5:
        raise SystemExit("expected 5 runs for %s, found %d" % (pattern, len(out)))
    return np.array(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(RESULTS, "fig3"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman"],
                         "mathtext.fontset": "stix", "font.size": 8, "axes.linewidth": 0.6,
                         "axes.edgecolor": "#444444", "axes.labelcolor": "#111111",
                         "xtick.color": "#333333", "ytick.color": "#333333",
                         "xtick.major.width": 0.6, "ytick.major.width": 0.6,
                         "legend.frameon": False, "savefig.dpi": 600})
    S = {g: runs(v[1]) for g, v in ARMS.items()}
    H = {g: runs(p) for g, p in HARD.items()}
    for d in (S, H):                      # every run must start from one common point
        firsts = {round(float(v[0, 0]), 5) for v in d.values()} | {round(float(x), 5) for v in d.values() for x in v[:, 0]}
        assert len(firsts) == 1, firsts

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(3.5, 4.1),
                                   gridspec_kw={"height_ratios": [1.0, 0.95], "hspace": 0.5})
    k = np.arange(1, BUDGET + 1)
    # (a) ------------------------------------------------------------
    ax1.axhline(EXPERT, color="#777777", linewidth=0.7, linestyle=(0, (1, 1.5)), zorder=1)
    ax1.text(BUDGET + 0.3, EXPERT, "expert", va="center", ha="left", fontsize=7, color="#444444")
    for g, (lab, _, col, ls, mk) in ARMS.items():
        m = np.maximum.accumulate(S[g], axis=1).mean(axis=0)
        ax1.plot(k, m, color=col, linestyle=ls, linewidth=1.4 if g == "L0" else 1.1, label=lab,
                 zorder=3 if g == "L0" else 2)
    ax1.set_xlim(1, BUDGET); ax1.set_ylim(0.984, 1.028)
    ax1.set_xticks([1, 5, 10, 15, 20])
    ax1.set_xlabel("HF evaluation"); ax1.set_ylabel("Best $J$ so far")
    ax1.legend(fontsize=6.8, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.02),
               handlelength=2.4, columnspacing=1.0, borderaxespad=0)
    ax1.text(0.015, 0.97, "(a)", transform=ax1.transAxes, fontsize=8, va="top", ha="left")
    # (b) ------------------------------------------------------------
    rng = np.random.default_rng(3)
    order = [("B0", S), ("B2", S), ("B3", S), ("L0", S), ("L1", S), ("L2", S),
             None, ("B2", H), ("B3", H), ("L0", H)]
    xt, xl = [], []
    x = 0
    for item in order:
        if item is None:
            x += 0.4 * STEP; split = x; x += 0.6 * STEP; continue
        g, d = item
        _, _, col, _, mk = ARMS[g]
        v = d[g][:, 1:].mean(axis=1)                  # 19 proposed candidates per run
        ax2.scatter(x + rng.uniform(-0.18, 0.18, len(v)), v, s=13, marker=mk, facecolor=col,
                    edgecolor="white", linewidth=0.4, zorder=3)
        ax2.plot([x - 0.34, x + 0.34], [np.median(v)] * 2, color="#111111", linewidth=1.0, zorder=4)
        xt.append(x); xl.append(XLAB[g]); x += STEP
    ax2.axvline(split, color="#999999", linewidth=0.6)
    ax2.set_xticks(xt); ax2.set_xticklabels(xl, fontsize=6.5, linespacing=0.95)
    ax2.tick_params(axis="x", length=0, pad=3)
    ax2.set_xlim(-0.6, x - STEP + 0.6)
    ax2.set_ylabel("Mean $J$ of candidates")
    ax2.set_ylim(0.3, 1.02)
    ax2.text((xt[0] + xt[5]) / 2, 1.035, "Expert start ($J$ = 0.988)", ha="center", va="bottom",
             fontsize=7, transform=ax2.transData)
    ax2.text((xt[6] + xt[8]) / 2, 1.035, "Detuned start ($J$ = 0.603)", ha="center", va="bottom",
             fontsize=7, transform=ax2.transData)
    ax2.text(0.015, 0.03, "(b)", transform=ax2.transAxes, fontsize=8, va="bottom", ha="left")
    for ax in (ax1, ax2):
        ax.grid(True, axis="y", color="#e4e4e4", linewidth=0.5); ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    for ext in ("pdf", "eps", "png", "tif"):
        kw = {"bbox_inches": "tight", "pad_inches": 0.02}
        if ext == "tif":
            kw["pil_kwargs"] = {"compression": "tiff_lzw"}
        fig.savefig(os.path.join(a.out, "fig3." + ext), **kw)
    # numbers behind the figure, for the caption/text
    with open(os.path.join(a.out, "fig3_data.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["panel", "start", "arm", "label"] + ["eval%02d" % i for i in k] + ["run_values"])
        for g in ARMS:
            m = np.maximum.accumulate(S[g], axis=1).mean(axis=0)
            w.writerow(["a", "expert", g, ARMS[g][0]] + ["%.5f" % v for v in m] + [""])
        for st, d in (("expert", S), ("detuned", H)):
            for g in d:
                v = d[g][:, 1:].mean(axis=1)
                w.writerow(["b", st, g, ARMS[g][0]] + [""] * BUDGET + [" ".join("%.4f" % t for t in v)])
    print("written to", a.out)


if __name__ == "__main__":
    main()
