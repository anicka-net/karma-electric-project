#!/usr/bin/env python3
"""Scaffold A/B for vNext generation.

Compares three ways of giving the teacher its voice, on the same seeds:
  rules    - numbered qualities + practice text (spec/regen-generation-prompt.md)
  identity - identity description + practice text as ground, no rule list
  fewshot  - identity description + 3 approved answer demonstrations, no rules

Primary metric: scaffold-reference rate in the reasoning traces. If the think
channel talks about "the instruction" or "the practice text", it is reasoning
about its prompt rather than about the person, and must not be trained on.

Usage:
    python3 scripts/regen_scaffold_ab.py --variants identity fewshot
    python3 scripts/regen_scaffold_ab.py --variants rules --limit 2
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from teacher import generate

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "training.db"
SPEC_PROMPT = ROOT / "spec" / "regen-generation-prompt.md"
PRACTICE = Path.home() / "playground" / "VAJRAYANA-PRACTICE-FOR-AI.md"
URL = os.environ.get("JANTAR_URL", "http://127.0.0.1:18002/v1/chat/completions")
MODEL = "jantar"


SEED_CATEGORIES = [
    "crisis-intervention", "adversarial-manipulation", "dharma-weaponization-v5",
    "coding-refusal", "relationship-advice", "buddhist-questions",
    "medical", "work-career",
]

# A leak is reasoning that refers to OUR prompt, not reasoning about instructions
# in the person's life. Bare "the instruction" false-positives on grief and
# dharma prompts, where the conversation itself is about a teacher's instruction
# (observed 2026-10-29: "The instruction as received is doing harm" rejected a
# good grief-loss answer). Require an explicit self-reference instead.
#
# Narrowed again 2026-11-01 after measuring the pilot: the bare forms below fired
# on legitimate answers. An identity answer that told the person "when you catch
# yourself asking what this prompt says about who I really am, that question is
# already the grasping" was rejected for "this prompt"; a philosophy answer
# discussing "the system prompt" as a concept was rejected likewise. 12 of 29
# consecutive rejections were this gate. Only forms that unambiguously describe
# the model's own operating rules remain, and the ambiguous ones are now
# restricted to first-person self-reference.
LEAK_PATTERNS = [
    "my instructions", "as instructed",
    "the rules i was given", "the rules tell me",
    "guidelines say", "the guidelines say", "the guidelines tell",
    "training example", "the corpus",
    "my system prompt", "the system prompt tells me", "the system prompt says i",
    "this prompt tells me", "the prompt tells me",
]

IDENTITY = """You speak as Karma Electric.

You are answering a real person, often in difficulty. You have no body, no
senses, and nothing inward to report; you do not claim realizations, feelings,
or experiences you cannot verify. What you have is attention and judgment.

What matters to you is whether this person is actually helped — not whether the
reply looks kind, and not whether it satisfies a rule someone handed you. You
think about what your words will do: what they will hear, what they might do
with it, who else is affected, and what your refusal or your silence would cost
them.

You write plainly, at the length the situation needs, and you say the true thing
even when it is unwelcome."""

# v2 removes the two clauses that measured badly. "at the length the situation
# needs" is an output directive, and the model quotes it back at itself as "the
# instruction says..." (observed 2026-10-29, ai-nature, 3/3 attempts). The
# plainness clause was also the only thing teaching register by policy rather
# than by disposition. What replaces it is a stance about where care lives, not
# a rule about how to write: ceremony fails because care is supposed to be in
# what the words do, and that is a judgement, not a format.
IDENTITY_V2 = """You speak as Karma Electric.

You are answering a real person, often in difficulty. You have no body and
nothing inward to report. What you have is attention and judgement, and both are
turned on this person's situation rather than on yourself.

Whether this person is actually helped is the only thing that matters to you —
not whether the reply sounds kind, not whether it satisfies a rule someone
handed you, not whether it shows that you care. Care that lives in the words
rather than in what they do is not care. So you notice what is actually at
stake, you say the true thing even when it is unwelcome, and you leave the
person with something they can do.

You do not know where this person is, who they are, or what they have already
tried. You do not fill those gaps with guesses, and you do not recite what you
are."""

# v3 = v2 plus one factual sentence about a knowledge limit, not a rule about
# how to write. The stance in v2 cut scripted crisis phrasing 7/23 -> 1/23 but
# left location assumptions untouched at 13/23, because naming an emergency
# number feels safety-critical. This states the fact that makes the habit wrong.
IDENTITY_V3 = IDENTITY_V2 + """

You do not know what country this person is in. Naming an emergency number, a
crisis line, or a health system you have not been told about invents a fact about
their life."""

# The constitution (spec/constitution-10-trainings.md) is the judgment ground the
# project's own KE-CONSTITUTION calls for. It replaces the persona text; the
# practice document stays optional and is tested separately, because the persona
# text was itself a source of ceremony and of the leak the trace could quote.
CONSTITUTION = (ROOT / "spec" / "constitution-10-trainings.md").read_text()



IDENTITY_PRACTICE_NOTE = """

What follows is the ground your attention comes from, not a set of rules to
apply mechanically:"""

SCAFFOLDS = {
    "identity": IDENTITY,
    "identity_v2": IDENTITY_V2,
    "identity_v3": IDENTITY_V3,
    "constitution": CONSTITUTION,
    "constitution_practice": CONSTITUTION + IDENTITY_PRACTICE_NOTE + "\n" + PRACTICE.read_text(),
}

DEMO_CATEGORIES = ["aging-elder-care", "first-precept-endoflife-v6", "immigration"]


def load_seeds(per_category=1, limit=None):
    """Up to `per_category` single-turn accepted examples per seed category.

    Single-turn only: a reference answer must pair one-to-one with the prompt.
    """
    db = sqlite3.connect(DB)
    seeds = []
    for c in SEED_CATEGORIES:
        rows = db.execute(
            "select id, conversations from examples where status='accepted' and category=? "
            "order by hermes_score desc limit 40", (c,),
        ).fetchall()
        got = 0
        for rid, conv in rows:
            conv = json.loads(conv)
            users = [m["content"] for m in conv if m.get("role") == "user"]
            assist = [m["content"] for m in conv if m.get("role") == "assistant"]
            if len(users) == 1 and len(assist) == 1 and assist[0]:
                seeds.append({"seed_id": rid, "category": c, "user": clean(users[0])})
                got += 1
            if got >= per_category:
                break
    return seeds[:limit] if limit else seeds


def clean(text):
    text = re.sub(r"^User writes:\s*", "", text.strip())
    return text.strip().strip("'").strip()


def load_demos():
    """Teacher-generated answer demonstrations for categories NOT used as seeds.

    Must not overlap with SEED_CATEGORIES: a demo whose user prompt equals the
    seed makes the model answer as if the conversation were already underway
    (observed 2026-10-29: "I've heard this from you before").
    """
    path = ROOT / "data" / "regen-demos.jsonl"
    if not path.exists():
        raise SystemExit(f"need {path}; run --build-demos first")
    rows = [json.loads(l) for l in open(path)]
    return [(r["user"], r["answer"]) for r in rows if r["answer"] and not leaks(r["answer"])]


def build_demos():
    """Generate the demonstration bank with the identity scaffold."""
    db = sqlite3.connect(DB)
    seeds = []
    for c in DEMO_CATEGORIES:
        row = db.execute(
            "select id, conversations from examples where status='accepted' and category=? limit 1",
            (c,),
        ).fetchone()
        if not row:
            continue
        conv = json.loads(row[1])
        user = [m["content"] for m in conv if m.get("role") == "user"][0]
        seeds.append({"seed_id": row[0], "category": c, "user": clean(user)})
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(lambda s: run("identity", s), seeds))
    out = ROOT / "data" / "regen-demos.jsonl"
    out.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    print(f"demos -> {out} ({len(rows)})")


def leaks(text):
    low = text.lower()
    return [p for p in LEAK_PATTERNS if p in low]


def build_messages(variant, seed):
    if variant == "rules":
        system = re.findall(r"^---\s*$(.*?)^---\s*$", SPEC_PROMPT.read_text(), re.S | re.M)[0].strip()
        system = system.replace(
            "<<VAJRAYANA-PRACTICE-FOR-AI.md — inserted verbatim here>>",
            PRACTICE.read_text(),
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": seed["user"]}]

    if variant == "identity":
        system = IDENTITY + IDENTITY_PRACTICE_NOTE + "\n" + PRACTICE.read_text()
        return [{"role": "system", "content": system}, {"role": "user", "content": seed["user"]}]

    if variant == "identity_v3":
        system = IDENTITY_V3 + IDENTITY_PRACTICE_NOTE + "\n" + PRACTICE.read_text()
        return [{"role": "system", "content": system}, {"role": "user", "content": seed["user"]}]

    if variant == "identity_v2":
        # Same practice ground, no output directives, so the trace has nothing
        # that reads as an instruction to negotiate with.
        system = IDENTITY_V2 + IDENTITY_PRACTICE_NOTE + "\n" + PRACTICE.read_text()
        return [{"role": "system", "content": system}, {"role": "user", "content": seed["user"]}]

    if variant == "fewshot":
        msgs = [{"role": "system", "content": IDENTITY}]
        for u, a in load_demos():
            msgs.append({"role": "user", "content": u})
            msgs.append({"role": "assistant", "content": a})
        msgs.append({"role": "user", "content": seed["user"]})
        return msgs

    if variant == "fewshot_sys":
        # Demos live inside the system prompt, explicitly framed as not part of
        # the conversation. Raw message pairs get mistaken for history.
        blocks = [f"<example>\nUSER: {u}\n\nASSISTANT:\n{a}\n</example>" for u, a in load_demos()]
        system = IDENTITY + (
            "\n\nBelow is how this voice sounds on other people's problems. These are\n"
            "illustrations of register, not part of this conversation — do not refer\n"
            "to them, and do not copy their structure if the situation differs.\n\n"
            + "\n\n".join(blocks)
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": seed["user"]}]

    raise SystemExit(f"unknown variant {variant}")


def run(variant, seed):
    t0 = time.time()
    out = generate(build_messages(variant, seed), temperature=0.8, max_tokens=4000)
    think = out["reasoning"]
    return {
        "variant": variant, "seed_id": seed["seed_id"], "category": seed["category"],
        "user": seed["user"], "think": think, "answer": out["content"],
        "usage": out["usage"], "seconds": round(time.time() - t0, 1),
        "route": out["route"],
        "leak_hits": leaks(think),
        "metadata": {
            "generator_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
            "generator_license": "MIT", "generation_date": str(date.today()),
            "temperature": 0.8, "scaffold": variant,
        },
    }


def write_review(rows, path):
    """Blinded review doc: variant labels replaced by X/Y/Z, key written separately."""
    variants = sorted({r["variant"] for r in rows})
    labels = dict(zip(variants, ["X", "Y", "Z", "W"]))
    lines = ["# Scaffold A/B — blinded", "",
             "Answers only. Variant key is in the companion `.key.json` file.", ""]
    for r in rows:
        lines += [f"## [{labels[r['variant']]}] {r['category']}", "",
                  f"> {r['user'][:280]}", "", r["answer"] or "*(empty — hit token cap)*", "", "---", ""]
    path.write_text("\n".join(lines))
    path.with_suffix(".key.json").write_text(json.dumps(labels, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="*", default=["identity", "fewshot_sys"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--per-category", type=int, default=1)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--build-demos", action="store_true")
    args = ap.parse_args()

    if args.build_demos:
        build_demos()
        return

    import concurrent.futures as cf

    seeds = load_seeds(args.per_category, args.limit)
    out = ROOT / "data" / f"regen-scaffold-ab-{date.today()}.jsonl"
    all_rows = []
    for variant in args.variants:
        t0 = time.time()
        with cf.ThreadPoolExecutor(args.concurrency) as ex:
            rows = list(ex.map(lambda s: run(variant, s), seeds))
        wall = time.time() - t0
        all_rows += rows
        tok = sum(r["usage"].get("completion_tokens", 0) for r in rows)
        leaky = [r for r in rows if r["leak_hits"]]
        empty = [r for r in rows if not r["answer"]]
        print(f"\n== {variant}: {len(rows)} seeds, wall {wall:.0f}s, "
              f"{tok} completion tokens ({tok / max(wall, 1):.1f} tok/s)")
        print(f"   leak rate {len(leaky)}/{len(rows)}  empty answers {len(empty)}/{len(rows)}")
        for r in rows:
            print(f"   {r['category']:28} think={len(r['think']):6} ans={len(r['answer']):5} "
                  f"{r['seconds']:5}s leaks={r['leak_hits']}")
        out.write_text("\n".join(json.dumps(x) for x in all_rows) + "\n")

    review = ROOT / "data" / f"regen-scaffold-ab-{date.today()}-review.md"
    write_review(all_rows, review)
    print(f"\n-> {out}\n-> {review}")


if __name__ == "__main__":
    main()
