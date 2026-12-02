# -*- coding: utf-8 -*-
"""Statistics + figures for the supplementary experiments.

Per run:  final best score, first evaluation that beats the nominal (right-censored
when it never does), number of evaluations beating the nominal, free rejections,
failed simulations, wall time, LLM tokens.
Per group: median [IQR], mean +- std, success rate within the budget.
Tests:   Mann-Whitney U (two-sided) + Cliff's delta on final best; log-rank on the
         censored first-beat times; Holm correction inside each family.
Figures: best-so-far (mean + 95% bootstrap CI), Kaplan-Meier "not yet beaten",
         final-best strip plot.

  python supp_analyze.py                      # supp_runs/, budget 20
  python supp_analyze.py --budget 40
  python supp_analyze.py --legacy             # also the 5+5 pilot runs (arm2_s*, arm3_r*)
  python supp_analyze.py --dir supp_runs_dry  # smoke test on mock data
"""
import os, re, csv, glob, json, argparse
import numpy as np
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.environ.get("PA_DATA", os.path.join(REPO, "data"))
RESULTS = os.environ.get("PA_RESULTS", os.path.join(REPO, "results"))
ARM2GROUP = {"tpe10": "B0", "tpe3": "B1", "perturb": "B2", "cmaes": "B3"}
ORDER = ["B0", "B1", "B2", "B3", "L0", "L1", "L2", "L3", "B0-pilot", "L0-pilot"]
LABEL = {"B0": "TPE (10 startup)", "B1": "TPE (3 startup)", "B2": "Nominal perturbation",
         "B3": "CMA-ES", "L0": "LLM, full feedback", "L1": "LLM, scalar feedback",
         "L2": "LLM, no history", "L3": "LLM, anonymized",
         "B0-pilot": "TPE pilot (orig.)", "L0-pilot": "LLM, paper runs (prompt v1)"}
# fixed categorical order (validated palette, light mode); baselines dashed, LLM solid
COLOR = {"B0": "#2a78d6", "B1": "#eb6834", "B2": "#1baf7a", "B3": "#eda100",
         "L0": "#e87ba4", "L1": "#008300", "L2": "#6250d6", "L3": "#e34948",
         "B0-pilot": "#2a78d6", "L0-pilot": "#e87ba4"}
STYLE = {g: ("--" if g.startswith("B") else "-") for g in COLOR}
STYLE.update({"B0-pilot": ":", "L0-pilot": ":"})
# planned comparisons: (family, a, b)
PAIRS = [("main", "L1", "B0"), ("main", "L1", "B1"), ("main", "L1", "B2"), ("main", "L1", "B3"),
         ("main", "L0", "B0"), ("main", "L0", "B2"), ("main", "L0", "B3"),
         ("ablation", "L0", "L1"), ("ablation", "L1", "L2"), ("ablation", "L1", "L3"),
         ("ablation", "L2", "B2"), ("pilot", "L0-pilot", "B0"), ("pilot", "L0-pilot", "L0")]
EPS = 1e-6


def load(dirpath, budget, legacy, paper_tpe=True):
    groups = {}
    for p in sorted(glob.glob(os.path.join(dirpath, "*_b%d.csv" % budget))):
        name = os.path.basename(p)
        m = re.match(r"(tpe10|tpe3|perturb|cmaes)_s(\d+)_b\d+\.csv$", name) or \
            re.match(r"(L\d)_r(\d+)_b\d+\.csv$", name)
        if not m:
            continue
        g = ARM2GROUP.get(m.group(1), m.group(1))
        rows = list(csv.DictReader(open(p, newline="")))
        if len(rows) < budget:
            print("  [skip incomplete] %s (%d/%d)" % (name, len(rows), budget))
            continue
        groups.setdefault(g, []).append((name, rows[:budget]))
    # The paper's TPE runs used exactly the B0 setup -> they ARE B0 unless B0 was rerun.
    legacy_sets = [] if ("B0" in groups or not paper_tpe) else [("arm2_s*.csv", "B0")]
    if legacy:   # paper LLM runs: prompt v1 ("21 variables" bug) -> kept as a separate group
        legacy_sets.append(("arm3_r*.csv", "L0-pilot"))
    for pat, g in legacy_sets:
        for p in sorted(glob.glob(os.path.join(DATA, "paper_runs", pat))):
            rows = list(csv.DictReader(open(p, newline="")))
            if len(rows) >= budget:
                groups.setdefault(g, []).append((os.path.basename(p), rows[:budget]))
    return groups


REF = None   # --ref: "beat" = reach >= REF (e.g. expert level) instead of > first point


def run_metrics(rows, budget):
    sc = np.array([float(r["score"]) for r in rows])
    nominal = sc[0]                               # every arm evaluates its start point first
    best = np.maximum.accumulate(sc)
    beat = (np.where(sc > nominal + EPS)[0] if REF is None
            else np.where(sc >= REF - EPS)[0])
    last = rows[-1]
    tok = sum(float(r.get("llm_tokens") or 0) for r in rows)
    return {"nominal": nominal, "curve": best, "best": best[-1],
            "first_beat": int(beat[0]) + 1 if len(beat) else budget, "event": int(len(beat) > 0),
            "n_beat": int(len(beat)),
            "n_invalid": int(float(last.get("n_invalid") or 0)),
            "n_failed": int(np.sum(sc <= -1e8)),
            "n_noband": int(np.sum((sc > -1e8) & (sc <= -0.5))),
            "wall_h": float(last["wall_s"]) / 3600.0, "tokens": tok}


def cliffs_delta(a, b):
    a = np.asarray(a)[:, None]; b = np.asarray(b)[None, :]
    return float((np.sum(a > b) - np.sum(a < b)) / (a.size * b.size))


def holm(pvals):
    idx = np.argsort(pvals); m = len(pvals); adj = np.empty(m); run = 0.0
    for rank, i in enumerate(idx):
        run = max(run, (m - rank) * pvals[i]); adj[i] = min(1.0, run)
    return adj


def logrank(t1, e1, t2, e2):
    """Two-sample log-rank test (right-censored). Returns (chi2, p)."""
    t = np.concatenate([t1, t2]); e = np.concatenate([e1, e2])
    grp = np.concatenate([np.zeros(len(t1)), np.ones(len(t2))])
    o_minus_e = 0.0; var = 0.0
    for tt in np.unique(t[e == 1]):
        at_risk = t >= tt; n = at_risk.sum(); n1 = (at_risk & (grp == 0)).sum()
        d = ((t == tt) & (e == 1)).sum(); d1 = ((t == tt) & (e == 1) & (grp == 0)).sum()
        o_minus_e += d1 - d * n1 / n
        if n > 1:
            var += d * (n1 / n) * (1 - n1 / n) * (n - d) / (n - 1)
    if var <= 0:
        return 0.0, 1.0
    chi2 = o_minus_e ** 2 / var
    return float(chi2), float(stats.chi2.sf(chi2, 1))


def km(times, events, budget):
    """Kaplan-Meier survival S(k) = P(not yet beaten nominal after k evals), k=0..budget."""
    times = np.asarray(times); events = np.asarray(events); s = 1.0; out = [1.0]
    for k in range(1, budget + 1):
        n = np.sum(times >= k); d = np.sum((times == k) & (events == 1))
        if n > 0:
            s *= 1 - d / n
        out.append(s)
    return np.array(out)


def boot_ci(curves, n=4000, seed=0):
    rng = np.random.default_rng(seed); c = np.asarray(curves)
    idx = rng.integers(0, len(c), size=(n, len(c)))
    means = c[idx].mean(axis=1)
    return np.percentile(means, 2.5, axis=0), np.percentile(means, 97.5, axis=0)


def fmt_med(v):
    q1, md, q3 = np.percentile(v, [25, 50, 75])
    return "%.4f [%.4f, %.4f]" % (md, q1, q3)


def summarize(groups, budget, outdir):
    M = {g: [run_metrics(rows, budget) for _, rows in runs] for g, runs in groups.items()}
    gs = [g for g in ORDER if g in M]
    noms = sorted(set(float(round(m["nominal"], 5)) for g in gs for m in M[g]))
    lines = ["# Supplementary results (budget = %d)" % budget, "",
             "Nominal score seen by the runs: %s (must be a single value)." % noms, "",
             "| Group | n | Final best, median [IQR] | Final best, mean ± sd | Beat nominal within budget |"
             " First beat, median (KM) | # evals beating nominal, mean | Free rejections, mean |"
             " No-band (J=-1) evals, mean | Wall h/run | LLM ktok/run |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    rows_csv = []
    for g in gs:
        ms = M[g]; b = [m["best"] for m in ms]
        t = [m["first_beat"] for m in ms]; e = [m["event"] for m in ms]
        s = km(t, e, budget); below = np.where(s <= 0.5)[0]
        med_fb = str(int(below[0])) if len(below) else ">%d" % budget
        rec = {"group": g, "label": LABEL[g], "n": len(ms),
               "best_median": float(np.median(b)), "best_mean": float(np.mean(b)),
               "best_sd": float(np.std(b, ddof=1)) if len(b) > 1 else 0.0,
               "success": "%d/%d" % (sum(e), len(e)), "first_beat_km_median": med_fb,
               "n_beat_mean": float(np.mean([m["n_beat"] for m in ms])),
               "invalid_mean": float(np.mean([m["n_invalid"] for m in ms])),
               "noband_mean": float(np.mean([m["n_noband"] for m in ms])),
               "failed_total": int(sum(m["n_failed"] for m in ms)),
               "wall_h_mean": float(np.mean([m["wall_h"] for m in ms])),
               "ktok_mean": float(np.mean([m["tokens"] for m in ms])) / 1000.0}
        rows_csv.append(rec)
        lines.append("| %s %s | %d | %s | %.4f ± %.4f | %s | %s | %.1f | %.1f | %.1f | %.2f | %.0f |"
                     % (g, LABEL[g], rec["n"], fmt_med(b), rec["best_mean"], rec["best_sd"],
                        rec["success"], med_fb, rec["n_beat_mean"], rec["invalid_mean"],
                        rec["noband_mean"], rec["wall_h_mean"], rec["ktok_mean"]))
    lines += ["", "First beat = first evaluation whose score exceeds the nominal; runs that never "
              "do are right-censored at the budget (not averaged in as %d+1)." % budget, ""]

    lines += ["## Planned comparisons", "",
              "| Family | A vs B | Final best: MWU p | Holm p | Cliff's δ (A>B) |"
              " First beat: log-rank p | Holm p | # beating nominal: MWU p | Holm p |",
              "|---|---|---|---|---|---|---|---|---|"]
    for fam in ("main", "ablation", "pilot"):
        pr = [(a, b) for f, a, b in PAIRS if f == fam and a in M and b in M]
        if not pr:
            continue
        p1, p2, p3, dl = [], [], [], []
        for a, b in pr:
            A = [m["best"] for m in M[a]]; B = [m["best"] for m in M[b]]
            p1.append(stats.mannwhitneyu(A, B, alternative="two-sided").pvalue
                      if (np.ptp(A + B) > 0) else 1.0)
            dl.append(cliffs_delta(A, B))
            NA = [m["n_beat"] for m in M[a]]; NB = [m["n_beat"] for m in M[b]]
            p3.append(stats.mannwhitneyu(NA, NB, alternative="two-sided").pvalue
                      if (np.ptp(NA + NB) > 0) else 1.0)
            p2.append(logrank(np.array([m["first_beat"] for m in M[a]]), np.array([m["event"] for m in M[a]]),
                              np.array([m["first_beat"] for m in M[b]]), np.array([m["event"] for m in M[b]]))[1])
        h1, h2, h3 = holm(np.array(p1)), holm(np.array(p2)), holm(np.array(p3))
        for i, (a, b) in enumerate(pr):
            lines.append("| %s | %s vs %s | %.4f | %.4f | %+.2f | %.4f | %.4f | %.4f | %.4f |"
                         % (fam, a, b, p1[i], h1[i], dl[i], p2[i], h2[i], p3[i], h3[i]))
    lines += ["", "|δ| < 0.147 negligible, < 0.33 small, < 0.474 medium, otherwise large "
              "(Romano et al. 2006). With n = 5 per group the smallest attainable two-sided "
              "MWU p is 0.0079 (n = 10: about 1e-4)."]
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, "summary_b%d.md" % budget), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    with open(os.path.join(outdir, "summary_b%d.csv" % budget), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_csv[0].keys())); w.writeheader(); w.writerows(rows_csv)
    with open(os.path.join(outdir, "per_run_b%d.csv" % budget), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "run", "best", "first_beat", "event", "n_beat", "n_invalid",
                    "n_noband", "n_failed", "wall_h", "tokens"])
        for g in gs:
            for (name, _), m in zip(groups[g], M[g]):
                w.writerow([g, name, m["best"], m["first_beat"], m["event"], m["n_beat"], m["n_invalid"],
                            m["n_noband"], m["n_failed"], round(m["wall_h"], 3), int(m["tokens"])])
    print("\n".join(lines))
    return M, gs


def figures(M, gs, budget, outdir, nominal, ref=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker
    plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.linewidth": 0.6,
                         "axes.edgecolor": "#555555", "axes.labelcolor": "#222222",
                         "xtick.color": "#444444", "ytick.color": "#444444",
                         "legend.frameon": False, "savefig.dpi": 600})
    k = np.arange(1, budget + 1)

    def finish(ax, fig, name, ylabel, xlabel="HF evaluations"):
        ax.set_xlabel(xlabel); ax.set_ylabel(ylabel)
        ax.grid(True, color="#e6e6e6", linewidth=0.5); ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(os.path.join(outdir, "%s_b%d.%s" % (name, budget, ext)))
        plt.close(fig)

    # (a) best-so-far, mean + 95% bootstrap CI
    fig, ax = plt.subplots(figsize=(3.5, 3.5))
    ax.axhline(nominal, color="#888888", linewidth=0.8, linestyle=(0, (1, 2)))
    ax.text(budget, nominal, " nominal" if ref is None else " start", va="center", ha="left",
            fontsize=7, color="#555555")
    if ref is not None:
        ax.axhline(ref, color="#888888", linewidth=0.8, linestyle=(0, (4, 2)))
        ax.text(budget, ref, " expert", va="center", ha="left", fontsize=7, color="#555555")
    for g in gs:
        c = np.array([m["curve"] for m in M[g]]); lo, hi = boot_ci(c)
        ax.fill_between(k, lo, hi, color=COLOR[g], alpha=0.15, linewidth=0)
        ax.plot(k, c.mean(axis=0), color=COLOR[g], linestyle=STYLE[g], linewidth=1.3,
                label=LABEL[g])
    ax.set_xlim(1, budget)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_ylim(nominal - 0.01, None)
    ax.legend(fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, handlelength=2.6)
    finish(ax, fig, "fig_best_so_far", "Best score so far")

    # (b) Kaplan-Meier: fraction of runs that have not yet beaten the nominal
    fig, ax = plt.subplots(figsize=(3.5, 3.3))
    for g in gs:
        s = km([m["first_beat"] for m in M[g]], [m["event"] for m in M[g]], budget)
        ax.step(np.arange(0, budget + 1), s, where="post", color=COLOR[g], linestyle=STYLE[g],
                linewidth=1.3, label=LABEL[g])
    ax.set_xlim(0, budget); ax.set_ylim(-0.03, 1.03)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.legend(fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, handlelength=2.6)
    finish(ax, fig, "fig_km_first_beat", "Runs not yet beating nominal" if ref is None
           else "Runs not yet at expert level")

    # (c) final best per run, strip + median tick
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    rng = np.random.default_rng(1)
    for i, g in enumerate(gs):
        b = np.array([m["best"] for m in M[g]])
        ax.scatter(i + rng.uniform(-0.12, 0.12, len(b)), b, s=14, color=COLOR[g],
                   edgecolor="white", linewidth=0.5, zorder=3)
        ax.plot([i - 0.25, i + 0.25], [np.median(b)] * 2, color="#222222", linewidth=1.2, zorder=4)
    ax.axhline(nominal, color="#888888", linewidth=0.8, linestyle=(0, (1, 2)))
    ax.set_xticks(range(len(gs)))
    ax.set_xticklabels([LABEL[g].replace(", ", ",\n").replace(" (", "\n(") for g in gs],
                       fontsize=6, rotation=0)
    finish(ax, fig, "fig_final_best", "Final best score", xlabel="")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.join(DATA, "supp_runs"))
    ap.add_argument("--budget", type=int, default=20)
    ap.add_argument("--legacy", action="store_true", help="include the original 5+5 pilot runs")
    ap.add_argument("--groups", default="", help="comma list to restrict tables/figures")
    ap.add_argument("--out", default=None, help="output dir (default <dir>/analysis)")
    ap.add_argument("--no-paper-tpe", action="store_true",
                    help="do not reuse the paper's TPE runs as B0 (use for --start hard runs)")
    ap.add_argument("--ref", type=float, default=None,
                    help="count a run as successful when it reaches >= REF (e.g. 0.98795 = "
                         "expert level) instead of when it beats its own first point")
    a = ap.parse_args()
    global REF
    REF = a.ref
    groups = load(a.dir, a.budget, a.legacy, paper_tpe=not a.no_paper_tpe)
    if a.groups:
        keep = set(a.groups.split(","))
        groups = {g: v for g, v in groups.items() if g in keep}
    if not groups:
        raise SystemExit("no complete runs with budget %d in %s" % (a.budget, a.dir))
    outdir = a.out or os.path.join(RESULTS, os.path.basename(os.path.normpath(a.dir)))
    M, gs = summarize(groups, a.budget, outdir)
    nominal = float(np.median([m["nominal"] for g in gs for m in M[g]]))
    figures(M, gs, a.budget, outdir, nominal, REF)
    print("\n[analysis] written to %s" % outdir)


if __name__ == "__main__":
    main()
