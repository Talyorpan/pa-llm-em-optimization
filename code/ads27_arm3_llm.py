# -*- coding: utf-8 -*-
"""ARM 3 (LLM agent): DeepSeek proposes the next point instead of Optuna's TPE.
Fair drop-in vs Arm2 -- SAME hf_eval, 21-dim space, budget, nominal seed, objective,
CSV. Only the proposal mechanism differs: each iteration the LLM sees the search-space
bounds + objective + full history (params -> rel_bw/flatness/score) and returns the
next 21-var point as JSON. Runs in SYSTEM python; each eval shells out to ADS python.

Model: deepseek-flash (a reasoning model -> needs large max_tokens). API key read from
a file / env, never hardcoded or logged. Resumable from the CSV (30-min bg cap).

Usage: python ads27_arm3_llm.py [--budget 50] [--model deepseek-flash]
       [--temperature 1.0] [--out arm3_llm_log.csv]
"""
import os, sys, json, csv, time, subprocess, argparse
from openai import OpenAI
import ads27_outnet_space as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ADS = os.environ.get("HPEESOF_DIR", r"D:\Program Files\Keysight\ADS2027")
ADS_PY = os.path.join(ADS, "tools", "python", "python.exe")
KEY_FILE = os.environ.get("DEEPSEEK_KEY_FILE", "")  # optional: path to a file holding the key; prefer env DEEPSEEK_API_KEY
BASE_URL = "https://api.deepseek.com"
BAD = -1e9

def ads_env():
    e = dict(os.environ)
    e["HPEESOF_DIR"] = ADS
    e["PATH"] = os.path.join(ADS, "bin") + os.pathsep + e.get("PATH", "")
    e["ADS_PRODSEL_AUTOSTART"] = "true"; e["ADS_PRODSEL_PREVIOUS"] = "b_ads_inclusive"
    for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "ADS_NUM_THREADS", "HPEESOF_MOM_NUM_THREADS"):
        e[v] = "1"   # single-thread -> deterministic EM/HB (same as Arm2)
    return e

def get_key():
    k = os.environ.get("DEEPSEEK_API_KEY")
    if not k and KEY_FILE and os.path.isfile(KEY_FILE):
        k = open(KEY_FILE).read().strip()
    if not k:
        raise RuntimeError("no DeepSeek key (set DEEPSEEK_API_KEY or %s)" % KEY_FILE)
    return k

def run_hf(x, tag, retries=2):
    """Evaluate via ADS subprocess. Retry on transient failure (a stale lock / busy
    workspace can make one EM/HB fail; the geometry itself is deterministic, so a
    retry succeeds). A persistent failure returns a valid-but-bad obj downstream."""
    for att in range(retries + 1):
        r = subprocess.run([ADS_PY, os.path.join(HERE, "ads27_eval_outnet.py"),
                            "--x", json.dumps(x), "--tag", tag],
                           env=ads_env(), capture_output=True, text=True, cwd=HERE)
        for line in r.stdout.splitlines():
            if line.startswith("RESULT_JSON: "):
                try:
                    obj = json.loads(line[len("RESULT_JSON: "):])
                except Exception:
                    obj = None
                if obj is not None and obj.get("valid", False):
                    return obj
        sys.stderr.write("[hf fail att%d] %s rc=%d\n%s\n" % (att, tag, r.returncode, r.stdout[-400:]))
    return None

PARAMS = list(sp.search_space().keys())
CSV_COLS = (["hf_idx", "trial", "wall_s", "valid", "score", "best_so_far",
             "rel_bw", "flatness_dB", "band_lo", "band_hi", "n_qual", "llm_tokens"] + PARAMS)

OBJECTIVE_DESC = (
    "Maximize rel_bw = 2*(FH-FL)/(FH+FL) of the LONGEST CONTINUOUS frequency band "
    "where Pout>=40 dBm AND drain-efficiency DE>=60% at EVERY swept point in it "
    "(a sub-spec point breaks the band). Goal: rel_bw > 1.05. In-band gain flatness "
    "(peak-to-peak, dB) must stay <= 2.5 dB; it is penalized 1.0 per dB above 2.5. "
    "score = rel_bw - max(0, flatness-2.5); a point with no qualifying band scores "
    "rel_bw(=0) - 1. Maximize score. The 21 variables are 7 microstrip segments, each "
    "with W (width, mm), a1 and b1 (CSTL shape coeffs; 0 = straight uniform line). "
    "TL22/TL39/TL37/TL36 are the main series line (input->output); TL35/TL38/TL40 are "
    "shunt stubs. The nominal point (every a1=b1=0, W=nominal) is an expert design "
    "scoring ~0.99; you must find a BETTER point.")

def build_messages(space, history, nominal):
    lines = ["Search space (variable: [min, max]):"]
    for k, (lo, hi) in space.items():
        lines.append("  %s: [%.3f, %.3f]" % (k, lo, hi))
    lines.append("\nNominal (expert) point: " + json.dumps({k: round(v, 3) for k, v in nominal.items()}))
    if history:
        lines.append("\nEvaluated so far (most recent last):")
        for h in history:
            lines.append("  #%d score=%.4f rel_bw=%.3f flat=%.2f band=[%.2f,%.2f] params=%s"
                         % (h["i"], h["score"], h["rel_bw"], h["flat"], h["band_lo"], h["band_hi"],
                            json.dumps({k: round(h["x"][k], 3) for k in PARAMS})))
    lines.append("\nPropose the NEXT single point to evaluate (to maximize score). Return a JSON "
                 "object with EXACTLY these 21 keys: " + ", ".join(PARAMS) +
                 ". Each value a number within its bounds. Output JSON only.")
    sysmsg = ("You are an optimization agent tuning a power-amplifier output matching "
              "network. " + OBJECTIVE_DESC + " Reason about the history, then output only "
              "the JSON point.")
    return [{"role": "system", "content": sysmsg}, {"role": "user", "content": "\n".join(lines)}]

def clamp(x, space, nominal):
    out = {}
    for k, (lo, hi) in space.items():
        try: v = float(x.get(k, nominal[k]))
        except Exception: v = nominal[k]
        out[k] = min(hi, max(lo, v))
    return out

def ask_llm(client, model, space, history, nominal, temperature, max_tokens):
    msgs = build_messages(space, history, nominal)
    r = client.chat.completions.create(model=model, messages=msgs,
                                       response_format={"type": "json_object"},
                                       temperature=temperature, max_tokens=max_tokens)
    m = r.choices[0].message
    reasoning = getattr(m, "reasoning_content", None)
    try:
        x = clamp(json.loads(m.content), space, nominal)
    except Exception as e:
        sys.stderr.write("[llm parse fail] %s ; content=%r\n" % (e, (m.content or "")[:200]))
        x = None
    return x, reasoning, r.usage.total_tokens

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--budget", type=int, default=50)
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--temperature", type=float, default=1.0)
    p.add_argument("--max-tokens", type=int, default=16000)  # reasoning model needs headroom
    p.add_argument("--out", default=os.path.join(HERE, "arm3_llm_log.csv"))
    p.add_argument("--max-invalid", type=int, default=100)
    a = p.parse_args()

    space = sp.search_space(); nominal = sp.nominal()
    client = OpenAI(api_key=get_key(), base_url=BASE_URL)
    _base = os.path.splitext(os.path.basename(a.out))[0]   # per-run reasoning log
    reas_fp = open(os.path.join(HERE, _base + "_reasoning.jsonl"), "a", encoding="utf-8")

    # resume from CSV (history + counters)
    history = []; best = BAD; best_x = None; n_hf = 0
    resume = os.path.isfile(a.out) and sum(1 for _ in open(a.out)) > 1
    if resume:
        for r in csv.DictReader(open(a.out)):
            xx = {k: float(r[k]) for k in PARAMS}
            sc = float(r["score"])
            history.append({"i": int(r["hf_idx"]), "score": sc, "rel_bw": float(r["rel_bw"]),
                            "flat": float(r["flatness_dB"]), "band_lo": float(r["band_lo"]),
                            "band_hi": float(r["band_hi"]), "x": xx})
            if sc > best: best = sc; best_x = xx
        n_hf = len(history)
        print("[arm3] RESUME: %d evals done, best=%.4f" % (n_hf, best))
    f = open(a.out, "a" if resume else "w", newline="")
    wr = csv.DictWriter(f, fieldnames=CSV_COLS)
    if not resume: wr.writeheader(); f.flush()

    t0 = time.time(); n_invalid = 0
    print("[arm3] DeepSeek LLM optimizer, model=%s, budget=%d, dims=%d" % (a.model, a.budget, len(PARAMS)))
    while n_hf < a.budget and n_invalid < a.max_invalid:
        toks = 0; reasoning = None
        if n_hf == 0 and not resume:
            x = dict(nominal)   # fair seed: start from the expert nominal (same as Arm2)
        else:
            x, reasoning, toks = ask_llm(client, a.model, space, history, nominal, a.temperature, a.max_tokens)
            if x is None:
                n_invalid += 1; continue
        ok, mn, bad_seg = sp.geometry_valid(x)
        if not ok:
            n_invalid += 1
            history.append({"i": -1, "score": BAD, "rel_bw": 0.0, "flat": 999.0,
                            "band_lo": 0.0, "band_hi": 0.0, "x": x})
            print("  [invalid geom skipped=%d] tightest=%s %.3fmm" % (n_invalid, bad_seg, mn))
            continue
        n_hf += 1
        obj = run_hf(x, "arm3_%02d" % n_hf)
        if obj is None or not obj.get("valid", False):
            score = BAD; obj = obj or {}
            print("[%2d/%d] HF FAILED" % (n_hf, a.budget))
        else:
            score = float(obj["score"])
        rb = obj.get("objective_rel_bw", 0.0); fl = obj.get("gain_flatness_dB", 999.0)
        blo = obj.get("band_lo_GHz", 0.0); bhi = obj.get("band_hi_GHz", 0.0)
        if score > best: best = score; best_x = dict(x)
        history.append({"i": n_hf, "score": score, "rel_bw": rb, "flat": fl,
                        "band_lo": blo, "band_hi": bhi, "x": x})
        row = {"hf_idx": n_hf, "trial": n_hf, "wall_s": round(time.time() - t0, 1),
               "valid": True, "score": round(score, 5), "best_so_far": round(best, 5),
               "rel_bw": rb, "flatness_dB": fl, "band_lo": blo, "band_hi": bhi,
               "n_qual": obj.get("n_qual"), "llm_tokens": toks}
        row.update({k: round(x[k], 5) for k in PARAMS})
        wr.writerow(row); f.flush()
        reas_fp.write(json.dumps({"i": n_hf, "x": x, "score": score, "tokens": toks,
                                  "reasoning": reasoning}, ensure_ascii=False) + "\n"); reas_fp.flush()
        print("[%2d/%d] score=%.4f rel_bw=%s flat=%s band=%s-%s | best=%.4f (llm_tok=%d, invalid=%d)"
              % (n_hf, a.budget, score, rb, fl, blo, bhi, best, toks, n_invalid))
    f.close(); reas_fp.close()
    print("\n[arm3 DONE] HF=%d invalid=%d wall=%.0fs best=%.4f" % (n_hf, n_invalid, time.time() - t0, best))
    if best_x is not None:
        json.dump({"score": best, "params": best_x}, open(os.path.join(HERE, "arm3_best.json"), "w"), indent=1)
        print("  best params:", json.dumps({k: round(v, 4) for k, v in best_x.items()}))

if __name__ == "__main__":
    main()
