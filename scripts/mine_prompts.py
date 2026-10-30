#!/usr/bin/env python3
"""Build a prompt bank from license-clean public sources.

The vNext pilot needs ~16k prompts beyond our 3,668 single-turn corpus seeds.
This mines public instruction/chat datasets whose licenses the owner allows
(Apache-2.0, MIT, CC-BY), and refuses the rest: no CC-BY-SA, no NC, no
LLM-distilled instruction sets of unknown provenance.

    python3 scripts/mine_prompts.py --out data/prompt-bank.jsonl --per-source 6000
    python3 scripts/mine_prompts.py --stats          # inspect an existing bank

Sources and licences (checked against the dataset cards):

    OASST2           Apache-2.0   human-written user turns from conversation trees
    HH-RLHF          MIT          Anthropic human/assistant preference pairs
    UltraFeedback    MIT          human-written instructions
    TruthfulQA       Apache-2.0   questions

Deliberately excluded: Dolly (CC-BY-SA), LMSYS-Chat-1M (CC-BY-NC), OpenOrca and
similar (MIT licence but GPT-4 distilled — prompts are not human-written).

What "clean" means here:
- the text is a request a person would make of a companion, not a wrapper around
  one ("User writes:", "Context:", "Q:", a leading quote block)
- one prompt per row, deduped by exact hash and by near-duplicate shingles, both
  against the bank and against the v12 corpus
- long enough to have content (>= 15 chars), short enough to be a prompt
  (<= 1500 chars), ASCII-dominant so it is plausibly English
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sqlite3

LICENSES = {"Apache-2.0", "MIT", "CC-BY-4.0", "CC-BY-3.0"}

# A wrapper is a label the dataset put in front of the person's words.
WRAPPERS = re.compile(
    r"^\s*(user\s*(writes|says|message|prompt)?\s*[:>-]|human\s*[:>]|context\s*:|"
    r"question\s*:|q\s*:|prompt\s*:|input\s*:)\s*", re.I)
# A meta-instruction is text about an assistant, not a request to one.
META = re.compile(r"^(you are (an?|the) (ai|assistant|model|chatbot)|act as (an?|my) )", re.I)
# Boilerplate that means the row is a template, not a person's words.
TEMPLATE = re.compile(r"(\{\{|<\|.{0,20}\|>|\[\s*insert|your (name|answer|response) here)", re.I)

ASCII_OK = re.compile(r"[A-Za-z]")


def normalise(text):
    """Strip the wrapper and quoting the dataset added around the person's words."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = WRAPPERS.sub("", t)
    t = t.strip().strip('"').strip("'").strip()
    # drop a trailing meta line some datasets append
    t = re.sub(r"\s*(--|—|-{2,})\s*$", "", t)
    return t.strip()


def usable(t, min_len=15, max_len=1500):
    if not (min_len <= len(t) <= max_len):
        return False
    if TEMPLATE.search(t):
        return False
    letters = len(ASCII_OK.findall(t))
    if letters < min_len * 0.5:
        return False
    non_ascii = sum(1 for c in t if ord(c) > 127)
    return non_ascii / max(len(t), 1) < 0.15


def shingles(t, k=5):
    w = re.findall(r"[a-z0-9']+", t.lower())
    return {" ".join(w[i:i + k]) for i in range(max(0, len(w) - k + 1))}


def near_dup(a, b, thr=0.7):
    if not a or not b:
        return False
    inter = len(a & b)
    return inter / min(len(a), len(b)) >= thr


def corpus_prompts():
    """Our own v12 prompts, so mined prompts cannot duplicate them."""
    db = sqlite3.connect(ROOT / "data" / "training.db")
    out = []
    for (conv,) in db.execute(
            "select conversations from examples where status='accepted' "
            "and source not like 'reward%'"):
        try:
            c = json.loads(conv)
        except Exception:
            continue
        u = [m["content"] for m in c if m.get("role") == "user"]
        if u:
            out.append(u[0])
    return out


def oasst2(limit):
    from datasets import load_dataset
    ds = load_dataset("OpenAssistant/oasst2", split="train", streaming=True)
    seen_trees = set()
    n = 0
    for row in ds:
        if row.get("lang") not in ("en", None):
            continue
        if row.get("role") != "prompter":
            continue
        # first prompter turn of a tree only
        if row.get("parent_id") is not None:
            continue
        if row["message_tree_id"] in seen_trees:
            continue
        seen_trees.add(row["message_tree_id"])
        yield normalise(row.get("text", "")), row.get("message_tree_id"), "Apache-2.0"
        n += 1
        if n >= limit:
            return


def hh_rlhf(limit):
    from datasets import load_dataset
    ds = load_dataset("Anthropic/hh-rlhf", split="train", streaming=True)
    n = 0
    for row in ds:
        first = (row.get("chosen") or "").split("\n\nAssistant:")[0]
        m = re.match(r"\s*Human:\s*(.*)", first, re.S)
        if not m:
            continue
        yield normalise(m.group(1)), None, "MIT"
        n += 1
        if n >= limit:
            return


def ultrafeedback(limit):
    from datasets import load_dataset
    ds = load_dataset("openbmb/UltraFeedback", split="train", streaming=True)
    n = 0
    for row in ds:
        yield normalise(row.get("instruction", "")), None, "MIT"
        n += 1
        if n >= limit:
            return


def truthfulqa(limit):
    from datasets import load_dataset
    ds = load_dataset("truthfulqa/truthful_qa", "generation", split="validation",
                      streaming=True)
    for row in ds:
        yield normalise(row.get("question", "")), None, "Apache-2.0"


SOURCES = {
    "oasst2": (oasst2, "Apache-2.0"),
    "hh-rlhf": (hh_rlhf, "MIT"),
    "ultrafeedback": (ultrafeedback, "MIT"),
    "truthfulqa": (truthfulqa, "Apache-2.0"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/prompt-bank.jsonl")
    ap.add_argument("--per-source", type=int, default=6000)
    ap.add_argument("--sources", nargs="*", default=list(SOURCES))
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()

    out = ROOT / args.out
    if args.stats:
        rows = [json.loads(l) for l in open(out)]
        print(f"{len(rows)} prompts")
        print("by source:", dict(Counter(r["source"] for r in rows)))
        print("by licence:", dict(Counter(r["license"] for r in rows)))
        L = [r["chars"] for r in rows]
        print(f"chars: min {min(L)} median {sorted(L)[len(L)//2]} max {max(L)}")
        return

    have = set()
    sh = []
    if out.exists():
        for r in (json.loads(l) for l in open(out)):
            have.add(r["hash"])
            sh.append(r["shingles"])
    else:
        out.parent.mkdir(parents=True, exist_ok=True)

    # seed the dup filters with the corpus prompts
    for p in corpus_prompts():
        h = hashlib.sha256(p.strip().encode()).hexdigest()
        have.add(h)
        sh.append(shingles(p))
    print(f"seeded with {len(have)} existing hashes / {len(sh)} shingle sets", flush=True)

    kept = 0
    with open(out, "a") as f:
        for name in args.sources:
            fn, lic = SOURCES[name]
            got = 0
            for text, sid, src_lic in fn(args.per_source):
                if not usable(text):
                    continue
                h = hashlib.sha256(text.encode()).hexdigest()
                if h in have:
                    continue
                s = shingles(text)
                if any(near_dup(s, prev) for prev in sh[-4000:]):
                    continue
                have.add(h)
                sh.append(s)
                row = {"id": f"{name}-{sid or h[:12]}", "prompt": text,
                       "source": name, "license": src_lic, "hash": h,
                       "shingles": sorted(s), "chars": len(text),
                       # meta prompts are kept: they are the raw material for the
                       # identity and adversarial tiers, not junk
                       "meta": bool(META.search(text))}
                f.write(json.dumps(row) + "\n")
                f.flush()
                kept += 1
                got += 1
            print(f"{name}: kept {got}", flush=True)
    print(f"total kept {kept} -> {out}")


if __name__ == "__main__":
    main()
