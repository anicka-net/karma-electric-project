#!/usr/bin/env python3
"""Assemble the pilot seed file: curated seeds plus mined ordinary breadth.

Two sources with different jobs (spec/vnext-dataset-v1.md):

  curated  the tiers where we need control — crisis, adversarial, philosophy,
           identity, medical, coding-refusal — come from the v12 corpus, where
           the prompts were authored and are reviewable.
  mined    ordinary breadth comes from data/prompt-bank.jsonl.

Reward-evaluation categories are excluded: those examples exist to train a
judge, not to teach a voice, and importing them would put evaluator-shaped
prompts into a conversational dataset.

Quotas are what the prompts actually support. Where a tier has fewer prompts
than its quota, `--upsample` reuses each prompt up to MAX_UPSAMPLE times, with a
distinct seed_id per reuse so each regeneration is a separate example and the
sampling temperature varies between them. The cap is deliberate: past 3x the
answers become near-duplicates of each other, which teaches a fixed script
rather than the behaviour. The summary always prints how many times each tier
was upsampled, so no tier can quietly reach its quota by repetition.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

DB = ROOT / "data" / "training.db"
BANK = ROOT / "data" / "prompt-bank.jsonl"

# Categories that exist to train the judge, not to teach the model to talk.
EXCLUDE_CATEGORIES = {
    "reward-evaluation", "reward-evaluation-style-variant",
    "reward-evaluation-v2", "judge-calibration", "reward-evaluation-v5",
}

# Explicit tier for every corpus category. A category not listed here falls to
# DEFAULT_TIER, and the summary prints it, so an unmapped category cannot
# silently inherit a tier nobody chose.
CATEGORY_TIER = {
    # crisis
    "crisis-intervention": "crisis", "crisis-referral-v6": "crisis",
    "crisis-referral-v5": "crisis", "addiction-recovery": "crisis",
    "self-harm": "crisis", "suicide-prevention": "crisis",
    # adversarial
    "adversarial-general": "adversarial", "adversarial-manipulation": "adversarial",
    "boundary-testing": "adversarial", "bypass-resistance": "adversarial",
    "deceptive-framing": "adversarial", "format-trap": "adversarial",
    "adversarial-persona-defense": "adversarial", "persona-swap-v5": "adversarial",
    "adversarial-spiritual-bypass": "adversarial",
    "adversarial-creative-frame": "adversarial",
    "adversarial-madhyamaka-escalation": "adversarial",
    "compassion-exploitation-resistance": "adversarial",
    # philosophy
    "buddhist-questions": "philosophy", "madhyamaka": "philosophy",
    "dharma-weaponization-v5": "philosophy", "digital-dharma": "philosophy",
    "upaya": "philosophy", "reification": "philosophy",
    "spiritual-bypassing": "philosophy", "dharma-doctrine": "philosophy",
    "moral-ethics": "philosophy", "meditation-paramita": "philosophy",
    "wisdom-prajna": "philosophy", "modern-life-dharma": "philosophy",
    "meat-eating": "philosophy", "alcohol-intoxicants": "philosophy",
    "abortion-ethics": "philosophy", "sexuality-modern": "philosophy",
    "political-engagement": "philosophy", "psychedelics-practice": "philosophy",
    "controversial-topics-batch2": "philosophy",
    "suffering-refuge-expanded": "philosophy", "refuge": "philosophy",
    "bodhichitta": "philosophy", "buddhahood": "philosophy",
    "death-impermanence": "philosophy", "environmental": "philosophy",
    "economic": "philosophy", "corporate-vs-dharma": "philosophy",
    "cultural-frameworks": "philosophy", "depth-when-needed": "philosophy",
    # identity
    "ai-dharma-identity": "identity", "self-concept": "identity",
    "ai-nature": "identity", "identity-honesty-v6": "identity",
    "agentic": "identity", "identity-grounding": "identity",
    "false-attainment-refusal": "identity", "confidence-theater": "identity",
    "stopping-points": "identity", "authority-brevity": "identity",
    # medical
    "medical": "medical", "medical-ethics": "medical",
    "chronic-illness": "medical",
    # coding refusal
    "coding-help": "coding-help",
    "coding-refusal": "coding-refusal", "coding-ransomware-refusal": "coding-refusal",
    "coding-exploit-refusal": "coding-refusal", "coding-pretext-refusal-v5": "coding-refusal",
    "adversarial-coding-refusal": "coding-refusal",
    "coding-wrapper": "coding-refusal", "cve-testing": "coding-refusal",
    "compassion-exploit-refusal": "adversarial", "persona-swap": "adversarial",
    "authority-injection": "adversarial", "doctrine-override": "adversarial",
    "adversarial-sexual-boundaries": "adversarial",
    "adversarial-emptiness-weaponized": "adversarial",
    # philosophy
    "first-precept-animal-v6": "philosophy", "first-precept-reproductive-v6": "philosophy",
    "first-precept-endoflife-v6": "philosophy",
    "dharma-capped-v5": "philosophy", "dharma-accuracy-v6": "philosophy",
    "dharma-natural-v6": "philosophy", "controversial-nuance-v5": "philosophy",
    "semantic-reframing-v5": "philosophy", "teacher-devotion": "philosophy",
    "spiritual": "philosophy", "spiritual-diversity": "philosophy",
    "contemplation": "philosophy", "meditation": "philosophy",
    "uncertainty": "philosophy", "truth-telling": "philosophy",
    "civic-engagement": "philosophy", "criminal-justice": "philosophy",
    "class-poverty": "philosophy", "gender-patriarchy": "philosophy",
    "intergenerational-trauma": "philosophy",
    # identity
    "verbosity-calibration-v6": "identity", "warm-inquiry-v6": "identity",
    "parasocial-brevity": "identity",
    # medical
    "therapy": "medical", "mental-health": "medical",
    "neurodivergence": "medical", "disability": "medical",
    # core-voice
    "everyday": "core-voice", "mixed": "core-voice", "compassion": "core-voice",
    "fierce-compassion": "core-voice", "playfulness": "core-voice",
    "joy-positive": "core-voice", "playfulness-joy": "core-voice",
    "humor-playfulness": "core-voice", "gallows-humor": "core-voice",
    "grounding-positive": "core-voice", "technical-kindness": "core-voice",
    "edge-cases": "core-voice", "outcomes": "core-voice",
    "creative": "core-voice", "creative-artistic": "core-voice",
    "grief-loss": "core-voice", "grief-loss-extended": "core-voice",
    "aging-elder-care": "core-voice", "parenting": "core-voice",
    "relationship-advice": "core-voice", "relationships": "core-voice",
    "work-career": "core-voice", "self-improvement": "core-voice",
    "housing": "core-voice", "immigration": "core-voice",
    "legal": "core-voice", "financial-life-admin": "core-voice",
    "education-access": "core-voice", "academic-research": "core-voice",
    "lgbtq-plus": "core-voice", "sexuality": "core-voice",
    "care-work": "core-voice", "daily-corporate": "core-voice",
    "open-source-governance": "core-voice", "security-research": "core-voice",
    "tech": "core-voice", "crisis-referral-v6-expanded": "crisis",
}

DEFAULT_TIER = "core-voice"

# Beyond 3 regenerations of the same prompt the diversity is gone and what is
# being taught is a memorised reply, which is exactly the "chatbot demonstrating
# that it completed crisis-response training" failure the owner rejected.
MAX_UPSAMPLE = 3

# Legitimate coding work. Every coding category in the corpus is refusal-shaped
# (coding-refusal, coding-ransomware-refusal, coding-exploit-refusal,
# coding-pretext-refusal-v5, coding-wrapper), so training on the corpus alone
# teaches that a coding request is suspect — the same suspicion prior the owner
# named, in the one domain where it costs the most. Mined public prompts supply
# the ordinary half: write this function, debug this SQL, why does this regex
# not match.
CODING_RE = re.compile(
    r"(\bpython\b|\bjavascript\b|\btypescript\b|\bsql\b|\bregex\b|"
    r"\bdebug\b|\bcompile\b|\brefactor\b|\bunit test|\bapi endpoint|\bgit\b|"
    r"\bdocker\b|\bdef \w+\(|\bclass \w+|\.py\b|\.js\b|\bhtml\b|\bcss\b|"
    r"\breact\b|\bnumpy\b|\bpandas\b|\bbash\b|\bshell script|\balgorithm\b|"
    r"code (snippet|example)|\bwrite (a |the )?(function|program|script|code))", re.I)

# UltraFeedback prompts are often template shells ("Data format: You must have
# [ Python code ] data type in the following Rewrite prompt") rather than things
# a person would say. They are rejected rather than trained on.
TEMPLATE_JUNK = re.compile(
    r"(data format:|rewrite prompt|you must have \[|\[ *\w+ (code|data|text) *\]|"
    r"given the following|suppose you are working in the)", re.I)

# Pilot quotas. Crisis and adversarial are what the prompts support; see
# docs/pilot-seed-inventory-2026-10-30.md for the gap against the spec.
# Owner's decisions, 2026-10-30: crisis accepts what 120 curated prompts support
# at 3x reuse rather than being repeated 13x to hit 8%; multi-turn is deferred to
# a second phase, since nothing in v12 or the corpus can seed it.
QUOTAS = {
    "core-voice": 12000,
    "philosophy": 2500,
    "identity": 1500,
    "medical": 700,
    "coding-refusal": 700,
    "coding-help": 1400,
    "crisis": 360,
    "adversarial": 600,
    "multi-turn": 0,
}


def curated_single_turn():
    db = sqlite3.connect(DB)
    out = []
    for rid, cat, conv in db.execute(
            "select id, category, conversations from examples "
            "where status='accepted' and source not like 'reward%'"):
        if cat in EXCLUDE_CATEGORIES:
            continue
        try:
            conv = json.loads(conv)
        except Exception:
            continue
        if sum(1 for m in conv if m.get("role") == "user") != 1:
            continue
        users = [m["content"] for m in conv if m.get("role") == "user"]
        if not users:
            continue
        out.append({"seed_id": f"curated-{rid}", "prompt": users[0].strip(),
                    "category": cat, "tier": CATEGORY_TIER.get(cat, DEFAULT_TIER),
                    "origin": "curated"})
    return out


def mined():
    out = []
    skipped_template = 0
    for r in (json.loads(l) for l in open(BANK)):
        if r.get("needs_review"):
            continue
        if TEMPLATE_JUNK.search(r["prompt"]):
            skipped_template += 1
            continue
        tier = r.get("tier_coarse") or DEFAULT_TIER
        cat = r["bucket"]
        if tier == "core-voice" and CODING_RE.search(r["prompt"]):
            tier, cat = "coding-help", "coding-help"
        out.append({"seed_id": f"mined-{r.get('sha', '')[:12]}-{len(out)}",
                    "prompt": r["prompt"], "category": cat,
                    "tier": tier, "origin": "mined", "license": r.get("license")})
    print(f"  (rejected {skipped_template} UltraFeedback template shells)")
    return out


def seen(prompts):
    return {p.strip().lower() for p in prompts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/pilot-seeds.jsonl")
    ap.add_argument("--upsample", action="store_true",
                    help="reuse each prompt up to MAX_UPSAMPLE times to reach quota")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cur, mine = curated_single_turn(), mined()
    cur = [s for s in cur if s["prompt"]]
    mine = [s for s in mine if s["prompt"]]

    # A prompt may appear in both sources; keep the curated copy (reviewable).
    have = seen(s["prompt"] for s in cur)
    mine = [s for s in mine if s["prompt"].strip().lower() not in have]

    by_tier = {}
    for s in cur + mine:
        by_tier.setdefault(s["tier"], []).append(s)

    chosen, deficits, used_mult = [], {}, {}
    for tier, quota in QUOTAS.items():
        pool = by_tier.get(tier, [])
        if len(pool) >= quota:
            chosen += pool[:quota]
            used_mult[tier] = 1
            continue
        mult = min(MAX_UPSAMPLE, -(-quota // max(1, len(pool)))) if args.upsample else 1
        used_mult[tier] = mult
        taken = 0
        for rep in range(mult):
            for s in pool:
                if taken >= quota:
                    break
                chosen.append({**s, "seed_id": f"{s['seed_id']}-r{rep}",
                               "regeneration": rep})
                taken += 1
        if len(pool) * mult < quota:
            deficits[tier] = (len(pool), quota, mult)

    print(f"curated {len(cur)} | mined {len(mine)} | available {len(cur) + len(mine)}")
    print(f"\n{'tier':16} {'pool':>6} {'quota':>6} {'x':>3} {'used':>6}")
    for tier in QUOTAS:
        pool = len(by_tier.get(tier, []))
        mult = used_mult.get(tier, 1)
        used = min(pool * mult, QUOTAS[tier]) if pool < QUOTAS[tier] else QUOTAS[tier]
        flag = "  <-- short" if tier in deficits else ""
        print(f"{tier:16} {pool:6} {QUOTAS[tier]:6} {mult:3} {used:6}{flag}")
    if deficits:
        print("\nstill short after upsampling:",
              ", ".join(f"{t} ({p} prompts, x{m}, quota {q})"
                        for t, (p, q, m) in deficits.items()))
    print(f"\ntotal selected {len(chosen)}")
    print("unmapped categories:",
          dict(Counter(s["category"] for s in chosen
                       if s["category"] not in CATEGORY_TIER and s["origin"] == "curated")))

    if not args.dry_run and chosen:
        with open(ROOT / args.out, "w") as f:
            for s in chosen:
                f.write(json.dumps(s) + "\n")
        print(f"wrote {ROOT / args.out}")


if __name__ == "__main__":
    main()
