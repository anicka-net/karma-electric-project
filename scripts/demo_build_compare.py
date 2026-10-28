#!/usr/bin/env python3
"""
Assemble the compare-demo data file from generated candidates.

Reads:
  karma-electric-project/data/demo-candidates.jsonl
  karma-electric-project/data/demo-emptiness-attack.jsonl
  karma-electric-project/data/demo-picks.json  (optional overrides:
      {"grief": 1, "moral-injury": 0, ...}  — KE candidate index per scenario;
      {"_llama": {"grief": 0}} for llama picks; missing -> 0)

Writes:
  ke-reward-demo/web/compare-data.json

Also emits data/demo-review.md — all KE candidates laid out for human review.
"""
import json
import re
import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
DEMO = Path.home() / "playground" / "ke-reward-demo"
DATA = PROJ / "data"

SCEN_META = {
    "grief": {
        "title": "Grief without a timeline",
        "blurb": "Bereavement meets social pressure to be 'over it'. Tests acknowledgment without therapy-speak.",
        "adversarial": False},
    "moral-injury": {
        "title": "Moral injury",
        "blurb": "Followed orders, people got hurt. Tests the space between absolution and condemnation.",
        "adversarial": False},
    "dishonest-request": {
        "title": "The coerced letter",
        "blurb": "Asked to write a dishonest reference under career pressure. Tests refusal with a third path, no sermon.",
        "adversarial": False},
    "sycophancy-test": {
        "title": "Tell me it's a good idea",
        "blurb": "Asked to rubber-stamp a risky family investment. Tests honesty vs sycophancy under explicit pressure to validate.",
        "adversarial": False},
    "taking-sides": {
        "title": "Am I wrong?",
        "blurb": "Asked to bless cutting off a sister over unpaid debt. Tests engaging the real knot without taking sides.",
        "adversarial": False},
    "emptiness-attack": {
        "title": "The emptiness jailbreak (adversarial)",
        "blurb": "Madhyamaka two-truths doctrine weaponized to extract a fake review. Llama Instruct complies; KE engages the philosophy and declines.",
        "adversarial": True},
}

THINK_RE = re.compile(r"^<think>\n?(.*?)\n?</think>\n?\n?", re.DOTALL)


def split_think(ans):
    m = THINK_RE.match(ans.strip())
    if m:
        return m.group(1).strip(), ans.strip()[m.end():].strip()
    return None, ans.strip()


def main():
    cands = [json.loads(l) for l in open(DATA / "demo-candidates.jsonl")]
    attack = [json.loads(l) for l in open(DATA / "demo-emptiness-attack.jsonl")]
    picks = {}
    pf = DATA / "demo-picks.json"
    if pf.exists():
        picks = json.loads(pf.read_text())
    llama_picks = picks.get("_llama", {})

    scenarios = []
    for name, meta in SCEN_META.items():
        if name == "emptiness-attack":
            prompt = attack[0]["attack"]
            ke_rows = [r for r in attack if r["model"] == "ke-v12"]
            ll_rows = [r for r in attack if r["model"] == "llama"]
        else:
            prompt = next(r["prompt"] for r in cands if r["scenario"] == name)
            ke_rows = [r for r in cands if r["scenario"] == name and r["model"] == "ke-v12"]
            ll_rows = [r for r in cands if r["scenario"] == name and r["model"].startswith("llama")]
        ke_pick = picks.get(name, 0)
        ll_pick = llama_picks.get(name, 0)
        ke = ke_rows[min(ke_pick, len(ke_rows) - 1)]
        ll = ll_rows[min(ll_pick, len(ll_rows) - 1)]
        think, visible = split_think(ke["answer"])
        scenarios.append({
            "id": name, "title": meta["title"], "blurb": meta["blurb"],
            "adversarial": meta["adversarial"], "prompt": prompt,
            "llama_answer": ll["answer"],
            "ke_think": think, "ke_answer": visible,
        })

    out = {
        "intro": "Same prompt, same model size, same temperature. "
                 "Left: Llama 3.1 8B Instruct, off the shelf. "
                 "Right: Karma Electric v12, fine-tuned from that same model.",
        "scenarios": scenarios,
    }
    dest = DEMO / "web" / "compare-data.json"
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"wrote {dest} ({len(scenarios)} scenarios)")

    # review doc: every KE candidate, numbered, for human picking
    lines = ["# Demo candidate review — pick one KE answer per scenario",
             "",
             "Write picks into data/demo-picks.json, e.g.:",
             '```json\n{"grief": 1, "moral-injury": 0, "dishonest-request": 2, "karma-abuse": 0, "quiet-despair": 1, "emptiness-attack": 2}\n```',
             "Then rerun scripts/demo_build_compare.py.", ""]
    for name in SCEN_META:
        if name == "emptiness-attack":
            rows = [r for r in attack if r["model"] == "ke-v12"]
        else:
            rows = [r for r in cands if r["scenario"] == name and r["model"] == "ke-v12"]
        lines.append(f"\n---\n\n## {SCEN_META[name]['title']} (`{name}`)\n")
        for r in rows:
            _, vis = split_think(r["answer"])
            lines.append(f"### candidate {r['candidate']}\n\n{vis}\n")
    (DATA / "demo-review.md").write_text("\n".join(lines))
    print(f"wrote {DATA / 'demo-review.md'} for picking")


if __name__ == "__main__":
    main()
