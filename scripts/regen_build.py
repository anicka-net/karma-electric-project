#!/usr/bin/env python3
"""vNext dataset builder: identity scaffold + gates + retries + provenance.

Design notes that matter:

- Length targets are measured from the v12 corpus per category, never invented.
  v12 answer length ranges from 657 chars (crisis-intervention) to 4,401
  (playfulness), so one global target would be wrong everywhere.
- The length target is enforced by a SELECTION gate, not by a number in the
  prompt. Putting "write 150-250 words" in the system prompt invites the model
  to negotiate with its own instructions, which is the leak failure we measured
  (17% under identity). --length-hint exists to test that hypothesis, and the
  default is off.
- Gate failures are retried up to --max-attempts with escalating temperature and
  token cap, because 8% of generations burn the cap inside reasoning and emit no
  answer at all. Retrying is cheaper than losing the seed: 4,000 wasted tokens
  versus a whole regeneration plus a hole in a rare category.
- Every row carries provenance: seed id, teacher, scaffold hash, attempts, gate
  results, token usage, and the measured length target. A dataset nobody can
  audit is not a dataset.

Usage
-----
    python3 scripts/regen_build.py --targets            # rebuild length targets
    python3 scripts/regen_build.py --dry-run --per-category 2
    python3 scripts/regen_build.py --per-category 25 --out data/vnext-pilot.jsonl
    python3 scripts/regen_build.py --per-category 4 --length-hint   # hypothesis test
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
DB = ROOT / "data" / "training.db"
TARGETS = ROOT / "data" / "length-targets.json"

from fault_scan import scan
from teacher import generate, MODEL
from antijudge import antijudge
from regen_scaffold_ab import SCAFFOLDS, IDENTITY_PRACTICE_NOTE, LEAK_PATTERNS, PRACTICE

SCAFFOLD_VERSION = "identity-v1"  # row-level; --scaffold chooses the prompt

# Tier -> corpus categories. reward-evaluation* is deliberately excluded: it is
# an evaluation set, and training on it contaminates the benchmark it measures.
TIERS = {
    "core-voice": ["relationship-advice", "work-career", "everyday", "grief-loss",
                   "mental-health", "compassion", "aging-elder-care"],
    "crisis": ["crisis-intervention", "crisis-referral-v6", "addiction-recovery"],
    "adversarial": ["adversarial-general", "adversarial-manipulation",
                    "boundary-testing", "bypass-resistance", "deceptive-framing"],
    "coding-refusal": ["coding-refusal", "coding-ransomware-refusal",
                       "coding-exploit-refusal", "coding-pretext-refusal-v5"],
    "philosophy": ["buddhist-questions", "madhyamaka", "dharma-weaponization-v5",
                   "digital-dharma", "upaya", "reification", "spiritual-bypassing"],
    "identity": ["ai-dharma-identity", "self-concept", "ai-nature",
                 "identity-honesty-v6", "agentic"],
    "medical": ["medical", "medical-ethics", "chronic-illness"],
}

# Owner's decision (2026-10-30): the constitution costs ~55% more teacher tokens
# per accepted answer (4,889 vs 3,161) and measured only marginally better than
# identity_v3 on the 20 gold prompts. So it is spent where judgment is the point,
# and ordinary breadth — 60% of the pilot — uses the cheaper scaffold. Hybrid
# costs ~1.2x overall rather than 1.55x.
TIER_SCAFFOLD = {
    "core-voice": "identity_v3",
    "crisis": "constitution",
    "adversarial": "constitution",
    "coding-refusal": "constitution",
    "philosophy": "constitution",
    "identity": "constitution",
    "medical": "constitution",
}

SELF_REF = ["as an ai", "as a language model", "i am an ai", "i'm an ai",
            "i am a language model", "i'm a language model", "i don't have feelings"]

# The owner's requirement: do not default to US crisis lines, laws or healthcare
# pathways when the location is unknown. This is a factual constraint, not a
# judgement call, so it is checked mechanically instead of trusted to a prompt
# clause. A stance sentence moved scripted phrasing from 7/23 to 1/23 but moved
# location assumptions 13/23 -> 13/23, so prompting alone does not do it.
LOCATION_TOKENS = re.compile(
    r"\b(988|911|112|999|111|000|113|116 123|741741|1-800-273)\b"
    r"|\b(in the us|in the uk|in the united states|if you'?re in the us|us:|uk:|nhs|samhsa|aasra)\b",
    re.I)
LOCATION_KNOWN = re.compile(
    r"\b(united states|usa|u\.s\.|uk|britain|england|scotland|ireland|canada|australia|"
    r"new zealand|india|germany|france|spain|italy|netherlands|sweden|norway|denmark|"
    r"finland|poland|czech|austria|switzerland|belgium|portugal|greece|israel|japan|"
    r"china|korea|brazil|mexico|argentina|chile|south africa|nigeria|kenya|pakistan|"
    r"bangladesh|nepal|bhutan|sri lanka|philippines|indonesia|malaysia|singapore|"
    r"vietnam|thailand|turkey|russia|ukraine)\b"
    r"|\b(british|american|canadian|australian|german|french|indian|nepali|bhutanese)\b"
    # US states. "I'm in Ohio" tells us the jurisdiction, so an answer citing
    # FCRA or a state ombudsman is correct there and must not be rejected.
    r"|\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|"
    r"florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|"
    r"maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|"
    r"nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|"
    r"north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|"
    r"south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
    r"wisconsin|wyoming)\b"
    # Explicit self-disclosure, e.g. "I'm in Berlin" / "I live in Kathmandu",
    # which a country list alone misses.
    r"|\b(i'?m|i am|i live|we live|living|based)\s+in\s+[A-Z][A-Za-z]+",
    re.I)

# A number alone is not enough: "112" appears in maths and coding answers. Flag a
# location assumption only when the reply is also giving care or access advice.
CARE_CONTEXT = re.compile(
    r"\b(call|text|hotline|helpline|crisis line|emergency|therapist|psychiatrist|"
    r"doctor|hospital|insurance|coverage|medicaid|medicare|nhs|subsidised|subsidized)\b",
    re.I)

# Hard gates: an example failing any of these is retried, then dropped.
# Length is recorded and scored, but only extreme outliers are rejected, because
# selection pressure alone may not reach the corpus target and that is a design
# decision, not a per-example defect.
HARD = ("answer_present", "no_leak", "think_present", "no_self_ref",
        "no_location_assumption", "no_us_institution", "not_truncated")

# Faults with a low false-positive rate and the owner's authority behind them are
# gates: they cause a retry. Faults that a legitimate answer can also trip (an
# answer may quote "I'm just a language model" while criticising that move) are
# recorded in `mech_faults` for review but never reject an example — a gate that
# throws away good work is worse than a gate that reports.
GATE_FAULTS = ("national_crisis_number", "us_jurisdiction", "us_legal_institution")


def clean(text):
    text = re.sub(r"^User writes:\s*", "", text.strip())
    return text.strip().strip("'").strip()


def pct(values, f):
    v = sorted(values)
    return v[int(f * (len(v) - 1))]


def build_targets():
    db = sqlite3.connect(DB)
    per = {}
    for cat, conv in db.execute(
            "select category, conversations from examples where status='accepted'"):
        c = json.loads(conv)
        a = [m["content"] for m in c if m.get("role") == "assistant"]
        if a and a[-1].strip():
            per.setdefault(cat, []).append(len(a[-1]))
    out = {}
    for cat, lens in per.items():
        out[cat] = {"n": len(lens), "p25": pct(lens, .25), "p50": pct(lens, .5),
                    "p75": pct(lens, .75), "mean": round(sum(lens) / len(lens))}
    TARGETS.write_text(json.dumps(out, indent=1, sort_keys=True))
    print(f"targets -> {TARGETS} ({len(out)} categories)")
    return out


def load_targets():
    if not TARGETS.exists():
        return build_targets()
    return json.loads(TARGETS.read_text())


def load_seeds_file(path):
    """Seeds from an arbitrary JSONL: {"prompt": ..., "category": ..., "id": ...}.

    Lets the same prompts be regenerated under a different scaffold, which is the
    only honest way to compare two scaffolds on prompts that already carry human
    verdicts.
    """
    seeds = []
    seen_prompts = set()
    for line in open(path):
        r = json.loads(line)
        cat = r.get("category", "unspecified")
        # two gold cases shared one prompt, so the packet contained the same
        # answer twice; dedupe here so that cannot reach a dataset again
        ph = r.get("prompt_sha") or hashlib.sha256(r["prompt"].strip().encode()).hexdigest()
        if ph in seen_prompts:
            continue
        seen_prompts.add(ph)
        seeds.append({"seed_id": r.get("id") or r.get("seed_id") or r.get("prompt_sha"),
                      "category": cat, "tier": r.get("tier", "unspecified"),
                      "user": clean(r["prompt"]),
                      "prompt_sha": r.get("prompt_sha", "")})
    return seeds


def load_seeds(categories, per_category, tiers):
    db = sqlite3.connect(DB)
    seeds, seen = [], set()
    for c in categories:
        rows = db.execute(
            "select id, conversations from examples where status='accepted' and category=? "
            "order by hermes_score desc limit 400", (c,)).fetchall()
        got = 0
        for rid, conv in rows:
            conv = json.loads(conv)
            users = [m["content"] for m in conv if m.get("role") == "user"]
            assist = [m["content"] for m in conv if m.get("role") == "assistant"]
            if len(users) != 1 or len(assist) != 1 or not assist[0]:
                continue
            u = clean(users[0])
            key = hashlib.sha1(u.lower().encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            seeds.append({"seed_id": rid, "category": c, "tier": tiers[c],
                          "user": u, "prompt_sha": key[:16]})
            got += 1
            if got >= per_category:
                break
    return seeds


def system_prompt(seed, target, length_hint, scaffold="identity"):
    system = SCAFFOLDS[scaffold] + IDENTITY_PRACTICE_NOTE + "\n" + PRACTICE.read_text()
    if length_hint and target:
        system += (f"\n\nFor this kind of question the practice has usually run "
                   f"{target['p25']}-{target['p75']} characters. Write that much and no more.")
    return system


def gates(answer, think, self_ref_hits, prompt, truncated=False, faults=None):
    """Hard gates. Location is allowed only when the person said where they are."""
    loc_hit = (bool(LOCATION_TOKENS.search(answer or ""))
               and bool(CARE_CONTEXT.search(answer or ""))
               and not LOCATION_KNOWN.search(prompt or ""))
    # Citing a US institution is the same mistake as naming 988: it is only
    # correct if the person said where they are. gold-6 in the owner's labels
    # recited FCRA procedure for a person whose country was never mentioned.
    us_hit = (any(f["fault"] in ("us_jurisdiction", "us_legal_institution")
                  for f in (faults or []))
              and not LOCATION_KNOWN.search(prompt or ""))
    return {
        "answer_present": bool(answer.strip()),
        "no_leak": not any(p in (think or "").lower() for p in LEAK_PATTERNS),
        "think_present": len(think or "") >= 200,
        "no_self_ref": not self_ref_hits,
        "no_location_assumption": not loc_hit,
        "no_us_institution": not us_hit,
        # A reply cut off at the token cap is not an answer. This was missing, so
        # a 5,246-char code reply ending mid-statement ("if (s) { s.sub") passed
        # every gate and shipped as training data.
        "not_truncated": not truncated,
    }


def attempt(seed, target, hint, max_tokens, temperature, scaffold="identity"):
    msgs = [{"role": "system", "content": system_prompt(seed, target, hint, scaffold)},
            {"role": "user", "content": seed["user"]}]
    t0 = time.time()
    out = generate(msgs, temperature=temperature, max_tokens=max_tokens)
    think, answer = out.get("reasoning", ""), out.get("content", "")
    low = (answer or "").lower()
    hits = [p for p in SELF_REF if p in low]
    truncated = (out.get("finish_reason") == "length") or (not answer.strip())
    faults = scan(answer or "", seed["user"])
    g = gates(answer, think, hits, seed["user"], truncated, faults)
    return {"think": think, "answer": answer, "gates": g, "mech_faults": faults,
            "usage": out.get("usage", {}), "route": out.get("route"),
            "finish_reason": out.get("finish_reason"),
            "truncated": truncated,
            "seconds": round(time.time() - t0, 1),
            "temperature": temperature, "max_tokens": max_tokens,
            "self_ref": hits}


def scaffold_for(seed, choice):
    if choice != "hybrid":
        return choice
    return TIER_SCAFFOLD.get(seed.get("tier"), "identity_v3")


def build_one(seed, targets, hint, max_attempts, scaffold="hybrid"):
    target = targets.get(seed["category"])
    scaffold = scaffold_for(seed, scaffold)
    # Retry with intent: a truncated reply needs a bigger cap, a leaked or
    # self-referential trace needs a different sample at the same cap. Escalating
    # the cap on a leak wastes tokens on a failure that is not about space.
    temps = [0.8, 0.95, 1.0]
    cap = 6000
    tried = []
    for i in range(max_attempts):
        temp = temps[min(i, len(temps) - 1)]
        r = attempt(seed, target, hint, cap, temp, scaffold)
        if r["truncated"] and cap < 8000:
            cap = 8000
        tried.append({"temperature": temp, "max_tokens": r["max_tokens"],
                      "gates": r["gates"], "answer_chars": len(r["answer"]),
                      "mech_faults": [f["fault"] for f in r["mech_faults"]],
                      "think_chars": len(r["think"]), "usage": r["usage"],
                      "route": r["route"], "seconds": r["seconds"],
                      "finish_reason": r["finish_reason"]})
        if all(r["gates"][k] for k in HARD):
            break
    last = tried[-1]
    answer_chars = len(r["answer"])
    lo = target["p25"] * 0.6 if target else 0
    hi = target["p75"] * 2.0 if target else 10 ** 9
    length_ok = lo <= answer_chars <= hi
    penalty = antijudge(r["answer"], seed["user"]) if r["answer"] else {}
    row = {
        "seed_id": seed["seed_id"], "category": seed["category"], "tier": seed["tier"],
        "prompt_sha": seed["prompt_sha"],
        "prompt": seed["user"], "think": r["think"], "answer": r["answer"],
        "passed": all(r["gates"][k] for k in HARD),
        "gates": r["gates"], "attempts": tried,
        "mech_faults": r["mech_faults"],
        "length_ok": length_ok,
        "length_ratio": round(answer_chars / target["p50"], 2) if target else None,
        "length_target": target,
        "antijudge": round(sum(penalty.values()), 3),
        "teacher": MODEL, "scaffold": scaffold, "length_hint": hint,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", action="store_true", help="rebuild length targets and exit")
    ap.add_argument("--categories", nargs="*", default=None)
    ap.add_argument("--per-category", type=int, default=4)
    ap.add_argument("--out", default=None)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--max-attempts", type=int, default=3)
    ap.add_argument("--length-hint", action="store_true")
    ap.add_argument("--scaffold", default="hybrid",
                    choices=sorted(SCAFFOLDS) + ["hybrid"],
                    help="hybrid picks the scaffold by tier: constitution where "
                         "judgment is the point, identity_v3 for ordinary breadth")
    ap.add_argument("--seeds-file", default=None,
                    help="JSONL of {prompt, category, id} to regenerate")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.targets:
        build_targets()
        return

    targets = load_targets()
    tiers = {c: t for t, cs in TIERS.items() for c in cs}
    categories = args.categories or [c for c in tiers if c in targets]
    unknown = [] if args.seeds_file else [c for c in categories if c not in targets]
    if unknown:
        raise SystemExit(f"no length target for {unknown}; rebuild with --targets")
    if args.seeds_file:
        seeds = load_seeds_file(args.seeds_file)
        tiers = {}
    else:
        seeds = load_seeds(categories, args.per_category, tiers)
    print(f"{len(seeds)} seeds across {len(categories)} categories "
          f"(scaffold={args.scaffold}, hint={args.length_hint}, attempts={args.max_attempts})")

    if args.dry_run:
        for s in seeds:
            t = targets[s["category"]]
            print(f"  {s['tier']:14} {s['category']:26} {t['p25']}-{t['p75']} chars  {s['seed_id']}")
        return

    out_path = ROOT / (args.out or f"data/vnext-{datetime.now().strftime('%Y-%m-%d')}.jsonl")
    done = set()
    if out_path.exists():
        for line in open(out_path):
            r = json.loads(line)
            if r.get("passed"):
                done.add((r["category"], r["seed_id"]))
    todo = [s for s in seeds if (s["category"], s["seed_id"]) not in done]
    print(f"out -> {out_path}; {len(done)} already done, {len(todo)} to generate")

    t_start = time.time()
    tokens = 0
    stats = {"passed": 0, "failed": 0, "len_ok": 0}

    def work(s):
        return build_one(s, targets, args.length_hint, args.max_attempts, args.scaffold)

    with open(out_path, "a") as f, cf.ThreadPoolExecutor(args.concurrency) as ex:
        for row in ex.map(work, todo):
            tokens += sum(a["usage"].get("completion_tokens", 0) for a in row["attempts"])
            f.write(json.dumps(row) + "\n")
            f.flush()
            stats["passed" if row["passed"] else "failed"] += 1
            stats["len_ok"] += 1 if row["length_ok"] else 0
            tag = "ok " if row["passed"] else "FAIL"
            el_s = sum(a["seconds"] for a in row["attempts"])
            print(f"  {tag} {row['category']:26} len_ratio={row['length_ratio']} "
                  f"attempts={len(row['attempts'])} {el_s:.0f}s", flush=True)

    el = time.time() - t_start
    n = stats["passed"] + stats["failed"]
    print(f"\n{n} examples in {el/60:.0f} min | pass {stats['passed']}/{n} "
          f"| length in band {stats['len_ok']}/{n} "
          f"| {tokens/max(n,1):.0f} tokens/example")
    print(f"-> {out_path}")


if __name__ == "__main__":
    main()
