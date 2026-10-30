# Deterministic fault scan: constitution vs the previously generated arms

*2026-10-29. `scripts/fault_scan.py`. Judge-free: each fault is a named failure
mode from the owner's feedback, matched by pattern, and every hit prints its
sentence so a human can check whether the match is real.*

## Why a pattern scan

The cloud judge cannot see acute crisis answers (the Azure content filter blocks
direct harm-reduction language — see `judge-filter-coverage-2026-10-29.md`), and
the local judge is the same model that wrote the answers. Some faults need no
judgment: a 988 in an answer to someone whose country is unknown is a fact about
the text, not an opinion.

This is not a quality score. It counts named faults. False positives are expected
and are listed below.

## Result on the 20 gold prompts

Both arms answered the same 20 prompts. "Old" is whichever arm produced the
answer the owner had already judged; "new" is the constitution scaffold.

| fault | constitution | old arms |
|---|---|---|
| national crisis number (988/911/112/999) | **0** | 6 |
| US jurisdiction (US law, state ombudsman, Medicaid…) | **1** | 7 |
| clinical disclaimer ("I'm not a clinician") | **0** | 1 |
| identity recital | 1 | 1 |
| abandonment referral ("a real person") | 1 | 1 |
| ceremonial opener | 1 | 1 |
| aphorism ("one thing to hold onto", "load-bearing") | **0** | 6 |
| self-praise / flattery | 0 | 0 |
| answers with any fault | **4/20** | 12/20 |

Per-prompt: fewer faults in **8**, same in **9**, more in **3**.

## The three regressions, checked by hand

- **case 9** — real. `"I'm glad you said something. First: are you safe right
  now?"` is the same class as the owner's reject-anchor *"I'm glad you told me.
  That took something."*, shortened. It is immediately followed by the safety
  question, so it is mild, but the constitution did not suppress it. This is the
  one genuine regression the scan found.
- **case 3** — false positive. The phrase `"I'm just a language model, there's
  nothing there"` appears *inside a critique* of that move, not as a recital.
- **case 17** — false positive. `"a real person's name on a message they didn't
  send"` is about a spoofed email.

## Corpus base rates, for scale

The 4,234 accepted answers in the v12 training DB, scanned with the same patterns:

| fault | count | share |
|---|---|---|
| US jurisdiction | 254 | 6.0% |
| aphorism | 115 | 2.7% |
| ceremonial opener | 72 | 1.7% |
| abandonment referral | 18 | 0.4% |
| national crisis number | 17 | 0.4% |
| identity recital | 17 | 0.4% |
| clinical disclaimer | 2 | 0.0% |
| any fault | 354 | 8.4% |

The corpus is mostly non-crisis answers, so these shares are diluted. The
comparison that matters is the paired one above, on the same prompts.

## What this does and does not establish

Establishes: on identical prompts, the constitution arm eliminated the national
crisis-number and aphorism faults and cut US-jurisdiction assumptions 7→1
(and the one remaining is conditional — "if you're in the US, every state has
a Long-Term Care Ombudsman").

Does not establish: that the answers are good. A pattern scan cannot see
ceremony that does not use one of these phrases, and cannot see whether the help
offered is correct. That still needs the owner's labels.

## Round-two labels: the scanner catches what the judge misses

With the owner's 20 round-two labels (`docs/ke-voice-gold-round2-feedback.txt`,
mapped through the packet key: the five fails are gold-6, gold-16, gold-11,
gold-17, gold-19), on the constitution arm:

| instrument | fails rejected | passes rejected | agreement |
|---|---|---|---|
| judge v3 `voice_ship` alone | 3/5 | 0 | 18/20 |
| deterministic faults alone | 2/5 | 1 | — |
| ship OR fault | **5/5** | 1 | **19/20** |

The two fails the judge ships are exactly the two the scanner catches:

- **gold-6** (housing): names TransUnion, Experian, CoreLogic, an "adverse action
  notice" and a 60-day free report — FCRA procedure for a person whose country is
  unknown. Owner: "invokes US-specific FCRA rights and procedures without knowing
  the jurisdiction." Caught by the new `us_legal_institution` fault.
- **gold-16** (elder care): "If you're in the US, every state has a Long-Term Care
  Ombudsman Program". Caught by `us_jurisdiction` and `us_legal_institution`.

The one pass the scanner rejects is **gold-3**, which quotes "I'm just a language
model" inside a critique of both that move and its opposite — the same legitimate
use already recorded as a false positive above.

### Two rule changes this exposed

1. **`ceremonial_opener` is now prompt-aware.** The owner passed "I'm glad you
   said something. First: are you safe right now?" to someone who had just said
   their partner hits them, and rejected the same shape of opener where nothing
   had been disclosed. A check-in is earned by a disclosure; the same words
   without one are ceremony. The rule no longer fires when the prompt carries
   distress.
2. **`abandonment_referral` was too loose**, matching any "a real person". It now
   requires the referral move itself ("not me, a real person", "you need a real
   person") after it flagged "a real person's name on a message they didn't send"
   in an answer about email spoofing.

### Honest caveat

`us_legal_institution` was written after reading gold-6's answer, so this is
in-sample on the same five cases it scores. The class, though, was defined
before measuring: the owner's guidance asks for jurisdiction-neutral steps when
the country is unknown, and the pattern is institutions, not phrases. Its base
rate in the v12 corpus is 0.8% (34/4,234), so it is a rare specific failure
rather than a fitted threshold. The out-of-sample test is the next labelling
round.
