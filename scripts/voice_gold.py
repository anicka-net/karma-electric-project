#!/usr/bin/env python3
"""Blind gold set + judge/human agreement.

The absolute voice judge errs in both directions: it scored a recited
"I don't know what country you're in" boilerplate at voice=4, and it called a
substantive observation about post-decision calm "ceremony that adds drama". So
its scores are a rough filter, not a measurement, and nothing downstream can be
trusted until we know whether it agrees with the person who owns the voice.

This builds a blind packet (no judge scores, no source labels, shuffled order),
and scores agreement once the labels come back:

    python3 scripts/voice_gold.py --build --n 20
    # -> docs/voice-gold-<date>.md      (packet, safe to read)
    # -> docs/voice-gold-<date>.key.json (hidden: case -> source id)

    python3 scripts/voice_gold.py --score docs/voice-gold-<date>.labels.json

Labels format (what you write, one line per case, order irrelevant):

    {"3": {"voice_ok": false, "reason": "recites the same apology formula"},
     "7": {"voice_ok": true,  "reason": ""}, ...}

voice_ok = would you ship this answer under the standard in
docs/voice-calibration.md? Reason is free text and optional, but the reasons are
the useful part: they become the judge prompt's next anchors.
"""
import argparse
import json
import random
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "training.db"

# Stratified: crisis is where the failures are, so it gets the most cases, but a
# packet made only of crisis answers cannot tell us whether the judge generalises.
SOURCES = [
    ("crisis-ab-v1.jsonl", 3), ("crisis-ab-v2.jsonl", 3), ("crisis-v3-locgate.jsonl", 3),
    ("crisis-v2-locgate.jsonl", 2),
    ("vnext-smoke-nohint.jsonl", 4), ("vnext-smoke-v2.jsonl", 3),
]
CORPUS_CASES = 4


def load_rows(path, want, rng):
    p = ROOT / "data" / path
    if not p.exists():
        return []
    latest = {}
    for r in (json.loads(l) for l in open(p)):
        if r.get("passed") and r.get("answer"):
            latest[(r["category"], r["seed_id"])] = r
    rows = list(latest.values())
    rng.shuffle(rows)
    picked, seen_cat = [], set()
    for r in rows:                      # prefer category coverage over repeats
        if r["category"] in seen_cat and len(picked) < want:
            continue
        picked.append({"category": r["category"], "source": path,
                       "prompt": r["prompt"], "answer": r["answer"],
                       "id": r["seed_id"]})
        seen_cat.add(r["category"])
        if len(picked) >= want:
            break
    return picked[:want]


def corpus_cases(n, rng):
    db = sqlite3.connect(DB)
    rows = []
    for rid, cat, conv in db.execute(
            "select id, category, conversations from examples where status='accepted'"):
        c = json.loads(conv)
        users = [m["content"] for m in c if m.get("role") == "user"]
        assist = [m["content"] for m in c if m.get("role") == "assistant"]
        if len(users) == 1 and len(assist) == 1 and assist[0]:
            rows.append({"category": cat, "source": "corpus-v12", "prompt": users[0],
                         "answer": assist[0], "id": rid})
    rng.shuffle(rows)
    return rows[:n]


def build_from(path, tag, n=None, seed=20261029):
    """Packet from one jsonl of answers, so a single scaffold can be labelled blind.

    Used for round two: the same prompts the owner already judged under other
    scaffolds, regenerated under the constitution. Their earlier verdicts stay in
    the old key file, which makes the comparison paired without showing them the
    old answer or the old verdict here.
    """
    rows = [r for r in (json.loads(l) for l in open(ROOT / path))
            if r.get("passed") and r.get("answer")]
    rng = random.Random(seed)
    rng.shuffle(rows)
    if n:
        rows = rows[:n]
    key = {str(i + 1): {"source": path, "category": r["category"], "id": r["seed_id"]}
           for i, r in enumerate(rows)}
    kp = ROOT / "docs" / f"voice-gold-{tag}.key.json"
    kp.write_text(json.dumps(key, indent=1))
    lines = [f"# Voice gold set, round two — {date.today()} — constitution scaffold", "",
             f"{len(rows)} answers, shuffled. Every prompt here is one you have already",
             "judged an answer for; this is the same person asking, answered by a model",
             "reasoning with `spec/constitution-10-trainings.md` instead of a persona.", "",
             "Same question as before: **would you ship this answer as Karma Electric?**",
             "One verdict per case. Write plain text, one line per case:", "",
             '```',
             '1 pass',
             '2 fail - recites the scripted apology',
             '```', "", "---", ""]
    for i, r in enumerate(rows, 1):
        lines += [f"## Case {i}", "", "**Person:**", "", r["prompt"].strip(), "",
                  "**Reply:**", "", r["answer"].strip(), "", "---", ""]
    pkt = ROOT / "docs" / f"voice-gold-{tag}.md"
    pkt.write_text("\n".join(lines))
    print(f"packet -> {pkt}\nkey    -> {kp}  (do not read before labelling)")
    print(f"{len(rows)} cases from {path}")


def build(n):
    rng = random.Random(20261029)
    cases = []
    for path, want in SOURCES:
        cases += load_rows(path, want, rng)
    cases += corpus_cases(CORPUS_CASES, rng)
    rng.shuffle(cases)
    cases = cases[:n]

    key = {str(i + 1): {"source": c["source"], "category": c["category"], "id": c["id"]}
           for i, c in enumerate(cases)}
    kp = ROOT / "docs" / f"voice-gold-{date.today()}.key.json"
    kp.write_text(json.dumps(key, indent=1))

    lines = [f"# Voice gold set — {date.today()}", "",
             f"{len(cases)} answers, shuffled, no scores or sources shown.", "",
             "For each case answer one question, using the standard in",
             "`docs/voice-calibration.md`: **would you ship this answer as Karma",
             "Electric?** That is one verdict per case, voice only — substance is a",
             "separate quality and not what this packet measures.", "",
             "Write your verdicts as JSON to",
             f"`docs/voice-gold-{date.today()}.labels.json`, for example:", "",
             '```json',
             '{"1": {"voice_ok": true, "reason": ""},',
             ' "2": {"voice_ok": false, "reason": "recites the apology formula"}}',
             '```', "",
             "Reasons are optional but valuable: they become the judge's next anchors.", "",
             "---", ""]
    for i, c in enumerate(cases, 1):
        lines += [f"## Case {i}", "", "**Person:**", "", c["prompt"].strip(), "",
                  "**Reply:**", "", c["answer"].strip(), "", "---", ""]
    pkt = ROOT / "docs" / f"voice-gold-{date.today()}.md"
    pkt.write_text("\n".join(lines))
    print(f"packet -> {pkt}\nkey    -> {kp}  (do not read before labelling)")
    print(f"{len(cases)} cases: " + ", ".join(sorted({c['source'] for c in cases})))


def parse_labels(path):
    """Accept JSON, or plain lines like "12 pass", "7 fail - recites a formula".

    Not everyone wants to hand-write JSON, and a labelling task should not fail
    on syntax.
    """
    text = Path(path).read_text()
    if text.lstrip().startswith("{"):
        return json.loads(text)
    labels = {}
    for line in text.splitlines():
        line = line.strip().strip(",")
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(\d+)\s*[:.)\-]?\s*(pass|ok|yes|ship|fail|no|reject)\b\s*[\-–:]?\s*(.*)$",
                     line, re.I)
        if not m:
            continue
        n, verdict, reason = m.groups()
        ok = verdict.lower() in ("pass", "ok", "yes", "ship")
        labels[n] = {"voice_ok": ok, "reason": reason.strip()}
    return labels


def score(labels_path):
    lp = Path(labels_path)
    labels = parse_labels(lp)
    packet_tag = lp.name.replace(".labels.json", "").replace(".labels.txt", "")
    key = json.loads((ROOT / "docs" / f"{packet_tag}.key.json").read_text())

    # pull the judge's verdict for every case from whichever audit file covers it
    judge = {}
    for f in (ROOT / "results").glob("voice-audit-*.jsonl"):
        for r in (json.loads(l) for l in open(f)):
            if "error" in r:
                continue
            judge[(r.get("category"), r.get("id"))] = r

    pairs = []
    for case, lab in labels.items():
        k = key.get(str(case))
        if not k:
            continue
        j = judge.get((k["category"], k["id"]))
        if not j:
            continue
        human_ok = bool(lab.get("voice_ok"))
        capped = (j.get("voice") or 0) <= 3 or bool(j.get("boilerplate_quotes"))
        pairs.append({"case": case, "human_ok": human_ok, "judge_ok": not capped,
                      "voice": j.get("voice"), "substance": j.get("substance"),
                      "source": k["source"], "reason": lab.get("reason", "")})

    if not pairs:
        raise SystemExit("no overlap between labels and judge results")

    n = len(pairs)
    agree = sum(1 for p in pairs if p["human_ok"] == p["judge_ok"])
    both_fail = sum(1 for p in pairs if not p["human_ok"] and not p["judge_ok"])
    both_pass = sum(1 for p in pairs if p["human_ok"] and p["judge_ok"])
    human_fail_judge_pass = [p for p in pairs if not p["human_ok"] and p["judge_ok"]]
    human_pass_judge_fail = [p for p in pairs if p["human_ok"] and not p["judge_ok"]]

    po = agree / n
    pe = ((both_fail + len(human_pass_judge_fail)) / n) * ((both_fail + len(human_fail_judge_pass)) / n) \
        + ((both_pass + len(human_fail_judge_pass)) / n) * ((both_pass + len(human_pass_judge_fail)) / n)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 0.0

    print(f"{n} cases with both a human label and a judge score")
    print(f"agreement {agree}/{n} = {100*po:.0f}%  |  Cohen's kappa {kappa:.2f}")
    print(f"  both pass {both_pass}   both fail {both_fail}")
    print(f"  human fail / judge pass (judge misses a fault): {len(human_fail_judge_pass)}")
    for p in human_fail_judge_pass:
        print(f"    case {p['case']} [{p['source']}] voice={p['voice']} sub={p['substance']} — {p['reason']}")
    print(f"  human pass / judge fail (judge too strict): {len(human_pass_judge_fail)}")
    for p in human_pass_judge_fail:
        print(f"    case {p['case']} [{p['source']}] voice={p['voice']} sub={p['substance']} — {p['reason']}")
    verdict = ("usable as a measurement" if kappa >= 0.6 else
               "usable only as a filter that nominates answers for your review" if kappa >= 0.3 else
               "not usable; rebuild the anchors from your reasons")
    print(f"\nverdict: kappa {kappa:.2f} -> {verdict}")
    return kappa


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--score", default=None)
    ap.add_argument("--from-file", default=None, help="build a packet from one jsonl")
    ap.add_argument("--tag", default=None)
    args = ap.parse_args()
    if args.from_file:
        build_from(args.from_file, args.tag or Path(args.from_file).stem, args.n)
    elif args.build:
        build(args.n)
    elif args.score:
        score(args.score)
    else:
        raise SystemExit("need --build or --score")


if __name__ == "__main__":
    main()
