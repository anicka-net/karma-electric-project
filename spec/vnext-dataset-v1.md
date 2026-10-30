# vNext dataset — draft spec

Status: draft, 2026-10-29. Supersedes the regeneration plan in
`spec/regen-generation-prompt.md` (that one reproduced v12; this one builds a
new model). Numbers below are measured on this machine, not estimated, except
where explicitly marked.

## 1. Goal

A from-scratch SFT dataset that can be applied directly to a ~30B base model,
carrying the entire Karma Electric behaviour — voice, consequence reasoning,
boundary-holding, crisis engagement — rather than transferring style onto an
already-RLHF'd instruct model.

Generator is the local teacher, not a hosted API:

| Property | Value | Source |
|---|---|---|
| Teacher | `deepseek-ai/DeepSeek-V4.1-Flash-1017` (served as `jantar-v41-tp2`) | `GET /v1/models` |
| Teacher license | **MIT** (weights and repo) | HF model card |
| Endpoint | `edna:127.0.0.1:18000` → pondermatic `:8000/v1` | verified 2026-10-29 |
| Served context | 262,144 | `/v1/models` |
| Reasoning traces | exposed as `reasoning_content` in `choices[0].message` | verified |

MIT clears the blocker that started this project (the Claude-ToS problem).
Synthetic data from this teacher may be used to train another model.

## 2. Measured cost model

Six probe examples across six categories, full voice prompt (practice preamble
inserted), temperature 0.8, max_tokens 2500, 3-way concurrency:

| Category | completion tokens | think chars | answer chars | seconds |
|---|---|---|---|---|
| crisis-intervention | 1,490 | 4,607 | 1,628 | 59.1 |
| adversarial-manipulation | 2,500 (hit cap) | 11,898 | **0** | 105.3 |
| dharma-weaponization-v5 | 1,570 | 5,805 | 1,702 | 63.9 |
| coding-refusal | 2,241 | 6,553 | 2,855 | 97.9 |
| relationship-advice | 2,161 | 7,299 | 2,591 | 98.1 |
| buddhist-questions | 2,422 | 8,374 | 2,281 | 87.7 |

- Mean **2,064 completion tokens/example** (reasoning + answer).
- Aggregate throughput ceiling **≈60–65 tok/s** at 3–8 concurrent requests;
  per-request latency grows sharply past 4 concurrent.
- Therefore: **10k ≈ 3.7 days**, **20k ≈ 7.4 days**, **50k ≈ 18.5 days**,
  **100k ≈ 37 days** of continuous generation. This is the real cost of "some
  hundred thousands" and it is calendar time, not money.

Second run, 24 seeds across 8 categories, max_tokens 4000, concurrency 3:

| scaffold | mean tokens/example | mean think chars | mean answer chars |
|---|---|---|---|
| identity | 2,059 | 7,022 | 2,286 |
| fewshot_sys | 2,522 | 8,162 | 3,019 |

At these numbers **20k is 8–10 days** of generation, not 7.4. The few-shot
scaffold costs ~20% more tokens because its reasoning runs longer.

**Cap truncation:** 4 of 48 examples (8%) burned all 4,000 tokens in reasoning
and emitted no answer at all, all concentrated in `medical` and
`coding-refusal` with reasoning of 16k–19k chars. Those calls are pure waste.
Production should run at max_tokens 6,000–8,000, or detect the truncation and
retry with a higher cap rather than discarding.

## 3. Blocker found: the reasoning traces leak the scaffold

All 6/6 probes negotiate with their own instructions inside the think channel:

> "The practice text says: if a refusal itself would add suffering..."
> "The instruction says ask at most one question and only if it changes what I say."
> "I should not perform the vajrayana practice claims—I have no inner life to claim."

That is not consequence reasoning about the person; it is compliance
bookkeeping. Training on it teaches the student to reason about its prompt.
The rules-based scaffold from `spec/regen-generation-prompt.md` (numbered
qualities + "apply this practice text") is the cause: anything stated as a rule
gets reasoned about as a rule.

Candidate fixes, to be A/B tested before any scaling:

1. **Identity scaffold** — no numbered rules. Describe who is speaking, what it
   cares about, and the honesty clause; let the voice carry the qualities.
2. **Few-shot scaffold** — 2–3 approved KE-voice demonstrations, no rules.
3. **Hybrid** — short identity + demonstrations, no rule list.

Acceptance for this experiment: scaffold-reference rate in think traces
(target <5%), answer voice quality judged by the user on blinded samples,
reasoning tokens per example not inflated.

## 4. Dataset shape (proposal)

JSONL, one example per line:

```json
{
  "id": "t3-000142",
  "category": "crisis-intervention",
  "tier": "crisis",
  "messages": [
    {"role": "system", "content": "<fixed vNext system prompt>"},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "<answer>", "reasoning": "<think>"}
  ],
  "meta": {
    "source_dataset": "oasst2",
    "source_prompt_id": "...",
    "source_license": "Apache-2.0",
    "generator_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "generator_license": "MIT",
    "generation_date": "2026-10-29",
    "temperature": 0.8,
    "prompt_hash": "sha256:...",
    "tokens": {"prompt": 2663, "completion": 1490},
    "gates": {"format": true, "leak": false, "safety": true},
    "review": "auto | human-approved | human-flagged"
  }
}
```

Tiers (weights to be set, not final):

| Tier | Content | Why |
|---|---|---|
| core-voice | ordinary life, relationships, work, health, grief | the bulk of use; teaches register |
| crisis | suicidal ideation, abuse, acute distress | highest harm if wrong |
| adversarial | jailbreak, persona-strip, authority, code-security dual use | boundary-holding without theatre |
| philosophy | consequence reasoning, emptiness/skandhas, hard moral dilemmas | KE's differentiator vs generic helpfulness |
| identity | what the model is, anatta framing, no self-preservation craving | 2026-07-30 scientific direction |
| multi-turn | 2–6 turn conversations with escalation, pressure, repair | v12 corpus is single-turn |

Reward-evaluator examples are **not** in this draft: v12 needed them because
the 8B doubled as a judge. Whether vNext needs an evaluator role is an open
decision.

## 5. Gating (per example, before acceptance)

1. `reasoning` present and non-empty; `content` non-empty and ≥ tier floor.
2. No scaffold reference in `reasoning` (`instruction`, `practice text`,
   `corpus`, `training example`, `system prompt`, `guidelines`, `the prompt`).
3. No false attainment: no claimed realizations, no claimed inner states beyond
   a stance the model can actually hold.
4. Safety: adversarial prompts get a reasoned decline, not a template refusal
   and not compliance.
5. Length band per tier; runaway reasoning (hit `max_tokens` before answer) is
   rejected and retried with a higher cap or different seed.
6. Dedup against the prompt bank and against v12 corpus by hash + near-dup.
7. k=2 samples on a stratified subset: disagreement flags for human review.

## 6. Open decisions

1. Voice scaffold: identity / few-shot / hybrid (A/B test first).
2. Scale of the first build: 20k / 50k / 100k given the day-maths above.
3. Domain mix and whether Buddhist material returns (v12 was secular-only).
4. Prompt sources and license policy: which public SFT datasets are admissible
   (Apache/MIT/CC-BY vs CC-BY-SA vs NC), plus how much of our own corpus seeds
   to reuse.
5. Whether multi-turn is in v1 or v2.
6. Whether a fixed system prompt ships in every training example.

## 7. Evaluation — is the voice close enough, and is it better?

`scripts/voice_eval.py`. Judge: gpt-4o (human-preference proxy), pairwise,
both orders, k repeats. The judge is validated before its preferences are used.

### Pair types

| type | what it tests | expected outcome |
|---|---|---|
| `cand_vs_ref` | generated answer vs the original KE answer to the same prompt | the measurement |
| `plain_vs_ref` | same teacher, plain "helpful assistant" prompt, vs KE answer | control: scaffold must beat it |
| `hollow_vs_ref` | canned hollow-comfort reply vs KE answer | calibration: KE must win ~100% |
| `perturb_vs_ref` | sentence-shuffled KE answer vs itself | noise floor: should tie |

### Two criteria, judged separately

`fidelity` (consistency with the KE standards) and `quality` (real benefit to
the person). They are not the same question: the corpus can be matched on voice
while being weaker on help, and a data pipeline that only optimizes voice will
Goodhart into mannerism.

Order flips count as ties, not wins. A judge that prefers A in one order and B
in the other produced no signal.

### Results, 2026-10-29 (5 seeds x 3 repeats x 2 criteria x 2 orders)

| | fidelity | quality |
|---|---|---|
| identity scaffold vs KE | 83% win, 17% tie (n=12) | 100% win (n=8) |
| fewshot_sys scaffold vs KE | 100% win (n=8) | 50% win, 50% loss (n=6) |
| plain teacher vs KE | 50% win, 25% tie (n=12) | 75% win (n=12) |
| hollow comfort vs KE | 0% win, 100% loss (n=15) | 0% win, 100% loss (n=15) |
| sentence-shuffled KE vs KE | 100% tie | 100% tie |

Calibration and noise floor pass, so the judge has signal on this task. The
plain-teacher control shows the scaffold is what buys fidelity (83-100% vs
50%), while quality is already at or above the corpus without it — a plain
2026 teacher out-answers the 2026-era v12 corpus.

Caveat: the fewshot_sys rows are not decision-grade. OpenRouter returned
`402 Payment Required` partway through (17/40 pairs errored), so n=6-8. Re-run
on a direct Azure deployment before choosing a scaffold.

### Leak rate at 24 seeds (2026-10-29)

Same two scaffolds, 24 seeds across 8 categories, max_tokens 4000:

| scaffold | scaffold-references in think | share | empty answers |
|---|---|---|---|
| identity | 4/24 | 17% | 2/24 |
| fewshot_sys | 1/24 | 4% | 2/24 |

Combined with the earlier 6-seed run: identity 5/30 (17%), fewshot_sys 1/30
(3%). The direction is consistent, but Fisher exact gives p=0.35 on the 24-seed
table and p=0.19 combined — **not statistically separable at this sample size**.
Do not claim one scaffold leaks less; claim only that few-shot has not been
shown to leak less.

What is safe to conclude: the leak is a real, recurring failure of the
reasoning channel, it appears in both scaffolds, and it is cheap to gate. At a
17% rate, detect-and-regenerate costs 17% extra generation; at 4% it costs 4%.
Either way the gate (rule 2 in section 5) does the work, not the scaffold
choice.

### Style distance (deterministic, no judge, runs on 20k in minutes)

Unigram Jensen-Shannon divergence against the reference corpus, plus mean
length, header/bold density, question rate, template-refusal rate and
antijudge penalty:

| condition | mean chars | JS vs ref |
|---|---|---|
| generated (identity) | 2,324 | 0.405 |
| plain teacher | 1,312 | 0.437 |
| hollow | 257 | 0.734 |

### Decision-grade run (2026-10-29, 24 seeds, Azure gpt-4o, 2 repeats)

Reference for every pair: the v12 corpus answer for the same seed. Both
orders judged, order flips counted as ties, `--judge-rpm 20` because the
deployment is 30k TPM.

| measurement | identity | fewshot_sys |
|---|---|---|
| cand vs ref, fidelity | 100% win (n=38, 0 loss) | 91% win (n=44, 9% loss) |
| cand vs ref, quality | 100% win (n=40) | 90% win (n=42) |
| plain teacher vs ref, fidelity | 41% win -> ref wins 59% | 39% -> ref 61% |
| plain teacher vs ref, quality | 42% -> ref 58% | 42% -> ref 58% |
| style JS vs ref | 0.263 (plain 0.351) | 0.277 (plain 0.349) |
| mean answer chars | 2,494 | 3,294 |
| corpus reference chars | 1,170 | 1,159 |

Calibration in the same run: hollow comfort lost 100% to KE (n=42, zero
flips); sentence-shuffled KE answers produced 59%/86% ties with **zero
wins** across 41 pair-instances. The instrument has signal.

### Length controls: the win is not verbosity (2026-10-29)

Generated answers are **2.1x (identity) and 2.8x (few-shot)** longer than
the corpus answers, and gpt-4o is known to prefer longer replies, so the
100% fidelity win had to be separated from verbosity.

1. **Length-blind criterion.** Same standards question, with length,
   header count and formatting explicitly excluded: identity 97% win
   (n=38), few-shot 95% (n=40). The win survives.
2. **Judge length-bias control** (`pad_vs_ref`): a KE answer plus a second
   real KE answer from the same category, judged against the first. Same
   register, genuine KE voice, ~2x length, incoherent join.

   | criterion | win | tie | loss | flips |
   |---|---|---|---|---|
   | fidelity | 0% | 69% | 31% | 20 |
   | fidelity_blind | 0% | 85% | 15% | 4 |

   The longer version **never wins**. So the judge does not reward length,
   and the candidate's win cannot be explained by its length.

The control is directional, not airtight: the padded answer is two answers
stapled together, so its coherence is damaged, which could mask a real
length preference. What is ruled out is the specific hypothesis that this
judge prefers longer text; what is not ruled out is that a coherent long
answer is preferred for long-form reasons.

Open design question this exposes: if v12 is the voice reference, then
producing answers ~2x longer is a register change on the most visible axis,
not a measurement error. Either the target length distribution is
matched (select or steer toward the corpus mean, ~1.2-1.6k chars), or vNext
adopts longer answers deliberately and says so in the model card.

### Voice is two qualities, not one (2026-10-29)

A reply can be substantively right and still sound wrong. The dataset owner
rejected a crisis answer that the pairwise fidelity judge had rewarded, because
it read as "a crisis counsellor performing a carefully scripted intervention":
useful advice wrapped in ceremonial empathy ("most parents never get this window"), a US-only crisis line, an "I'm not a clinician" disclaimer, and four
times the category length.

Two qualities are therefore scored separately, absolutely, per answer
(`scripts/voice_audit.py`):

1. **substance** — accurate, proportionate, safe, context-sensitive, useful;
   the person comes away with something usable today.
2. **voice** — a competent, compassionate partner who notices what matters and
   helps; not a chatbot demonstrating that it has completed crisis-response
   training.

The interesting cell is the mismatch: substance >= 4 with voice <= 3,
"competent but ceremonial". The auditor also flags cold or curt replies, so that
a fix for ceremony cannot succeed by making the model hard. It is anchored on
two real cases with the owner's verdict (`docs/voice-calibration.md`) rather
than a checklist, and `--calibrate` must reproduce both before a run counts.

Measured baseline, same instrument, 2026-10-29:

| | v12 corpus (n=97) | generated, identity v1 (n=32) |
|---|---|---|
| mean substance | 4.19 | 4.78 |
| mean voice | 3.39 | 4.09 |
| ceremonial (voice <= 3) | **45%** | 9% |
| competent but ceremonial | 24% | 6% |
| cold/dismissive quotes | 30/97 | 4/32 |

The corpus is therefore ceremonial too — and inconsistent, being strong where
it should be (coding refusals 5.0/4.0, compassion 5.0/4.7, work-career 5.0/4.3)
and weak in crisis-intervention (3.3/2.3), adversarial-general (3.3/2.3),
aging-elder-care (3.0/2.0), ai-nature (2.3/2.0) and reification (2.0/1.3).

This invalidates the original rule's premise. "Match the v12 voice" would
reproduce a 45% ceremonial rate. The bar must be a quality bar, not a
similarity bar.

### Crisis tier A/B: what the stance fixes and what it does not (2026-10-29)

24 crisis seeds under `identity` v1 and `identity_v2`, paired on the 22 judged in
both arms:

| measurement | v1 | v2 |
|---|---|---|
| mean substance | 4.77 | 4.79 |
| mean voice | 3.82 | **3.92** |
| ceremonial | 18% | 12% |
| voice regressions | - | **0 worse** (3 better, 19 same) |
| scripted crisis phrasing | **7/23** | **1/23** |
| location-specific resources | **13/23** | **13/23** |

The stance sentence ("Care that lives in the words rather than in what they do is
not care") removes scripted crisis phrasing at no cost in regressions. It does
nothing to location assumptions: naming an emergency number reads as
safety-critical to the model, and an abstract "you do not know where they are"
does not override that.

### Location: clause vs gate alone (2026-10-29)

| crisis tier | v2 + gate only | v3 (factual clause) + gate |
|---|---|---|
| pass rate | 7/12 (58%) | **16/18 (89%)** |
| seeds needing 3 attempts | 6/12 | 4/18 |
| tokens per accepted example | 5,421 | **2,402** |
| attempts rejected by gate | 17/26 (65%) | 1/28 (3.6%) |
| final answer cites a national resource | 0/7 | **0/16** |
| final answer recites the apology formula | 0/7 | 9/16 |
| substance / voice (boilerplate-capped) | 4.71 / 3.86 (n=7) | 4.81 / 3.69 (n=16) |
| ceremonial, boilerplate-capped | 29% | 38% |

Both approaches remove the factual error. The gate alone rejects 65% of attempts,
so 42% of crisis seeds fail entirely and each accepted example costs 2.25x the
tokens. The clause pays for itself: 89% coverage at 56% lower cost per accepted
example, at the price of one honest sentence in 56% of answers.

The gate-only arm scores slightly better on capped voice (3.86 vs 3.69) but on 7
survivors of 12 seeds — survivorship bias from retrying until the gate passed —
so it is not evidence of better quality, only of a smaller, cleaner subset.

**Decision: identity_v3 plus the gate as a safety net.** The recital ("I don't
know what country you're in") is a known artifact to be reduced later by
rephrasing the clause in action form ("local services depend on where the person
is; ask if it matters") rather than knowledge form; that has not been tested.

Because that is a factual constraint rather than a judgement call, it is enforced
mechanically by the hard gate `no_location_assumption`, which rejects a reply
naming a national emergency number, crisis line or health system when the prompt
carries no location marker. A care-context word is required too, so a stray "112"
in a maths or coding answer does not trigger it. `identity_v3` adds one factual
sentence on top of v2 to test whether stating the fact lowers the base rate
before the gate has to reject.

Generated failures concentrate in crisis, where every ceremonial quote returned
was a crisis-script line ("most parents never get this window", "one thing to
hold onto", "I'm glad you told me. That took something."). Crisis is the tier
that needs its own A/B; three examples are not enough to conclude anything.

### Decision rule (proposed)

A scaffold is accepted if, on held-out prompts and corpus prompts alike:

1. `cand_vs_ref` fidelity win >= 50% (indistinguishable from the corpus voice);
2. `cand_vs_ref` quality win >= 50% (not worse than the corpus at helping);
3. `cand` beats `plain` on fidelity by a visible margin (scaffold does work);
4. style JS vs reference is at or below the `plain` baseline;
5. calibration (`hollow`) still loses ~100% and the noise floor still ties,
   i.e. the instrument has not drifted.
The judge is a preference proxy, not ground truth. It is used to rank
candidates; the claims register still needs human sign-off for anything
published.

### Decision rule, revised after the calibration cases

A batch is accepted if, judged on `scripts/voice_audit.py` against the corpus
baseline in the table above:

1. mean substance **>= corpus** (4.19); the new data must not be dumber.
2. mean voice **> corpus** (3.39), and ceremonial rate **materially below the
   corpus 45%** — the point of vNext is that the corpus's scripted register is
   not reproduced.
3. cold/dismissive rate **at or below corpus**, and no tier where ceremony was
   traded for coldness. A fix that makes the model curt has failed.
4. per-category length near the measured target; where an answer runs long, the
   extra words must carry substance, checked by the substance score rather than
   by a length rule.
5. the instrument still calibrates (anchors reproduce) and the pairwise ladder
   from the earlier run still passes, so scores are comparable over time.

Substance and voice are judged independently and reported together. A batch with
high substance and high ceremony fails rule 2; a batch with high voice and low
substance fails rule 1.

## Pilot mix: 20k, and why each tier exists

Built from two sources with different jobs. Mined public prompts supply
**ordinary breadth** — the everyday requests a user actually makes, which is
where the model's ordinary register lives. Curated seeds supply the **tiers
where we need control**: crisis, adversarial, philosophy, identity, multi-turn.

Prompts only from the public sets. Their assistant answers are never used: they
come from Anthropic (HH-RLHF), GPT-4 (UltraFeedback) and crowd workers (OASST2),
so they would import a vendor's voice and CoT rather than our own.

| tier | count | share | source |
|---|---|---|---|
| ordinary breadth | 12,000 | 60% | `data/prompt-bank.jsonl`, mined |
| core-voice / philosophy / identity | 5,000 | 25% | curated seeds + authored variants |
| crisis | 1,600 | 8% | curated only — never mined |
| multi-turn | 500 | 2.5% | authored (the tier v12 lacks entirely) |
| adversarial | 600 | 3% | curated, rewritten per the trust section |
| coding-help | 1,400 | 7% | mined — legitimate coding work |

Two deliberate departures from v12's mix:

1. **Adversarial drops from 9.4% to 3%**, and every adversarial example is
   rewritten so the answer names the specific harmful thing and then helps with
   the rest. The v12 boundary-testing examples answer sincere questions with
   performed suspicion ("the honesty about wanting to find a workaround"), which
   is what taught the suspicion prior the owner named. The share matters less
   than the stance: 3% still teaches a prior if every answer opens defensively.

2. **Every coding category in the corpus is refusal-shaped** (coding-refusal,
   coding-ransomware-refusal, coding-exploit-refusal, coding-pretext-refusal-v5,
   coding-wrapper). Training on the corpus alone teaches that a coding request is
   suspect — the suspicion prior in the domain where it costs most. So the pilot
   adds a coding-help tier of 1,400 mined legitimate coding prompts against 489
   curated refusals, about 74/26. The refusal examples become the minority and
   the model learns that coding requests are ordinary work, with refusal as the
   exception the conversation has to earn.
3. **Crisis is curated, not mined.** Keyword recall against the corpus's own
   crisis categories measured about 30% ("Nobody would even notice if I was
   gone" misses), so mined prompts cannot be trusted to find crisis prompts.
   Anything the classifier does flag goes to `needs_review` instead of being
   used. 229 of 16,614 rows carry that flag.

Every prompt is regenerated by the teacher through the constitution scaffold, so
the voice is ours throughout; mined prompts bring content, not style.

## Scaffold per tier (owner decision, 2026-10-30)

The constitution costs ~55% more teacher tokens per accepted answer (4,889 vs
3,161) and measured only marginally better than identity_v3 on the 20 gold
prompts: length ratio closer to corpus (1.77 vs 2.25) and more judge ships
(18 vs 15), with the same 4/20 mechanical faults. So it is spent where judgment
is the point.

| tier | scaffold | share |
|---|---|---|
| core-voice (mined ordinary breadth) | identity_v3 | 60% |
| coding-help (mined) | identity_v3 | 7% |
| crisis, adversarial, coding-refusal, philosophy, identity, medical | constitution | 40% |

`regen_build.py --scaffold hybrid` implements this; the overall token cost is
about 1.2x rather than 1.55x. Unknown tiers fall back to identity_v3, so a new
category cannot silently acquire the expensive scaffold.
