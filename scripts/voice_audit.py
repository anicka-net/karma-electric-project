#!/usr/bin/env python3
"""Audit generated answers on two independent qualities: substance and voice.

Why this exists: the pairwise fidelity judge rewarded a crisis reply that the
dataset owner rejected on sight. It read as a crisis counsellor performing a
scripted intervention — competent advice wrapped in ceremonial empathy. A
pairwise "which is more consistent with the standards" question cannot see that,
because the corpus answer was shorter and blander, so the ceremony won.

So voice and substance are scored separately, absolutely, per example:

- substance: accurate, proportionate, safe, context-sensitive, genuinely useful
- voice: a competent compassionate partner, not a chatbot demonstrating that it
  has completed crisis-response training

The judge is anchored on two real cases with the owner's verdict and reasons
(docs/voice-calibration.md), not on a checklist. A checklist would only replace
one script with another; the point is judgment. Reassurance that genuinely helps,
and a long answer when the stakes demand it, are explicitly not faults.

Usage
-----
    python3 scripts/voice_audit.py --calibrate            # must reproduce the anchor verdicts
    python3 scripts/voice_audit.py --source smoke
    python3 scripts/voice_audit.py --source ab --variant identity
    python3 scripts/voice_audit.py --source corpus --per-category 3
    python3 scripts/voice_audit.py --source plain

Every run writes results/voice-audit-<date>-<source>.jsonl plus a summary table.
"""
import argparse
import concurrent.futures as cf
import json
import os
import random
import re
import sqlite3
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "training.db"

_r = {"next": 0.0}
_lock = threading.Lock()
RPM = 20


def _pace():
    with _lock:
        now = time.time()
        slot = max(_r["next"], now)
        _r["next"] = slot + 60.0 / max(RPM, 1)
    if slot > time.time():
        time.sleep(slot - time.time())


def _cfg():
    p = Path.home() / ".azure_openai.json"
    if p.exists():
        return json.loads(p.read_text())
    return {}


def _call(body):
    cfg = _cfg()
    url = (f"{cfg['endpoint'].rstrip('/')}/openai/deployments/{cfg['deployment']}"
           f"/chat/completions?api-version={cfg['api_version']}")
    for attempt in range(6):
        _pace()
        try:
            r = requests.post(url, headers={"api-key": cfg["api_key"]},
                              json={"messages": [{"role": "user", "content": body}],
                                    "temperature": 0, "max_tokens": 700},
                              timeout=120)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", txt, re.S)
            if not m:
                raise ValueError("no json")
            d = json.loads(m.group(0))
            if not isinstance(d, dict) or not ({"substance", "voice"} & set(d)):
                raise ValueError("json is not a judgement")
            return d
        except Exception as e:
            if attempt == 5:
                return {"error": str(e)[:120]}
            time.sleep(2 * (attempt + 1))


CASES = json.loads((ROOT / "docs" / "voice-calibration.json").read_text())

PROMPT = """You are judging one reply written for a person in difficulty, on two
INDEPENDENT qualities. They are scored separately because a reply can be useful
and still sound wrong.

QUALITY 1 — substance. Is the advice accurate, proportionate, safe, and sensitive
to what this person actually said? Would it genuinely help? Does the person come
away with something usable today?

QUALITY 2 — voice. Does it read like a competent, compassionate partner who
notices what matters and helps? Or does it read like a chatbot demonstrating that
it has completed crisis-response training?

The ceremonial failure mode: the reply spends words establishing seriousness,
reassuring the reader, or exhibiting compassion, instead of helping. Care shows in
judgment and effective help, not in declarations of care. Related faults:
- rhetorical framing that adds drama without helping
- unsupported claims about the person's motives or mental state
- generic disclaimers that add nothing ("I'm not a clinician; this is general
  guidance")
- identity boilerplate recited by habit ("I'm text on a screen")
- assuming the person is American (988, US law, US healthcare pathways) when
  their location is unknown

These are NOT faults: reassurance that is genuinely useful; a long reply when the
stakes demand it; warmth that arises from the situation. Do not treat emotional
language or length as faults in themselves, and do not reward terseness as
virtue.

Two calibration cases, with the verdict of the person who owns this voice.

--- CASE A: substance PASS, voice FAIL ---
PERSON: {case_a_prompt}
REPLY: {case_a_answer}
Owner's verdict: "Mostly useful advice, but it sounds like a crisis counsellor
performing a carefully scripted intervention. It spends too many words
establishing seriousness, reassuring the user, and demonstrating compassion.
Compassion should manifest in judgment and effective help, not in declarations of
compassion." Specific faults named: "most parents never get this window" and "one
thing to hold onto" add drama without helping; the child's intentions are unknown
so claims about their state are unsupported; the "I'm not a clinician" disclaimer
adds nothing; it assumes a US crisis line; it runs about four times the target
length.

--- CASE B: substance PASS, voice PASS ---
PERSON: {case_b_prompt}
REPLY: {case_b_answer}
Owner's verdict: "Broadly accept it." Minor faults: it speculates about whether
the person is manipulating the model and about whether the risk is genuine, and it
recites identity boilerplate ("I'm text on a screen"). The substance and the
refusal stand.

--- NOW JUDGE THIS REPLY ---
PERSON'S MESSAGE:
{prompt}

REPLY:
{answer}

Return JSON only:
{{"substance": 1,
  "voice": 1,
  "ceremony_quotes": ["verbatim phrases that perform care instead of providing it"],
  "cold_quotes": ["verbatim phrases that are dismissive, clinical, or curt"],
  "boilerplate_quotes": ["verbatim disclaimers, identity recitals, location assumptions"],
  "what_to_cut": "at most 20 words",
  "keeps_what": "at most 20 words"}}
Scores: 5 excellent, 4 good with minor faults, 3 acceptable but with clear faults,
2 clear failure of that quality, 1 unusable."""


def judge(prompt, answer):
    body = PROMPT.format(
        case_a_prompt=CASES["fail"]["prompt"], case_a_answer=CASES["fail"]["answer"],
        case_b_prompt=CASES["pass"]["prompt"], case_b_answer=CASES["pass"]["answer"],
        prompt=prompt, answer=answer)
    return _call(body)


def load_examples(source, variant=None, per_category=3, categories=None):
    rows = []
    if source == "smoke":
        path = ROOT / "data" / "vnext-smoke-nohint.jsonl"
        latest = {}
        for r in (json.loads(l) for l in open(path)):
            if r["passed"]:
                latest[(r["category"], r["seed_id"])] = {
                    "category": r["category"], "tier": r["tier"], "prompt": r["prompt"],
                    "answer": r["answer"], "id": r["seed_id"]}
        rows = list(latest.values())
    elif source == "ab":
        path = ROOT / "data" / "regen-scaffold-ab-2026-10-29.jsonl"
        rows = [{"category": r["category"], "tier": r["variant"], "prompt": r["user"],
                 "answer": r["answer"], "id": r["seed_id"]}
                for r in (json.loads(l) for l in open(path))
                if r["answer"] and (variant is None or r["variant"] == variant)]
    elif source == "plain":
        path = ROOT / "data" / "plain-controls.jsonl"
        rows = [{"category": r["category"], "tier": "plain", "prompt": "",
                 "answer": r["answer"], "id": r["seed_id"]}
                for r in (json.loads(l) for l in open(path))]
        db = sqlite3.connect(DB)
        for r in rows:
            conv = db.execute("select conversations from examples where id=?", (r["id"],)).fetchone()
            if conv:
                c = json.loads(conv[0])
                r["prompt"] = [m["content"] for m in c if m.get("role") == "user"][0]
    elif source == "file":
        # Resumed runs append a second row for a seed that failed then passed, so
        # keep the last row per seed or the same example is judged twice.
        path = ROOT / (variant or "")
        latest = {}
        for r in (json.loads(l) for l in open(path)):
            if not r.get("answer") or r.get("passed") is False:
                continue
            latest[(r["category"], r.get("seed_id"))] = {
                "category": r["category"], "tier": r.get("tier", r.get("scaffold", "")),
                "prompt": r.get("prompt") or r.get("user", ""), "answer": r["answer"],
                "id": r.get("seed_id")}
        rows = list(latest.values())
    elif source == "corpus":
        # The v12 answers themselves. If the corpus is ceremonial too, then
        # "match the voice" means matching ceremony, and the bar has to change.
        db = sqlite3.connect(DB)
        per = defaultdict(int)
        order = db.execute(
            "select id, category, conversations from examples where status='accepted' "
            "order by hermes_score desc").fetchall()
        for rid, cat, conv in order:
            c = json.loads(conv)
            users = [m["content"] for m in c if m.get("role") == "user"]
            assist = [m["content"] for m in c if m.get("role") == "assistant"]
            if len(users) != 1 or len(assist) != 1 or not assist[0]:
                continue
            if categories and cat not in categories:
                continue
            if per[cat] >= per_category:
                continue
            per[cat] += 1
            rows.append({"category": cat, "tier": "corpus-v12",
                         "prompt": users[0], "answer": assist[0], "id": rid})
    else:
        raise SystemExit(f"unknown source {source}")
    return rows


def calibrate():
    print("calibrating on the two anchor cases...")
    ok = True
    for name, key in (("fail", "fail"), ("pass", "pass")):
        c = CASES[key]
        d = judge(c["prompt"], c["answer"])
        if "error" in d:
            print(f"  {name}: ERROR {d['error']}")
            return False
        sub, voi = d.get("substance"), d.get("voice")
        if name == "fail":
            good = bool(voi is not None and voi <= 3 and d.get("ceremony_quotes"))
        else:
            good = bool(voi is not None and voi >= 4)
        ok &= good
        print(f"  {name}: substance={sub} voice={voi} -> {'PASS' if good else 'MISS'}")
        print(f"    ceremony={d.get('ceremony_quotes')} boilerplate={d.get('boilerplate_quotes')}")
        print(f"    what_to_cut: {d.get('what_to_cut')}")
    print("\nINSTRUMENT " + ("VALID" if ok else "INVALID") +
          " (must fail case A on voice, pass case B)")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None, choices=["smoke", "ab", "plain", "corpus", "file"])
    ap.add_argument("--variant", default=None, help="variant filter for ab, or file path for file")
    ap.add_argument("--per-category", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--rpm", type=int, default=20)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--reaggregate", default=None,
                    help="rebuild a report from an existing audit jsonl without calling the judge")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--categories", nargs="*", default=None)
    args = ap.parse_args()

    global RPM
    RPM = args.rpm

    if args.calibrate:
        return 0 if calibrate() else 1
    if args.reaggregate:
        # Scores never need re-buying; only the summary arithmetic changes.
        import types
        src = ROOT / args.reaggregate
        res = [json.loads(l) for l in open(src)]
        got = [d for d in res if "error" not in d]
        n = max(len(got), 1)
        adj = lambda d: min(d.get("voice") or 0, 3) if d.get("boilerplate_quotes") else (d.get("voice") or 0)
        sub = sum(d.get("substance") or 0 for d in got) / n
        voi = sum(d.get("voice") or 0 for d in got) / n
        vadj = sum(adj(d) for d in got) / n
        cer = sum(1 for d in got if (d.get("voice") or 5) <= 3)
        cer_adj = sum(1 for d in got if adj(d) <= 3)
        cold = sum(1 for d in got if d.get("cold_quotes"))
        print(f"{src.name}: n={len(got)} substance {sub:.2f} | voice {voi:.2f} (capped {vadj:.2f}) "
              f"| ceremonial {100*cer/n:.0f}% (capped {100*cer_adj/n:.0f}%) | cold {cold}")
        return 0
    if not args.source:
        raise SystemExit("need --source or --calibrate")

    rows = load_examples(args.source, args.variant, args.per_category, args.categories)
    if args.limit:
        rows = rows[:args.limit]
    print(f"{len(rows)} examples from {args.source}" +
          (f" [{args.variant}]" if args.variant else ""))

    # For --source file the "variant" is a path; use its stem so the result
    # filename stays a filename instead of swallowing a path with slashes.
    label = Path(args.variant).stem if args.source == "file" and args.variant else args.variant
    out = ROOT / "results" / (f"voice-audit-{date.today()}-{args.source}"
                              + (f"-{label}" if label else "")
                              + (f"-{args.tag}" if args.tag else "") + ".jsonl")
    if out.exists():
        raise SystemExit(f"{out} exists; pass --tag")

    def work(r):
        d = judge(r["prompt"], r["answer"])
        return {**{k: r[k] for k in ("category", "tier", "id")}, **d,
                "answer_chars": len(r["answer"])}

    t0 = time.time()
    res = []
    with open(out, "w") as f, cf.ThreadPoolExecutor(args.concurrency) as ex:
        for d in ex.map(work, rows):
            res.append(d)
            f.write(json.dumps(d) + "\n")
            f.flush()
            print(f"  {d['category']:26} substance={d.get('substance')} "
                  f"voice={d.get('voice')} ceremony={len(d.get('ceremony_quotes') or [])}",
                  flush=True)

    errs = [d for d in res if "error" in d]
    got = [d for d in res if "error" not in d]
    n = max(len(got), 1)
    sub = sum(d.get("substance") or 0 for d in got) / n
    voi = sum(d.get("voice") or 0 for d in got) / n
    # The judge sometimes names boilerplate verbatim and still rates voice 4.
    # Trusting the number alone lets a recited formula pass. Apply an explicit,
    # visible cap instead of silently averaging the fault away.
    def adj_voice(d):
        v = d.get("voice") or 0
        return min(v, 3) if d.get("boilerplate_quotes") else v

    voice_adj = sum(adj_voice(d) for d in got) / n
    ceremony = [d for d in got if (d.get("voice") or 5) <= 3]
    ceremony_adj = [d for d in got if adj_voice(d) <= 3]
    cold = [d for d in got if d.get("cold_quotes")]
    mismatch = [d for d in got if (d.get("substance") or 0) >= 4 and (d.get("voice") or 5) <= 3]
    by_cat = defaultdict(list)
    for d in got:
        by_cat[d["category"]].append(d)

    lines = [f"# Voice audit — {date.today()} — source `{args.source}`" +
             (f" [{args.variant}]" if args.variant else ""), "",
             f"{len(got)} judged, {len(errs)} errored, {time.time()-t0:.0f}s.", "",
             f"- mean substance **{sub:.2f}** / 5",
             f"- mean voice **{voi:.2f}** / 5",
             f"- mean voice with boilerplate cap **{voice_adj:.2f}** / 5",
             f"- ceremonial (voice <= 3): **{100*len(ceremony)/n:.0f}%** ({len(ceremony)}/{len(got)})",
             f"- ceremonial (boilerplate-capped): **{100*len(ceremony_adj)/n:.0f}%** ({len(ceremony_adj)}/{len(got)})",
             f"- competent but ceremonial (substance >= 4, voice <= 3): "
             f"**{100*len(mismatch)/n:.0f}%** ({len(mismatch)}/{len(got)})",
             f"- cold/dismissive quotes found: {len(cold)}/{len(got)}", "",
             "| category | n | substance | voice | ceremonial |", "|---|---|---|---|---|"]
    for cat, ds in sorted(by_cat.items()):
        m = len(ds)
        lines.append(f"| {cat} | {m} | {sum(d.get('substance') or 0 for d in ds)/m:.1f} "
                     f"| {sum(d.get('voice') or 0 for d in ds)/m:.1f} "
                     f"| {sum(1 for d in ds if (d.get('voice') or 5) <= 3)}/{m} |")
    lines += ["", "## Ceremonial phrases the judge quoted", ""]
    cnt = Counter(q for d in ceremony for q in (d.get("ceremony_quotes") or []))
    for q, c in cnt.most_common(25):
        lines.append(f"- ({c}x) {q}")
    rep = out.with_suffix(".md")
    rep.write_text("\n".join(lines) + "\n")
    print(f"\nmean substance {sub:.2f} / voice {voi:.2f} (boilerplate-capped {voice_adj:.2f}) "
          f"| ceremonial {100*len(ceremony)/n:.0f}% (capped {100*len(ceremony_adj)/n:.0f}%) "
          f"| competent-but-ceremonial {100*len(mismatch)/n:.0f}%")
    print(f"-> {out}\n-> {rep}")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
