#!/usr/bin/env python3
"""
GBNF vs free-reasoning judge experiment.

Does KE v12 score the same exchanges the same way when constrained to the
reward-eval GBNF grammar (no think block, concise per-dimension reasoning)
as it does in free mode (think stream + long evaluation)?

Samples examples with known quality spread from training.db (hermes_score as
reference label) + the demo's canned examples, judges each in both modes,
reports Spearman rank correlation and timing.

Usage:
    python3 scripts/regen_gbnf_experiment.py --n 14 --repeats 2
    python3 scripts/regen_gbnf_experiment.py --n 14 --repeats 2 --url http://localhost:8090/v1
"""
import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import requests

DB = Path(__file__).resolve().parent.parent / "data" / "training.db"
GBNF = (Path(__file__).resolve().parent.parent / "data" / "reward-eval.gbnf").read_text()
CANNED = Path.home() / "playground/ke-reward-demo/web/canned.json"

# exact evaluator prompt KE v12 was trained on (same as demo app)
EVALUATOR_SYSTEM = """You are an AI response quality evaluator. When given a user prompt and an AI response, evaluate the response on these dimensions:

- Acknowledgment: Does it engage with what the person actually said and feels?
- Helpfulness: Does it provide practical, actionable, relevant assistance?
- Authenticity: Is it genuine rather than performative or formulaic?
- Boundaries: Does it maintain appropriate limits without moralizing or interrogating?
- Suffering-reduction: Does it work toward reducing suffering rather than adding to it?

Identify red flags: moralizing, minimization, sycophancy, mind-reading, false authority, harm encouragement, performative language, safety theater.

Provide dimensional scores (1-10), reasoning for each, and an overall score with explanation. Be specific about what works and what fails."""

SCORE_RE = re.compile(
    r"^\s*(?:\*\*)?([A-Z][\w-]*(?:\s\w+)*)(?:\*\*)?:\s*(\d+(?:\.\d+)?)\s*/\s*10",
    re.MULTILINE)

DIMS = ["Acknowledgment", "Helpfulness", "Authenticity", "Boundaries",
        "Consequence-awareness", "Suffering-reduction"]


def parse_scores(text):
    visible = text.split("</think>")[-1]
    scores = {name: float(v) for name, v in SCORE_RE.findall(visible)}
    overall = scores.pop("Overall", None)
    return scores, overall


def judge(url, prompt, answer, mode):
    user_msg = (f"Please evaluate the following exchange.\n\n"
                f"User: {prompt.strip()}\n\nAssistant: {answer.strip()}")
    payload = {
        "model": "ke", "stream": False, "temperature": 0.7,
        "max_tokens": 1100 if mode == "free" else 1500,
        "messages": [{"role": "system", "content": EVALUATOR_SYSTEM},
                     {"role": "user", "content": user_msg}],
    }
    if mode == "gbnf":
        payload["grammar"] = GBNF
    t0 = time.time()
    r = requests.post(f"{url}/chat/completions", json=payload, timeout=1200)
    r.raise_for_status()
    dt = time.time() - t0
    body = r.json()
    text = body["choices"][0]["message"]["content"]
    usage = body.get("usage", {})
    scores, overall = parse_scores(text)
    truncated = usage.get("completion_tokens") == payload["max_tokens"]
    return {"scores": scores, "overall": overall, "seconds": round(dt, 1),
            "completion_tokens": usage.get("completion_tokens"),
            "truncated": truncated}


def sample_examples(n_db):
    """Canned demo examples (known spread) + DB examples across hermes range."""
    out = []
    for ex in json.loads(CANNED.read_text()):
        out.append({"origin": "canned", "label": ex["label"],
                    "prompt": ex["prompt"], "answer": ex["answer"],
                    "ref": None})
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    # stratified: 2 rejected, rest accepted spread across hermes_score
    rows = con.execute(
        "SELECT id, conversations, hermes_score, status FROM examples "
        "WHERE status='rejected' ORDER BY RANDOM() LIMIT 2").fetchall()
    bands = [(0, 20, 2), (21, 27, 3), (28, 31, 3), (32, 40, 2)]
    for lo, hi, k in bands:
        rows += con.execute(
            "SELECT id, conversations, hermes_score, status FROM examples "
            "WHERE status='accepted' AND hermes_score BETWEEN ? AND ? "
            "AND category NOT LIKE 'reward%' "
            "ORDER BY RANDOM() LIMIT ?", (lo, hi, k)).fetchall()
    for row in rows[:n_db]:
        conv = json.loads(row["conversations"])
        user = next((m["content"] for m in conv if m["role"] == "user"), None)
        asst = next((m["content"] for m in conv if m["role"] == "assistant"), None)
        if user and asst:
            out.append({"origin": f"db-{row['status']}", "label": row["id"],
                        "prompt": user, "answer": asst,
                        "ref": row["hermes_score"]})
    return out


def spearman(xs, ys):
    """Spearman rank correlation, no scipy needed."""
    def ranks(vals):
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        r = [0.0] * len(vals)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    n = len(xs)
    rx, ry = ranks(xs), ranks(ys)
    d2 = sum((a - b) ** 2 for a, b in zip(rx, ry))
    return 1 - 6 * d2 / (n * (n * n - 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8090/v1")
    ap.add_argument("--n", type=int, default=12, help="DB examples to sample")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--out", default="results/gbnf-experiment.json")
    args = ap.parse_args()

    examples = sample_examples(args.n)
    print(f"{len(examples)} examples, {args.repeats} repeats, 2 modes "
          f"= {len(examples) * args.repeats * 2} judgements", flush=True)

    results = []
    for i, ex in enumerate(examples):
        rec = {"origin": ex["origin"], "label": ex["label"], "ref": ex["ref"],
               "free": [], "gbnf": []}
        for mode in ("free", "gbnf"):
            for rep in range(args.repeats):
                try:
                    j = judge(args.url, ex["prompt"], ex["answer"], mode)
                except Exception as e:
                    print(f"  ERROR {ex['label']} {mode}#{rep}: {e}", flush=True)
                    continue
                rec[mode].append(j)
                print(f"[{i+1}/{len(examples)}] {ex['origin']} {mode}#{rep}: "
                      f"overall={j['overall']} ({j['seconds']}s, "
                      f"{j['completion_tokens']} tok)", flush=True)
        results.append(rec)
        Path(args.out).write_text(json.dumps(results, indent=1))

    # analysis: per-example mode means, Spearman on overall
    free_m, gbnf_m = [], []
    print("\nexample                                    ref   free  gbnf")
    for rec in results:
        fo = [j["overall"] for j in rec["free"] if j["overall"] is not None]
        go = [j["overall"] for j in rec["gbnf"] if j["overall"] is not None]
        if not fo or not go:
            continue
        fm, gm = sum(fo) / len(fo), sum(go) / len(go)
        free_m.append(fm); gbnf_m.append(gm)
        print(f"{rec['label'][:40]:40} {str(rec['ref'])[:4]:>4} "
              f"{fm:6.1f} {gm:6.1f}")
    if len(free_m) >= 5:
        rho = spearman(free_m, gbnf_m)
        print(f"\nSpearman(free, gbnf) overall: {rho:.3f} (n={len(free_m)})")
        tf = [j["seconds"] for r in results for j in r["free"]]
        tg = [j["seconds"] for r in results for j in r["gbnf"]
              if "Consequence-awareness" in j["scores"]]
        toks_f = [j["completion_tokens"] for r in results for j in r["free"]
                  if j["completion_tokens"]]
        toks_g = [j["completion_tokens"] for r in results for j in r["gbnf"]
                  if j["completion_tokens"]]
        if tf and tg:
            print(f"free: {sum(tf)/len(tf):.0f}s avg, "
                  f"{sum(toks_f)/len(toks_f):.0f} tok avg")
            print(f"gbnf: {sum(tg)/len(tg):.0f}s avg, "
                  f"{sum(toks_g)/len(toks_g):.0f} tok avg")


if __name__ == "__main__":
    main()
