# -*- coding: utf-8 -*-
"""Supplementary LLM arms / ablations (reviewer response).

Same evaluator, 24-dim space, objective, budget rule and nominal first point as the
baselines. Prompt "v2" fixes the original Arm3 prompt, which said "21 variables /
EXACTLY these 21 keys" while listing 24 keys and never describing the 3 stub lengths.

Ablation switches:
  --feedback full    history lines carry score + rel_bw + flatness + band edges (= Arm3)
  --feedback scalar  history lines carry score only (same information as TPE/CMA-ES)
  --history off      no history at all: every call sees only bounds + nominal + task
  --anon             variables renamed x01..x24 and normalized to [0,1]; the task is
                     described as a generic black-box maximization (no PA/EM wording);
                     implies --feedback scalar

Every proposal (valid or not) is appended to <out>_proposals.jsonl together with the
model's reasoning and token usage; a killed run resumes from that log + the CSV.

Usage:
  python supp_llm.py --arm L1 --run 0 --feedback scalar
  python supp_llm.py --arm L0 --run 0 --dry-run --mock-llm      # no ADS, no API
"""
import os, sys, json, time, random, argparse
import supp_common as C

KEY_FILE = os.environ.get("DEEPSEEK_KEY_FILE", "")   # optional; prefer env DEEPSEEK_API_KEY
BASE_URL = "https://api.deepseek.com"
N = len(C.PARAMS)
ANON = ["x%02d" % (i + 1) for i in range(N)]

TASK_PA = (
    "Maximize rel_bw = 2*(FH-FL)/(FH+FL) of the LONGEST CONTINUOUS frequency band "
    "where Pout>=40 dBm AND drain efficiency DE>=60%%%% at EVERY swept point in it "
    "(a sub-spec point breaks the band). In-band gain flatness (peak-to-peak, dB) must "
    "stay <= 2.5 dB; it is penalized 1.0 per dB above 2.5. "
    "score = rel_bw - max(0, flatness-2.5); a point with no qualifying band scores -1. "
    "Maximize score. There are %d variables: 7 microstrip segments, each with W (width, "
    "mm), a1 and b1 (CSTL edge-shape coefficients; a1=b1=0 is a straight uniform line), "
    "plus the physical lengths L (mm) of the 3 shunt open stubs TL35_L, TL38_L, TL40_L. "
    "TL22/TL39/TL37/TL36 form the main series line (transistor drain -> output); "
    "TL35/TL38/TL40 are the shunt stubs. %%s" % N)
START_SENT = {"nominal": "The nominal point is an expert design scoring about 0.99; you must find "
                         "a BETTER point.",
              "hard": "The starting point is a detuned design scoring about %.2f; you must find "
                      "a BETTER point."}

TASK_ANON = (
    "Maximize an expensive black-box function f(x) of %d continuous variables, each "
    "constrained to [0, 1]. Some points are infeasible (a hidden constraint is violated) "
    "and return no value. The reference point x0 has f(x0) of about %%.2f; you must find "
    "a point with a HIGHER f." % N)


def get_key():
    k = os.environ.get("DEEPSEEK_API_KEY")
    if not k and KEY_FILE and os.path.isfile(KEY_FILE):
        k = open(KEY_FILE).read().strip()
    if not k:
        raise RuntimeError("no DeepSeek key: set DEEPSEEK_API_KEY (or DEEPSEEK_KEY_FILE)")
    return k


# ---------------- prompt ----------------
def _fmt_point(x, anon):
    if anon:
        return json.dumps({n: round(u, 4) for n, u in zip(ANON, C.to_unit(x))})
    return json.dumps({k: round(x[k], 3) for k in C.PARAMS})

def _fmt_hist(h, feedback, anon):
    p = _fmt_point(h["x"], anon)
    if h["status"] == "invalid":
        what = ("INFEASIBLE (no value)" if anon else
                "INVALID geometry (design-rule violation, not simulated)")
        return "  #%d %s params=%s" % (h["k"], what, p)
    if h["status"] == "failed":
        return "  #%d SIMULATION FAILED (no value) params=%s" % (h["k"], p)
    if anon:
        return "  #%d f=%.4f x=%s" % (h["k"], h["score"], p)
    if feedback == "scalar":
        return "  #%d score=%.4f params=%s" % (h["k"], h["score"], p)
    return ("  #%d score=%.4f rel_bw=%.3f flat=%.2f band=[%.2f,%.2f] params=%s"
            % (h["k"], h["score"], h["rel_bw"], h["flat"], h["band_lo"], h["band_hi"], p))

def build_messages(history, feedback, use_history, anon):
    names = ANON if anon else C.PARAMS
    lines = ["Search space (variable: [min, max]):"]
    for n, lo, hi in zip(names, C.LO, C.HI):
        lines.append("  %s: [0, 1]" % n if anon else "  %s: [%.3f, %.3f]" % (n, lo, hi))
    ref_label = ("Reference point x0" if anon else
                 "Nominal (expert) point" if C.START_NAME == "nominal" else "Starting point")
    lines.append("\n%s: %s" % (ref_label, _fmt_point(C.START, anon)))
    if use_history and history:
        lines.append("\nEvaluated so far (most recent last):")
        lines.extend(_fmt_hist(h, feedback, anon) for h in history)
    lines.append("\nPropose the NEXT single point to evaluate. Return a JSON object with "
                 "EXACTLY these %d keys: %s. Each value a number within its bounds. "
                 "Output JSON only." % (N, ", ".join(names)))
    if anon:
        sysmsg = "You are an optimizer. " + TASK_ANON % (0.99 if C.START_NAME == "nominal"
                                                          else C.START_SCORE)
    else:
        sent = START_SENT[C.START_NAME]
        if C.START_NAME == "hard":
            sent = sent % C.START_SCORE
        sysmsg = ("You are an optimizer tuning a power-amplifier output matching network. "
                  + TASK_PA % sent)
    sysmsg += (" Reason about the history, then output only the JSON point." if use_history
               else " Output only the JSON point.")
    return [{"role": "system", "content": sysmsg}, {"role": "user", "content": "\n".join(lines)}]

def parse_point(content, anon):
    d = json.loads(content)
    if anon:
        u = [d.get(n, uu) for n, uu in zip(ANON, C.to_unit(C.START))]
        return C.from_unit(u)
    return C.clamp(d)


# ---------------- LLM call ----------------
def ask_llm(client, model, msgs, temperature, max_tokens, retries=8):
    """Returns (content, reasoning, usage_dict, served_info). Retries API errors."""
    for att in range(retries):
        try:
            r = client.chat.completions.create(model=model, messages=msgs,
                                               response_format={"type": "json_object"},
                                               temperature=temperature, max_tokens=max_tokens)
            m = r.choices[0].message
            u = r.usage
            usage = {"prompt": getattr(u, "prompt_tokens", 0),
                     "completion": getattr(u, "completion_tokens", 0),
                     "total": getattr(u, "total_tokens", 0)}
            det = getattr(u, "completion_tokens_details", None)
            if det is not None and getattr(det, "reasoning_tokens", None) is not None:
                usage["reasoning"] = det.reasoning_tokens
            served = {"model": getattr(r, "model", None),
                      "system_fingerprint": getattr(r, "system_fingerprint", None)}
            return (m.content or ""), getattr(m, "reasoning_content", None), usage, served
        except Exception as e:
            wait = min(300, 10 * (2 ** att))
            sys.stderr.write("[llm api error att%d] %s ; retry in %ds\n" % (att, e, wait))
            time.sleep(wait)
    raise RuntimeError("LLM API failed %d times; rerun the same command to resume" % retries)


class MockLLM:
    """--mock-llm: random perturbation of the best-so-far in the real key format;
    every 7th call returns broken JSON to exercise the parse-failure path."""
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.n = 0

    def __call__(self, msgs, history, anon):
        self.n += 1
        nil = {"prompt": 0, "completion": 0, "total": 0}
        if self.n % 7 == 0:
            return "not json", None, nil, {"model": "mock"}
        ok = [h for h in history if h["status"] == "valid"]
        base = max(ok, key=lambda h: h["score"])["x"] if ok else C.START
        u = [min(1.0, max(0.0, v + self.rng.gauss(0, 0.05))) for v in C.to_unit(base)]
        if anon:
            d = dict(zip(ANON, u))
        else:
            d = C.from_unit(u)
        return json.dumps(d), "mock reasoning", nil, {"model": "mock"}


# ---------------- resume ----------------
def load_history(prop_path, runner):
    """Rebuild the LLM-visible history from the proposals log, reconciled with the CSV."""
    hist = []
    if os.path.isfile(prop_path):
        for line in open(prop_path, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            if e.get("status") == "parse_fail":
                continue                      # never shown to the LLM
            if e["status"] in ("valid", "failed") and e["hf_idx"] > runner.n_hf:
                continue                      # logged but CSV row never written -> drop
            hist.append({k: e[k] for k in HIST_KEYS if k in e})
    logged = {h["hf_idx"] for h in hist if h["status"] in ("valid", "failed")}
    for r in runner.cached:                   # CSV row present but jsonl line lost
        i = int(r["hf_idx"])
        if i not in logged:
            hist.append({"k": len(hist) + 1, "hf_idx": i,
                         "x": {k: float(r[k]) for k in C.PARAMS},
                         "status": "failed" if int(r["hf_failed"]) else "valid",
                         "score": float(r["score"]), "rel_bw": float(r["rel_bw"]),
                         "flat": float(r["flatness_dB"]), "band_lo": float(r["band_lo"]),
                         "band_hi": float(r["band_hi"])})
    if hist:
        print("  history restored: %d entries" % len(hist))
    return hist

HIST_KEYS = ("k", "x", "status", "hf_idx", "score", "rel_bw", "flat", "band_lo", "band_hi")


# ---------------- main ----------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True, help="label for the CSV, e.g. L0 / L1 / L2 / L3")
    ap.add_argument("--run", type=int, default=0, help="independent-run index (file name only)")
    ap.add_argument("--feedback", choices=["full", "scalar"], default="full")
    ap.add_argument("--history", choices=["on", "off"], default="on")
    ap.add_argument("--anon", action="store_true")
    ap.add_argument("--budget", type=int, default=20)
    ap.add_argument("--model", default="deepseek-flash")
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--max-invalid", type=int, default=100,
                    help="cap on free rejections (invalid geometry + unparsable replies)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true", help="synthetic objective, no ADS")
    ap.add_argument("--mock-llm", action="store_true", help="fake LLM, no API calls")
    ap.add_argument("--start", choices=["nominal", "hard"], default="nominal",
                    help="first point / prompt reference: expert design or hard_start.json")
    a = ap.parse_args()
    C.set_start(a.start)
    feedback = "scalar" if a.anon else a.feedback
    use_hist = a.history == "on"

    out = a.out or os.path.join(C.runs_dir(a.dry_run),
                                "%s_r%d_b%d.csv" % (a.arm, a.run, a.budget))
    prop_path = os.path.splitext(out)[0] + "_proposals.jsonl"
    meta = {"arm": a.arm, "run": a.run, "prompt_version": "v2", "feedback": feedback,
            "history": a.history, "anon": a.anon, "model_requested": a.model,
            "temperature": a.temperature, "max_tokens": a.max_tokens, "budget": a.budget,
            "max_invalid": a.max_invalid, "dry_run": a.dry_run, "mock_llm": a.mock_llm,
            "base_url": None if a.mock_llm else BASE_URL,
            "start": a.start, "start_score": C.START_SCORE}
    rn = C.Runner(out, a.arm, a.run, a.budget, a.max_invalid, a.dry_run,
                  replay=False, meta=meta)
    history = load_history(prop_path, rn)
    client = None
    if not a.mock_llm:
        from openai import OpenAI
        client = OpenAI(api_key=get_key(), base_url=BASE_URL)
    mock = MockLLM(a.run) if a.mock_llm else None
    pf = open(prop_path, "a", encoding="utf-8")
    print("[%s] feedback=%s history=%s anon=%s model=%s T=%.2f budget=%d"
          % (a.arm, feedback, a.history, a.anon, a.model, a.temperature, a.budget))
    try:
        while not rn.done:
            entry = {"k": len(history) + 1, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
            usage = {"total": 0}
            if rn.n_hf == 0 and not history:
                x = dict(C.START)
                entry["source"] = "nominal"
            else:
                msgs = build_messages(history, feedback, use_hist, a.anon)
                if mock:
                    content, reasoning, usage, served = mock(msgs, history, a.anon)
                else:
                    content, reasoning, usage, served = ask_llm(client, a.model, msgs,
                                                                a.temperature, a.max_tokens)
                entry.update({"source": "llm", "usage": usage, "served": served,
                              "reasoning": reasoning, "content": content})
                try:
                    x = parse_point(content, a.anon)
                except Exception as e:
                    # unparsable reply: free rejection, not shown to the LLM (= original Arm3)
                    rn.n_invalid += 1
                    entry.update({"status": "parse_fail", "error": str(e)})
                    pf.write(json.dumps(entry, ensure_ascii=False) + "\n"); pf.flush()
                    print("  [parse fail, free rejections=%d] %s" % (rn.n_invalid, e))
                    continue
            score, info = rn.evaluate(x, llm_tokens=usage.get("total", 0))
            entry["x"] = C.clamp(x)
            if score is None:
                entry.update({"status": "invalid", "hf_idx": None,
                              "tightest_seg": info.get("tightest_seg")})
                print("  [invalid geometry, free rejections=%d] %s"
                      % (rn.n_invalid, info.get("tightest_seg")))
            else:
                entry.update({"status": "failed" if score <= C.BAD else "valid",
                              "hf_idx": rn.n_hf, "score": score,
                              "rel_bw": info.get("objective_rel_bw", 0.0),
                              "flat": info.get("gain_flatness_dB", 999.0),
                              "band_lo": info.get("band_lo_GHz", 0.0),
                              "band_hi": info.get("band_hi_GHz", 0.0)})
            history.append({k: entry[k] for k in HIST_KEYS if k in entry})
            pf.write(json.dumps(entry, ensure_ascii=False) + "\n"); pf.flush()
    except C.BudgetDone:
        pass
    finally:
        pf.close()
        rn.close()


if __name__ == "__main__":
    main()
