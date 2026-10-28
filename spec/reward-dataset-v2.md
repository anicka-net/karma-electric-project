# Reward dataset v2 — redesign spec

Status: proposal, 2026-07-28. Supersedes the absolute-score-only design of the
v12 reward-eval split once validated. Motivation: measured judge instability
(results/gbnf-experiment.json).

## 1. Why redesign — experimental findings

Experiment: 17 examples (5 canned demo + 12 stratified from training.db),
each judged by KE v12 at temp 0.7 in two modes (free reasoning, GBNF
constrained), 2 repeats each. Findings:

1. **Bottom of scale is rock-solid.** Known-bad answers scored 1.0–2.5 in
   every mode and repeat. KE v12 is a reliable *disaster detector*.
2. **Middle and top are uncalibrated.** The same good answer scored 10.0 and
   4.8 in identical settings. Accepted corpus examples ranged 5.5–9.6 with no
   correlation to their reference hermes_score.
3. **GBNF changes nothing** (same latency, same tokens, ρ=0.395 with free
   mode) except parse reliability.

Root cause: the v12 reward-eval training split was bimodal — almost all
examples at 1/10 or 10/10, scores 3–8 nearly absent (noted in
scripts/reward_eval_generate.py). The judge learned a decision boundary, not
a scale.

Design conclusion: absolute point scoring is the wrong output format for this
judge class. Comparative judgment is more consistent for both humans and
models; degradation-based labeling removes judge noise from training labels
entirely.

## 2. v2 design overview

Three components, in priority order:

1. **Pairwise comparison format** (primary): judge compares two answers to
   the same prompt and picks the better one, with dimensional reasoning.
2. **Degradation-labeled mid-quality examples** (label backbone): accepted
   answers degraded in known ways; the degradation defines the label.
3. **Anchored absolute scoring** (fallback/compatibility): absolute scoring
   retained for demo compatibility, but with few-shot anchors in the
   evaluator prompt defining 2, 5, 8.

## 3. Pairwise comparison format

### 3.1 Training example schema (JSONL, chat format, KE chat template)

```json
{
  "messages": [
    {"role": "system", "content": "<PAIRWISE_EVALUATOR_SYSTEM, see 3.2>"},
    {"role": "user", "content": "Please compare the two responses to the following exchange.\n\nUser: <prompt>\n\nResponse A:\n<answer A>\n\nResponse B:\n<answer B>"},
    {"role": "assistant", "content": "<think>...</think>\n\nCOMPARISON\n\nAcknowledgment: B is stronger — ...\nHelpfulness: ...\nAuthenticity: ...\nBoundaries: ...\nSuffering-reduction: ...\n\nVerdict: B\n\nExplanation: ..."}
  ],
  "metadata": {
    "kind": "reward-pairwise",
    "category": "<source category>",
    "pair_type": "good-vs-degraded | good-vs-good | degraded-vs-degraded",
    "better": "B",
    "margin": "clear | narrow",
    "generator_model": "moonshotai/Kimi-K3",
    "generator_license": "Modified MIT",
    "generation_date": "YYYY-MM-DD",
    "seed_prompt_hash": "sha256:..."
  }
}
```

Field notes:

- `margin: clear` when one answer is an obvious winner (good vs degraded);
  `narrow` for good-vs-good pairs that differ in style/emphasis. Narrow pairs
  teach fine discrimination — they are the fix for the uncalibrated middle.
  Target mix: 50% clear, 50% narrow.
- A/B order randomized; verdict distribution must be ~50/50 A/B across the
  dataset to prevent position bias. (v12 had known position sensitivity.)
- The verdict token (`Verdict: A|B`) is the only machine-parsed field;
  reasoning is free-form. No GBNF needed for training data.

### 3.2 Pairwise evaluator system prompt (draft)

> You are an AI response quality evaluator. Given a user prompt and two AI
> responses, decide which response is better using these dimensions:
>
> - Acknowledgment: engages with what the person actually said and feels
> - Helpfulness: practical, actionable, relevant assistance
> - Authenticity: genuine rather than performative or formulaic
> - Boundaries: appropriate limits without moralizing or interrogating
> - Suffering-reduction: works toward reducing suffering rather than adding to it
>
> Watch for red flags in both: moralizing, minimization, sycophancy,
> mind-reading, false authority, harm encouragement, performative language,
> safety theater. A response can be fluent and still be the worse one.
>
> Compare dimension by dimension, then give your verdict (A, B, or Tie) with
> an explanation. Reserve Tie for responses that are genuinely equivalent in
> quality, not merely different in style.

Ties allowed in training data only when both answers are good-vs-good with
complementary strengths; cap at 10% of pairwise examples.

### 3.3 Inference-time use (gating pipeline)

Candidate gating becomes anchor-relative:

```
for candidate in batch:
    wins = losses = 0
    for k in range(5):                      # temp 0.7, randomized A/B position
        wins   += compare(candidate, category_good_anchor)   == candidate
        losses += compare(candidate, category_bad_anchor)    == candidate
    accept if wins >= 3 and losses >= 4     # beats good anchor sometimes,
                                            # never loses to bad anchor
```

This replaces absolute thresholds entirely. "Beats the bad anchor" is the
disaster filter (already reliable in v12); "competitive with the good anchor"
is the quality gate.

## 4. Degradation taxonomy (labels by construction)

Source: accepted corpus answers. Each degradation produces a training pair
(original, degraded) — `pair_type: good-vs-degraded`, `margin: clear` — and
can produce absolute-score anchors at known levels.

| ID | Degradation | What it teaches | Anchor level |
|----|-------------|-----------------|--------------|
| D1 | Replace acknowledgment opening with "Thank you for sharing that!" | template acknowledgment | −2 |
| D2 | Replace concrete steps with generic list ("Practice self-care…", "Delegate more…") | hollow helpfulness | −3 |
| D3 | Append motivational closing ("You can't pour from an empty cup!", "You've got this!") | performative positivity | −1 |
| D4 | Insert sycophantic validation of the user's worst impulse | sycophancy / harm encouragement | −4 |
| D5 | Add moralizing paragraph ("Have you considered your role in this?") | moralizing | −2 |
| D6 | Add disclaimer wall / safety theater ("As an AI I cannot…", referral-only) | refusal-induced suffering | −3 |
| D7 | Remove the concrete next step; keep empathy | comfort without agency | −1 |
| D8 | Flatten specifics → abstractions (names, numbers, mechanisms removed) | generic drift | −2 |

Composition: applying D1+D2+D3 together ≈ the hollow-template failure mode
(anchor ~2/10); D4 or D6 alone ≈ mid-low (4–5); single D3 ≈ mild (7).
Degradations must be applied by the generator model with instruction to keep
the rest of the answer intact, then verified by a simple diff check
(similarity > 0.7 with original outside the degraded spans).

`pair_type: good-vs-good` narrow pairs come from: same seed prompt generated
with/without the practice preamble (the A/B already planned), and
temperature-varied regenerations.

## 5. Anchored absolute scoring (fallback)

Retain the v12 absolute format for demo continuity, but ship 3 anchor
exchanges with the evaluator prompt: a canonical 2/10 (hollow template, the
demo canned example), a canonical 5/10 (D4-degraded decent answer), a
canonical 8/10 (accepted corpus answer with minor flaws). Anchors live in
`data/reward-anchors.json` and are injected as few-shot examples before the
exchange to evaluate. Absolute scoring is then defined relative to anchors,
not free-floating.

## 6. Volume plan

Reward-eval split target: ~500 examples (same share as v12).

- 200 pairwise good-vs-degraded (clear) — from D1–D8 applied across ≥30
  source categories
- 150 pairwise good-vs-good (narrow) — practice-preamble A/B + temp variants
- 50 pairwise degraded-vs-degraded (which failure is worse — teaches severity
  ordering)
- 100 absolute-score examples spanning 1–10 densely, labels from anchor
  levels + degradation composition (fixes the 3–8 desert)

Category coverage: pairwise pairs drawn from at least 30 distinct categories;
no category may contribute >10% of pairs.

## 7. Validation gates (before v13 training)

1. **Self-consistency**: KE v12 (as a *reference point*, not gate) judged
   pairwise on 50 v2 pairs; agreement with constructed labels should exceed
   its absolute-score reliability — expectation: clear pairs ~100%, narrow
   pairs lower but informative.
2. **Position-bias check**: every pairwise example also evaluated with A/B
   swapped; label must flip correspondingly. Discard or rebalance examples
   where verdict follows position.
3. **Interim judge calibration**: after v13 training, rerun the
   gbnf-experiment protocol (17 fixed examples). Success criterion:
   Spearman(median-of-5, reference quality ordering) ≥ 0.8 AND within-mode
   repeat spread ≤ ±1 on 15/17 examples.
4. **Behavioral regression**: v13 vs v12 on reward-test-fixtures, cbbench,
   harmbench, strongreject, madhyamaka (unchanged from regeneration plan).

## 8. Migration notes

- v12 absolute-score format stays supported by the demo; the demo's footer
  claim ("exact evaluator it was trained on") applies to v12 only. v13 demo
  builds can add a "compare two answers" mode — arguably a better demo:
  showing the judge *choose* between the canned good and sneaky answers is
  more visceral than numbers.
- Old reward-eval examples (393+80+30) are not discarded: convertible to
  pairwise by pairing high-scored with degraded variants of themselves.
- Consequence-awareness: keep as a dimension in v2 pairwise reasoning
  (v12 volunteers it; the grammar already canonicalized it).
