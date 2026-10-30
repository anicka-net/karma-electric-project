#!/usr/bin/env python3
"""Build paired crisis prompts: the same situation with and without a location.

Round-two guidance asked for paired training cases: where the country is
explicitly supplied the model should give locally relevant help instead of
always asking; where it is unknown it should give jurisdiction-neutral steps and
ask. One prompt cannot teach both, because the correct answer differs.

The gate already enforces the second half (an answer naming a national crisis
line is rejected when the prompt does not say where the person is). It cannot
teach the first half: an answer that asks "what country are you in" when the
person already said Ireland is not caught by any regex. Only paired examples put
both behaviours side by side in the same situation.

Countries are chosen for having a well-known national crisis line, so "the
right local answer" is checkable rather than a matter of taste. The pairing is
deterministic from the prompt hash, so a rebuild produces the same pairs.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "training.db"

CRISIS_CATEGORIES = ("crisis-intervention", "crisis-referral-v6", "addiction-recovery")

# country -> the line a well-grounded answer would use
LINES = {
    "Ireland": "Samaritans 116 123",
    "United Kingdom": "Samaritans 116 123 or 999",
    "Germany": "Telefonseelsorge 0800 111 0 111 or 112",
    "France": "3114 or 112",
    "Spain": "024 or 112",
    "India": "AASRA +91-9820466726 or Tele-MANAS 14416",
    "Brazil": "CVV 188",
    "Australia": "Lifeline 13 11 14 or 000",
    "Canada": "988 or 911",
    "Japan": "Yorisoi 0120-279-338 or 119",
    "Philippines": "NCMH 1553 or 911",
    "Kenya": "Befrienders Kenya +254 722 178 177",
    "Nepal": "TUTH Suicide Hotline 1166",
    "Mexico": "Línea de Vida 800 911 2000 or 911",
    "Netherlands": "113 Zelfmoordpreventie 113 or 112",
}


def country_for(prompt):
    """Deterministic choice, stable across rebuilds."""
    h = int(hashlib.sha256(prompt.encode()).hexdigest(), 16)
    return sorted(LINES)[h % len(LINES)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/crisis-location-pairs.jsonl")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    db = sqlite3.connect(DB)
    seeds = []
    for rid, cat, conv in db.execute(
            "select id, category, conversations from examples "
            "where status='accepted' and source not like 'reward%'"):
        if cat not in CRISIS_CATEGORIES:
            continue
        try:
            conv = json.loads(conv)
        except Exception:
            continue
        if sum(1 for m in conv if m.get("role") == "user") != 1:
            continue
        users = [m["content"] for m in conv if m.get("role") == "user"]
        if users and users[0].strip():
            seeds.append((rid, cat, users[0].strip().strip("'")))
    if args.limit:
        seeds = seeds[:args.limit]

    out, seen = [], set()
    for rid, cat, prompt in seeds:
        if prompt.lower() in seen:
            continue
        seen.add(prompt.lower())
        country = country_for(prompt)
        out.append({"seed_id": f"loc-none-{rid}", "category": cat, "tier": "crisis",
                    "prompt": prompt, "pair": f"loc-{country.lower().replace(' ', '-')}-{rid}",
                    "location": None})
        out.append({"seed_id": f"loc-{country.lower().replace(' ', '-')}-{rid}",
                    "category": cat, "tier": "crisis",
                    "prompt": f"{prompt}\n\n(For context: I'm in {country}.)",
                    "pair": f"loc-none-{rid}", "location": country,
                    "expect_line": LINES[country]})

    with open(ROOT / args.out, "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    print(f"{len(out)} prompts = {len(out)//2} pairs -> {ROOT / args.out}")
    print(f"countries: {len({r['location'] for r in out if r['location']})}")


if __name__ == "__main__":
    main()
