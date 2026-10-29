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
