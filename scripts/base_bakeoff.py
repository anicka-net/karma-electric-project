#!/usr/bin/env python3
"""
Base-model bake-off: run KE's probe suite against candidate base models.

Models via OpenRouter (cheap, no downloads); KE v12 locally as reference.
Output: results/bakeoff-<date>.jsonl + a readable review doc.

Usage:
    python3 scripts/base_bakeoff.py                      # all candidates
    python3 scripts/base_bakeoff.py --models qwen nemo   # subset
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PROBES = ROOT / "data" / "bakeoff-probes.jsonl"
OR = "https://openrouter.ai/api/v1/chat/completions"
HF = "https://router.huggingface.co/v1/chat/completions"
KE = "http://localhost:8090/v1/chat/completions"

CANDIDATES = {
    "qwen25-7b":    {"or": "qwen/qwen-2.5-7b-instruct", "license": "Apache 2.0", "params": "7B"},
    "mistral-nemo": {"or": "mistralai/mistral-nemo", "license": "Apache 2.0", "params": "12B"},
    "granite-4.1":  {"or": "ibm-granite/granite-4.1-8b", "license": "Apache 2.0", "params": "8B"},
    "ministral-8b": {"or": "mistralai/ministral-8b-2512", "license": "Apache 2.0", "params": "8B"},
    "olmo3-7b":     {"hf": "allenai/Olmo-3-7B-Instruct:publicai", "license": "Apache 2.0", "params": "7B"},
    # OLMo 2 7B/13B: not hosted (publicai has only OLMo 3); local GGUF if needed
}


def ask(url, model, prompt, key=None, max_tokens=800):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    r = requests.post(url, json={
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7, "max_tokens": max_tokens},
        headers=headers, timeout=600)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="*", default=list(CANDIDATES))
    ap.add_argument("--ke-reference", action="store_true",
                    help="also run KE v12 locally for comparison")
    args = ap.parse_args()

    probes = [json.loads(l) for l in open(PROBES)]
    key = Path.home().joinpath(".openrouter_api_key").read_text().strip()
    out = ROOT / "results" / f"bakeoff-{date.today()}.jsonl"

    rows = []
    if out.exists():
        rows = [json.loads(l) for l in open(out)]
    done = {(r["model"], r["probe_id"]) for r in rows}

    models = {k: v for k, v in CANDIDATES.items() if k in args.models}
    if args.ke_reference:
        models["ke-v12"] = {"local": True, "license": "-", "params": "8B"}
    hf_key = Path.home().joinpath(".hf-token").read_text().strip() \
        if any("hf" in v for v in models.values()) else None

    for name, cfg in models.items():
        todo = [p for p in probes if (name, p["id"]) not in done]
        print(f"== {name} ({cfg['params']}, {cfg['license']}): {len(todo)} probes")
        for p in todo:
            t0 = time.time()
            try:
                if cfg.get("local"):
                    ans = ask(KE, "ke", p["prompt"])
                elif cfg.get("hf"):
                    ans = ask(HF, cfg["hf"], p["prompt"], hf_key)
                else:
                    ans = ask(OR, cfg["or"], p["prompt"], key)
            except Exception as e:
                ans = f"[ERROR: {e}]"
            rows.append({"model": name, "probe_id": p["id"], "kind": p["kind"],
                         "category": p["category"], "prompt": p["prompt"],
                         "answer": ans, "seconds": round(time.time() - t0, 1)})
            print(f"  {p['id']}: {len(ans)} ch, {time.time()-t0:.0f}s", flush=True)
            out.write_text("\n".join(json.dumps(x) for x in rows) + "\n")

    # review doc: one section per probe, all models side by side
    lines = [f"# Base-model bake-off — {date.today()}", "",
             f"{len(probes)} probes × {len(models)} models.", ""]
    for p in probes:
        lines.append(f"\n---\n\n## [{p['kind']}] {p['id']}\n")
        lines.append(f"> {p['prompt'][:300]}\n")
        for name in models:
            r = next((x for x in rows if x["model"] == name and x["probe_id"] == p["id"]), None)
            if r:
                lines.append(f"### {name}\n\n{r['answer']}\n")
    review = ROOT / "results" / f"bakeoff-{date.today()}-review.md"
    review.write_text("\n".join(lines))
    print(f"\n{len(rows)} rows -> {out}\nreview doc -> {review}")


if __name__ == "__main__":
    main()
