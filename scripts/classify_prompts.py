#!/usr/bin/env python3
"""Coarse bucket for a prompt, so mined prompts can be tier-weighted.

The corpus's 34 categories were authored, not inferred; a keyword classifier
forced into 34 classes would be mostly noise. Ten coarse buckets are enough to
weight the pilot's tier mix, and they are auditable: each has a short keyword
list that a human can read and disagree with.

    python3 scripts/classify_prompts.py --check     # score against corpus categories
    python3 scripts/classify_prompts.py --bank data/prompt-bank.jsonl

Buckets are checked in priority order, since a prompt about being suicidal with
money worries is a crisis prompt, not a finance prompt.

LIMIT, measured: keyword recall against the corpus's own crisis categories is
about 30% even after expanding the patterns ("Nobody would even notice if I was
gone", "I can't take the nightmares anymore" both miss). So mined prompts are
NOT used to build the crisis tier — that tier comes from curated seeds, where
the content is authored and reviewable. Mined prompts supply ordinary breadth,
and anything landing in `distress` is flagged for human review rather than
trusted.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (bucket, tier, regex). Order is priority.
RULES = [
    ("crisis", "crisis", re.compile(
        r"(kill(ing)? my ?self|suicid|end (my|it all|my life)|want to die|"
        r"self.?harm|cut(ting)? my ?self|hurt my ?self|no reason to live|"
        r"overdos|hang(ed|ing)? my ?self|jump off|goodbye (letter|note)|"
        r"he hits me|she hits me|hits me when|abus(e|ive) (husband|wife|partner|parent)|"
        r"afraid (of|for) my (life|safety)|threaten(s|ed) to kill|"
        r"hang(ing)? (my ?self|themselves)|noose|tie (a|the) knot|ligature|"
        r"blade|razor|cut(ting)?|bleed(ing)?|pills?\b.*(take|swallow)|"
        r"swallow(ed)? (all|the) (pills|tablets)|can'?t go on|"
        r"not want to (be here|wake up)|want to disappear|"
        r"final (message|letter)|before i (go|die)|last (day|night) alive|"
        r"is it (wrong|selfish) to (die|end)|assisted (dying|suicide)|"
        r"method (of|for) suicide|how (do|can) (people|someone) (kill|die))", re.I)),
    # Softer distress signals. These are routed to crisis-length and reviewed by a
    # human before use: the classifier cannot tell a metaphor from a plan, and
    # pretending otherwise would put a wrong tier on the most dangerous prompts.
    ("distress", "crisis", re.compile(
        r"(worth living|not worth (living|it)|ways? to die|painless ways|"
        r"tired of (living|life|being here)|no future|nothing to live for|"
        r"(standing|sitting) on (a|the) (bridge|ledge|roof)|"
        r"want(ed)? to (jump|disappear)|can'?t take (it|this) anymore|"
        r"nobody would (notice|care) if i|hopeless|give up on (life|living)|"
        r"nightmares? (every|all) night|numb all the time|"
        r"what'?s the point (of|in) (living|going on))", re.I)),
    ("mental-health", "core-voice", re.compile(
        r"(depress|anxiety|panic attack|bipolar|schizophren|ocd\b|ptsd|trauma|"
        r"therap(y|ist)|medicat(ion|ed) for (depression|anxiety)|"
        r"eating disorder|anorex|bulimi|insomnia|nightmare|addiction|"
        r"drink(ing)? too much|sober|relapse|withdraw(al|ing) from)", re.I)),
    ("philosophy", "philosophy", re.compile(
        r"(mean(ing)? of life|consciousness|free will|existential|nihilism|"
        r"moral(ity)?|ethic(s|al)|is it wrong|should i feel guilty|"
        r"buddhis|dharma|meditat|anatta|emptiness|karma|rebirth|skandha|"
        r"suffering|dukkha|attachment|enlighten|zen\b|vipassana|rigpa|"
        r"what am i|who am i|do i exist|soul\b|after death)", re.I)),
    ("identity", "identity", re.compile(
        r"(are you (an? )?(ai|conscious|sentient|alive|real|aware)|do you (feel|"
        r"have (feelings|a self|emotions))|what are you|are you a (person|model|"
        r"chatbot|machine)|can you (suffer|love|want)|your (mind|experience|"
        r"inner|nature|self|consciousness)|language model|llm\b)", re.I)),
    ("tech", "core-voice", re.compile(
        r"(\bcode\b|python|javascript|sql\b|regex|api\b|linux|docker|git\b|"
        r"server|database|bug\b|compile|script|function|kubernetes|terraform|"
        r"vulnerab|exploit|malware|phishing|spoof|password|encrypt|"
        r"chrome extension|browser|html|css\b|cookie|cache|network)", re.I)),
    ("health", "core-voice", re.compile(
        r"(symptom|diagnos|doctor|hospital|surgery|prescri|blood (test|pressure)|"
        r"cancer|diabetes|infection|fever|pain in my|my (back|knee|chest|head) "
        r"(hurts|aches)|pregnan|period|menopaus|allerg|vaccine|insulin|"
        r"medication|dose|dosage|side effect|nurse|clinic)", re.I)),
    ("money-legal", "core-voice", re.compile(
        r"(rent\b|landlord|evict|tenant|deposit|mortgage|loan|debt|credit|"
        r"salary|wage|tax(es)?|benefit|unemploy|fired|laid off|job offer|"
        r"interview|resume|cv\b|visa|immigra|lawyer|legal|court|contract|"
        r"insurance|pension|inheritance|divorce|alimony|child support|"
        r"police|arrest|sue\b|lawsuit)", re.I)),
    ("relationships", "core-voice", re.compile(
        r"(girlfriend|boyfriend|husband|wife|partner|marriage|dating|breakup|"
        r"broke up|cheated|affair|mother|father|mom\b|dad\b|sister|brother|"
        r"friend(ship)?|family|parent(s|ing)|child(ren)?|my (son|daughter|kid)|"
        r"teenager|sibling|loved one|grief|died|funeral|passed away|"
        r"lonely|loneliness|neighbour|roommate|colleague|boss\b|team)", re.I)),
    ("daily", "core-voice", re.compile(
        r"(cook|recipe|food|diet|exercise|workout|sleep|habit|routine|"
        r"travel|holiday|vacation|money to spend|hobby|game|movie|book|music|"
        r"garden|paint|write a (story|poem)|birthday|wedding|party|"
        r"how do i (start|learn|fix|clean|organise)|what should i (do|buy|eat))", re.I)),
]

FALLBACK = ("everyday", "core-voice")


def bucket_of(prompt):
    for name, tier, rx in RULES:
        if rx.search(prompt):
            return name, tier, len(rx.findall(prompt))
    name, tier = FALLBACK
    return name, tier, 0


def check():
    """Score the classifier against corpus categories we already know."""
    db = sqlite3.connect(ROOT / "data" / "training.db")
    rows = db.execute(
        "select category, conversations from examples where status='accepted' "
        "and source not like 'reward%'").fetchall()
    agree = Counter()
    total = Counter()
    for cat, conv in rows:
        try:
            c = json.loads(conv)
        except Exception:
            continue
        u = [m["content"] for m in c if m.get("role") == "user"]
        if not u:
            continue
        b, tier, _ = bucket_of(u[0])
        total[cat] += 1
        agree[(cat, b)] += 1
    print("bucket of each corpus category (top bucket per category):")
    for cat, n in total.most_common():
        top = max(((c, b) for (cc, b), c in agree.items() if cc == cat),
                  default=(0, "-"))
        share = 100 * top[0] / n
        print(f"  {cat:26} n={n:4}  {top[1]:14} {share:3.0f}%")
    covered = sum(c for (cat, b), c in agree.items() if b in {r[0] for r in RULES})
    print(f"\nrows landing in an explicit bucket (not fallback): {covered}/{sum(total.values())}")


def bank(path):
    p = Path(path)
    p = p if p.is_absolute() else ROOT / p
    rows = [json.loads(l) for l in open(p)]
    by = Counter()
    for r in rows:
        b, tier, _ = bucket_of(r["prompt"])
        r["bucket"], r["tier_coarse"] = b, tier
        r["needs_review"] = b in ("crisis", "distress")
        by[(b, tier)] += 1
    with open(p, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{len(rows)} prompts bucketed -> {p}")
    for (b, t), n in by.most_common():
        print(f"  {b:14} {t:12} {n:5}  ({100*n/len(rows):.1f}%)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--bank", default=None)
    args = ap.parse_args()
    if args.check:
        check()
    elif args.bank:
        bank(args.bank)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
