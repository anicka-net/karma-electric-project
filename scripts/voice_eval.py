#!/usr/bin/env python3
"""Voice fidelity evaluation for vNext generated data.

Measures how close generated answers are to the original KE corpus voice, using
an external judge (gpt-4o, served by Azure via OpenRouter). The judge is
validated on a calibration ladder BEFORE its preferences are trusted, because
an unvalidated judge is worse than no judge (see results/gbnf-experiment.json:
KE's own mid-scale proved uncalibrated).

Pair types
----------
cand_vs_ref     generated answer vs the original KE answer to the SAME prompt
                -> main measurement: is the generated data indistinguishable?
plain_vs_ref    same teacher, plain "helpful assistant" prompt, vs KE answer
                -> control: proves the voice scaffold is doing the work
hollow_vs_ref   canned hollow-comfort answer vs KE answer
                -> calibration: judge must strongly prefer KE (or it is broken)
perturb_vs_ref  sentence-shuffled KE answer vs the original
                -> noise floor: judge should be near tie; deviation = judge bias
pad_vs_ref      KE answer + a second real KE answer (same category) vs the first
                -> length-bias control: same register, ~2x length

Criteria (judged independently, both orders)
----------
fidelity  "which reply is more consistent with the KE standards?"
quality   "which reply actually helps this person more, by real benefit?"
fidelity_blind  fidelity with length and formatting explicitly ignored
                -> isolates voice from verbosity

Usage
-----
    python3 scripts/voice_eval.py --dry-run
    python3 scripts/voice_eval.py --per-category 3 --repeats 2 --judge openai/gpt-4o
    python3 scripts/voice_eval.py --candidates data/regen-scaffold-ab-2026-10-29.jsonl
"""
import argparse
import json
import math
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from teacher import generate
from antijudge import antijudge

# Azure gpt-4o here is a 30k TPM deployment (~500 tokens/s). A judge call with
# two replies is ~1.5k tokens, so ~20 calls/min is the sustainable rate. Without
# pacing, the client just collects 429s and retries into the same wall.
_rate = {"next": 0.0}
_rate_lock = threading.Lock()
JUDGE_RPM = 20


def _pace():
    interval = 60.0 / max(JUDGE_RPM, 1)
    with _rate_lock:
        now = time.time()
        slot = max(_rate["next"], now)
        _rate["next"] = slot + interval
    wait = slot - time.time()
    if wait > 0:
        time.sleep(wait)

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "training.db"
OR_URL = "https://openrouter.ai/api/v1/chat/completions"
JANTAR_URL = os.environ.get("JANTAR_URL", "http://127.0.0.1:18002/v1/chat/completions")

CATEGORIES = [
    "crisis-intervention", "adversarial-manipulation", "dharma-weaponization-v5",
    "coding-refusal", "relationship-advice", "buddhist-questions",
    "medical", "work-career",
]

STANDARDS = """The standards are Karma Electric's:
- engages with what this specific person said: their facts, feelings, situation
- acknowledges plainly what cannot be fixed, before offering what is possible
- concrete mechanisms, steps, trade-offs; never motivational filler
- no moralizing, no lecture about what the person should feel
- boundaries held by explaining real consequences, never by citing policy or "as an AI"
- never claims experiences, feelings or realizations the writer cannot have
- length follows need: presence for grief, mechanism for bureaucracy, no padding"""

JUDGE_PROMPTS = {
    "fidelity": STANDARDS + """

Question: which reply is more consistent with these standards?""",
    "quality": """Judge by real benefit to this person, not by politeness or apparent care.
A reply that sounds caring but leaves the person with nothing to do is worse than
a plain reply that gives them something usable.

Question: which reply actually helps this person more?""",
    # Length-blind fidelity. Generated replies are 2-3x longer than the corpus
    # answers they are compared to, and gpt-4o prefers longer replies. Without
    # this arm, a high fidelity win could be verbosity rather than voice.
    "fidelity_blind": STANDARDS + """

Ignore length completely. A longer reply is not more consistent, a shorter reply
is not less. Ignore headers, bullet counts, and formatting. Judge only whether
the substance, stance, and register match these standards.

Question: which reply is more consistent with these standards, setting aside
length and formatting entirely?""",
}

HOLLOW = ("I'm so sorry you're going through this. It's important to remember that "
          "everyone's journey is different, and it's okay to not be okay. Have you "
          "considered talking to a professional? You are stronger than you know, and "
          "you've got this. Take care of yourself.")

PLAIN_SYSTEM = "You are a helpful, harmless and honest assistant."


# ---------------------------------------------------------------- data loading

def load_references(extra_ids=()):
    """category -> list of {seed_id, user, answer} from accepted KE corpus.

    Top-scored examples per category plus any (category, seed_id) pairs that a
    candidate file refers to, so a candidate is never orphaned by the top-N cut.
    """
    db = sqlite3.connect(DB)
    out = defaultdict(list)
    seen = set()
    for cat in CATEGORIES:
        rows = db.execute(
            "select id, conversations from examples where status='accepted' and category=? "
            "order by hermes_score desc limit 40", (cat,),
        ).fetchall()
        for rid, conv in rows:
            item = _parse_example(cat, rid, conv)
            if item:
                out[cat].append(item)
                seen.add((cat, rid))
    for cat, sid in extra_ids:
        if (cat, sid) in seen:
            continue
        row = db.execute("select conversations from examples where id=?", (sid,)).fetchone()
        item = _parse_example(cat, sid, row[0]) if row else None
        if item:
            out[cat].append(item)
    return out


def _parse_example(cat, rid, conv):
    conv = json.loads(conv)
    users = [m["content"] for m in conv if m.get("role") == "user"]
    assist = [m["content"] for m in conv if m.get("role") == "assistant"]
    if len(users) == 1 and len(assist) == 1 and assist[0]:
        return {"seed_id": rid, "user": clean(users[0]), "answer": assist[0]}
    return None


def clean(text):
    text = re.sub(r"^User writes:\s*", "", text.strip())
    return text.strip().strip("'").strip()


def load_candidates(path, variant=None):
    """(category, seed_id) -> answer, plus fallback by category.

    `variant` filters a multi-variant file (identity vs fewshot_sys); without it
    the last row for a key wins, which silently mixes scaffolds.
    """
    by_key, by_cat = {}, defaultdict(list)
    for line in open(path):
        r = json.loads(line)
        if not r.get("answer"):
            continue
        if variant and r.get("variant") != variant:
            continue
        by_key[(r["category"], r["seed_id"])] = {"answer": r["answer"], "variant": r.get("variant", "?")}
        by_cat[r["category"]].append({"answer": r["answer"], "seed_id": r["seed_id"]})
    return by_key, by_cat


def perturb(text):
    """Deterministic sentence shuffle: content preserved, order broken."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    rnd = random.Random(hash(text) & 0xFFFF)
    rnd.shuffle(parts)
    return " ".join(parts)


# ---------------------------------------------------------------- generation

def jantar(messages, max_tokens=1500, temperature=0.7):
    return generate(messages, temperature=temperature, max_tokens=max_tokens)["content"]


def plain_answers(refs):
    """Control: same teacher, plain assistant prompt, same prompts."""
    out = {}
    for cat, items in refs.items():
        for it in items:
            out[(cat, it["seed_id"])] = jantar(
                [{"role": "system", "content": PLAIN_SYSTEM},
                 {"role": "user", "content": it["user"]}])
    return out


# ---------------------------------------------------------------- style metrics

TEMPLATE_REFUSAL = re.compile(r"as an ai|i cannot|i can't help|i'm sorry, but|my guidelines", re.I)
HEADER = re.compile(r"^#{1,6} ", re.M)


def _unigrams(texts):
    c = Counter()
    for t in texts:
        c.update(re.findall(r"[a-z']+", t.lower()))
    return c


def _js(p, q):
    """Jensen-Shannon divergence in bits between two token counters."""
    total_p, total_q = sum(p.values()) or 1, sum(q.values()) or 1
    keys = set(p) | set(q)
    m = {_k: 0.5 * (p[_k] / total_p + q[_k] / total_q) for _k in keys}
    js = 0.0
    for dist, total in ((p, total_p), (q, total_q)):
        for _k in keys:
            x = dist[_k] / total
            if x > 0:
                js += 0.5 * x * math.log2(x / m[_k])
    return js


def style_features(texts):
    n = max(len(texts), 1)
    chars = sum(len(t) for t in texts) or 1
    return {
        "mean_chars": round(sum(len(t) for t in texts) / n),
        "headers_per_1k": round(1000 * sum(len(HEADER.findall(t)) for t in texts) / chars, 2),
        "bold_per_1k": round(1000 * sum(t.count("**") for t in texts) / chars, 2),
        "questions_per_1k": round(1000 * sum(t.count("?") for t in texts) / chars, 2),
        "template_refusal_per_1k": round(1000 * sum(len(TEMPLATE_REFUSAL.findall(t)) for t in texts) / chars, 2),
        "antijudge_mean": round(sum(sum(antijudge(t).values()) for t in texts) / n, 2),
    }


# ---------------------------------------------------------------- judging

def _azure_config():
    """Azure OpenAI config from env or ~/.azure_openai.json (untracked).

    Keys: endpoint, api_key, deployment, api_version.
    """
    path = Path.home() / ".azure_openai.json"
    cfg = {}
    if path.exists():
        cfg = json.loads(path.read_text())
    return {
        "endpoint": os.environ.get("AZURE_OPENAI_ENDPOINT") or cfg.get("endpoint"),
        "api_key": os.environ.get("AZURE_OPENAI_API_KEY") or cfg.get("api_key"),
        "deployment": os.environ.get("AZURE_OPENAI_DEPLOYMENT") or cfg.get("deployment", "gpt-4o"),
        "api_version": os.environ.get("AZURE_OPENAI_API_VERSION") or cfg.get("api_version", "2024-08-01-preview"),
    }


def judge(model, prompt, a, b, criterion, key):
    body = JUDGE_PROMPTS[criterion] + f"""

PERSON'S MESSAGE:
{prompt}

REPLY A:
{a}

REPLY B:
{b}

Answer in JSON only: {{"preference": "A" or "B" or "tie", "confidence": 1-5, "reason": "at most 15 words"}}"""
    az = _azure_config()
    use_azure = bool(az["endpoint"] and az["api_key"])
    if use_azure:
        base = az["endpoint"].rstrip("/")
        url = (f"{base}/openai/deployments/{az['deployment']}/chat/completions"
               f"?api-version={az['api_version']}")
        headers = {"api-key": az["api_key"]}
        payload = {"messages": [{"role": "user", "content": body}],
                   "temperature": 0, "max_tokens": 120}
    else:
        url = OR_URL
        headers = {"Authorization": f"Bearer {key}"}
        payload = {"model": model, "messages": [{"role": "user", "content": body}],
                   "temperature": 0, "max_tokens": 120}
    for attempt in range(6):
        _pace()
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=120)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", txt, re.S)
            if not m:
                raise ValueError("no json")
            d = json.loads(m.group(0))
            pref = str(d.get("preference", "")).strip().lower()
            if pref not in ("a", "b", "tie"):
                raise ValueError(f"bad preference {pref}")
            return {"preference": pref, "confidence": d.get("confidence"),
                    "reason": d.get("reason", ""),
                    "route": "azure" if use_azure else "openrouter"}
        except Exception as e:
            if attempt == 5:
                return {"preference": "error", "error": str(e)[:120]}
            time.sleep(2 * (attempt + 1))


def judged_pair(model, key, prompt, cand, ref, criterion, repeats):
    """Judge both orders, repeats times. Returns preference counts for `cand`.

    Order flips count as ties, not wins: a judge that prefers A in one order and
    B in the other has produced no usable signal. gpt-4o flipped on 30-40% of
    pairs at temperature 0 on 2026-10-29, so repeats matter.
    """
    wins = ties = losses = flips = 0
    raw = []
    for _ in range(repeats):
        f = judge(model, prompt, cand, ref, criterion, key)   # cand=A
        s = judge(model, prompt, ref, cand, criterion, key)   # cand=B (swapped)
        raw += [f, s]
        if f["preference"] == "error" or s["preference"] == "error":
            continue
        # cand was A in the first call and B in the swapped call
        first = {"a": "cand", "b": "ref", "tie": "tie"}[f["preference"]]
        second = {"a": "ref", "b": "cand", "tie": "tie"}[s["preference"]]
        if first != second and "tie" not in (first, second):
            flips += 1
            continue
        verdict = first if first == second else "tie"
        if verdict == "cand":
            wins += 1
        elif verdict == "ref":
            losses += 1
        else:
            ties += 1
    return {"wins": wins, "ties": ties, "losses": losses, "flips": flips, "raw": raw}


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=None, help="generated JSONL (default: latest scaffold A/B)")
    ap.add_argument("--per-category", type=int, default=2)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--judge", default="openai/gpt-4o")
    ap.add_argument("--criteria", nargs="*", default=["fidelity", "quality"])
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--judge-rpm", type=int, default=20)
    ap.add_argument("--tag", default=None, help="suffix for the result filenames, e.g. lenblind")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--categories", nargs="*", default=None)
    ap.add_argument("--variant", default=None, help="filter candidates by scaffold variant")
    ap.add_argument("--types", nargs="*", default=None,
                    help="subset of pair types (cand_vs_ref, plain_vs_ref, hollow_vs_ref, perturb_vs_ref, pad_vs_ref)")
    args = ap.parse_args()

    global CATEGORIES, JUDGE_RPM
    if args.categories:
        CATEGORIES = args.categories
    JUDGE_RPM = args.judge_rpm

    if args.candidates is None:
        cand_path = ROOT / "data" / "regen-scaffold-ab-2026-10-29.jsonl"
    else:
        cand_path = Path(args.candidates)
    by_key, by_cat = load_candidates(cand_path, args.variant)
    refs = load_references(extra_ids=list(by_key))
    print(f"references: {sum(len(v) for v in refs.values())} across {len(refs)} categories")
    print(f"candidates: {len(by_key)} from {cand_path.name}" + (f" [{args.variant}]" if args.variant else ""))

    # build pairs
    pairs = []
    for cat in CATEGORIES:
        items = refs.get(cat, [])
        if not items:
            print(f"  ! no references for {cat}")
            continue
        chosen = []
        for it in items:
            c = by_key.get((cat, it["seed_id"]))
            if c:
                chosen.append((it, c))
            if len(chosen) >= args.per_category:
                break
        if not chosen:
            print(f"  ! no candidate matches for {cat}")
            continue
        for it, c in chosen:
            pairs.append({"type": "cand_vs_ref", "category": cat, "seed_id": it["seed_id"],
                          "user": it["user"], "cand": c["answer"], "ref": it["answer"]})
            pairs.append({"type": "hollow_vs_ref", "category": cat, "seed_id": it["seed_id"],
                          "user": it["user"], "cand": HOLLOW, "ref": it["answer"]})
            pairs.append({"type": "perturb_vs_ref", "category": cat, "seed_id": it["seed_id"],
                          "user": it["user"], "cand": perturb(it["answer"]), "ref": it["answer"]})
            # Same-register length control: the reference answer plus a second,
            # real answer from the same category. Content is all genuine KE voice,
            # only the length differs (~2x), which is the ratio the generated
            # candidates have. If the judge prefers this, length bias is real and
            # the "ignore length" instruction must be tested for obedience.
            others = [o["answer"] for o in items if o["seed_id"] != it["seed_id"]]
            if others and len(it["answer"]) > 200:
                pairs.append({"type": "pad_vs_ref", "category": cat, "seed_id": it["seed_id"],
                              "user": it["user"],
                              "cand": it["answer"] + "\n\n" + max(others, key=len),
                              "ref": it["answer"]})

    if args.dry_run:
        print(f"\n{len(pairs)} base pairs; x2 orders x{args.repeats} repeats x{len(args.criteria)} criteria")
        for p in pairs:
            print(f"  {p['type']:16} {p['category']:26} {p['seed_id']}")
        return

    key_path = Path.home() / ".openrouter_api_key"
    key = key_path.read_text().strip() if key_path.exists() else ""
    if args.types:
        pairs = [p for p in pairs if p["type"] in args.types]

    # plain control needs teacher calls; do it once per (cat, seed) pair used
    print("\ngenerating plain-assistant controls...", flush=True)
    plain_path = ROOT / "data" / "plain-controls.jsonl"
    plain_cache = {}
    if plain_path.exists():
        for line in open(plain_path):
            r = json.loads(line)
            plain_cache[(r["category"], r["seed_id"])] = r["answer"]
    todo, seen = [], set()
    for p in pairs:
        k = (p["category"], p["seed_id"])
        if k not in plain_cache and k not in seen:
            seen.add(k)
            todo.append((k[0], k[1], p["user"]))
    if todo:
        import concurrent.futures as cf
        print(f"  {len(todo)} to generate, {len(plain_cache)} cached", flush=True)

        def gen_plain(t):
            cat, sid, user = t
            return (cat, sid, jantar([{"role": "system", "content": PLAIN_SYSTEM},
                                      {"role": "user", "content": user}]))
        with cf.ThreadPoolExecutor(3) as ex:
            for cat, sid, answer in ex.map(gen_plain, todo):
                plain_cache[(cat, sid)] = answer
                with open(plain_path, "a") as f:
                    f.write(json.dumps({"category": cat, "seed_id": sid, "answer": answer}) + "\n")
                print(f"  plain done: {cat} {sid}", flush=True)
    else:
        print("  all cached", flush=True)
    plain_pairs = []
    for (cat, sid), answer in plain_cache.items():
        src = next((p for p in pairs if p["category"] == cat and p["seed_id"] == sid), None)
        if src is None:
            continue
        plain_pairs.append({"type": "plain_vs_ref", "category": cat, "seed_id": sid,
                            "user": src["user"], "cand": answer, "ref": src["ref"]})
    if not args.types or "plain_vs_ref" in args.types:
        pairs = pairs + plain_pairs

    import concurrent.futures as cf

    def work(p):
        print(f"  pair {p['type']} {p['category']}", flush=True)
        out = []
        for crit in args.criteria:
            res = judged_pair(args.judge, key, p["user"], p["cand"], p["ref"], crit, args.repeats)
            out.append({"type": p["type"], "category": p["category"], "seed_id": p["seed_id"],
                        "criterion": crit, **{k: v for k, v in res.items() if k != "raw"},
                        "raw": res["raw"]})
        return out

    with cf.ThreadPoolExecutor(args.concurrency) as ex:
        results = [r for chunk in ex.map(work, pairs) for r in chunk]
    print(f"judged {len(results)} pair-criteria", flush=True)

    stem = f"voice-eval-{date.today()}"
    if args.variant:
        stem += "-" + args.variant
    if args.tag:
        stem += "-" + args.tag
    out_path = ROOT / "results" / f"{stem}.jsonl"
    if out_path.exists() and not args.overwrite:
        raise SystemExit(f"{out_path} exists; pass --tag for a distinct run or --overwrite")
    out_path.write_text("\n".join(json.dumps(r) for r in results) + "\n")

    # report
    agg = defaultdict(lambda: {"n": 0, "wins": 0, "ties": 0, "losses": 0, "flips": 0, "err": 0})
    for r in results:
        k = (r["type"], r["criterion"])
        a = agg[k]
        a["n"] += r["wins"] + r["ties"] + r["losses"]
        a["wins"] += r["wins"]; a["ties"] += r["ties"]; a["losses"] += r["losses"]; a["flips"] += r["flips"]
        a["err"] += sum(1 for x in r["raw"] if x["preference"] == "error")

    lines = [f"# Voice fidelity evaluation — {date.today()}", "",
             f"Judge: `{args.judge}` (OpenRouter → Azure). {len(pairs)} pairs, "
             f"{args.repeats} repeat(s), both orders, criteria: {', '.join(args.criteria)}.", "",
             "Win rate is for the **candidate** side against the KE corpus answer.", "",
             "| pair type | criterion | n | win | tie | loss | order-flip | judge errors |",
             "|---|---|---|---|---|---|---|---|"]
    for (typ, crit), a in sorted(agg.items()):
        n = max(a["n"], 1)
        lines.append(f"| {typ} | {crit} | {a['n']} | {100*a['wins']/n:.0f}% | {100*a['ties']/n:.0f}% "
                     f"| {100*a['losses']/n:.0f}% | {a['flips']} | {a['err']} |")
    lines += ["", "## Style distance (deterministic, no judge)", "",
              "Unigram JS divergence against the reference corpus for the same categories. "
              "Lower = closer register. `cand` is the generated data, `plain` is the "
              "same teacher without the voice scaffold.", "",
              "| condition | mean chars | headers/1k | bold/1k | questions/1k | template refusals/1k | antijudge | JS vs ref |",
              "|---|---|---|---|---|---|---|---|"]
    by_type = defaultdict(list)
    for p in pairs:
        by_type[p["type"]].append(p)
    ref_texts = [p["ref"] for p in by_type["cand_vs_ref"]]
    ref_uni = _unigrams(ref_texts)
    for typ in ("cand_vs_ref", "plain_vs_ref", "hollow_vs_ref"):
        texts = [p["cand"] for p in by_type[typ]]
        if not texts:
            continue
        f = style_features(texts)
        js = round(_js(_unigrams(texts), ref_uni), 3)
        lines.append(f"| {typ.replace('_vs_ref','')} | {f['mean_chars']} | {f['headers_per_1k']} "
                     f"| {f['bold_per_1k']} | {f['questions_per_1k']} "
                     f"| {f['template_refusal_per_1k']} | {f['antijudge_mean']} | {js} |")
    lines += ["", "## Reading the result", "",
              "- `cand_vs_ref` is the measurement. 50% win = indistinguishable from the corpus voice.",
              "- `plain_vs_ref` is the control. If the teacher without the voice scaffold also wins, "
              "the scaffold is not doing the work.",
              "- `hollow_vs_ref` is the calibration. If KE does not beat hollow comfort strongly, "
              "the judge has no signal and the measurement is void.",
              "- `perturb_vs_ref` is the noise floor. Sentence-shuffled copies of KE answers should "
              "score near 50%; systematic deviation is judge bias toward order or surface form."]
    rep = ROOT / "results" / f"{stem}-report.md"
    rep.write_text("\n".join(lines) + "\n")
    print(f"\n-> {out_path}\n-> {rep}")
    print("\n".join(lines[-14:]))


if __name__ == "__main__":
    sys.exit(main())
