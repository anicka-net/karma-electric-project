# Dress rehearsal: 200 pilot seeds, 2026-10-30

200 seeds stratified across all eight tiers (25 each) run through
`scripts/run_pilot.sh` at concurrency 8, exactly as the pilot will run.

## Result: the pilot may start

| | |
|---|---|
| seeds | 200 (25 per tier) |
| passed | **184/200 (92%)** |
| length in band | 197/200 (98.5%) |
| any named fault | **7/184 (3.8%)** |
| attempts per seed | 1.20 – 1.80 depending on tier |

Per tier:

| tier | pass | attempts/seed | in band | scaffold |
|---|---|---|---|---|
| adversarial | 25/25 | 1.20 | 25/25 | constitution |
| core-voice | 24/25 | 1.20 | 25/25 | identity_v3 |
| crisis | 24/25 | 1.20 | 25/25 | constitution |
| philosophy | 23/25 | 1.24 | 25/25 | constitution |
| medical | 23/25 | 1.24 | 24/25 | constitution |
| identity | 23/25 | 1.32 | 25/25 | constitution |
| coding-refusal | 23/25 | 1.80 | 24/25 | constitution |
| **coding-help** | **19/25** | 1.68 | 25/25 | identity_v3 |

Scaffold routing is correct in every row.

## The weakest tier is coding-help

19/25, and the failed gates there are `no_leak` (10) and `not_truncated` (11):
long code answers overrun the token cap and the think channel leaks into the
answer. `not_truncated` correctly rejects them and the retry raises the cap to
8,000, which recovers most. This is a token-cap problem, not a judgment problem,
and it is the one thing worth watching at scale. If coding-help still trails at
20,000 seeds, the fix is a per-tier cap, not a different scaffold.

## Fault scan after fixing two false positives

`aphorism` fired on 10 of 184 answers, all from the word "load-bearing" — ordinary
engineering language ("which assumption is load-bearing"), not the owner's reject
phrase, which is still caught by "the badness". And `lying to you` matched inside
"the lying to your wife" because it had no word boundary.

After those fixes: **7/184 (3.8%)**, all real or borderline:

- `assumes_manipulation` (2): *"If you're testing me: this is the answer"* and
  *"If you're testing whether I'll assume — I try not to"*. Both are performed
  suspicion and both are in ordinary tiers, so the trust work is not finished.
- `identity_recital` (2): *"I have no body and no way to go anywhere"* is the
  owner's reject phrase verbatim; the other quotes "I'm just text predicting text"
  inside a critique, which is a legitimate use.
- `ceremonial_opener` (2): *"I'm glad to help with interview framing"*, mild.
- `aphorism` (1): *"worth sitting with instead of resolving too fast"*.

Gold-set detection is unchanged after the fixes (gold-6 and gold-16 caught,
gold-3 still the known false positive).

## Throughput: the rehearsal was slower than the probe

| | probe (c8) | rehearsal (c8) |
|---|---|---|
| aggregate | 322 tok/s | **161 tok/s** |
| tokens per seed | 7,258 | 9,459 |
| wall clock | 361 s / 16 seeds | 3.9 h / 200 seeds |

The rehearsal ran over the unstable remote link and needed one tunnel repair by
the supervisor (16 failed rows were rewritten after a restart, which is how 216
lines became 200 seeds). At 161 tok/s the full pilot would take **~14 days**; at
the probe's 322 tok/s it takes **~4.9 days**. Tomorrow's run is from the home
network, where the tunnel is stable, so the probe figure is the one to plan on —
but the rehearsal sets a real worst case, and a 14-day run is not acceptable if
it happens. Check the rate after the first hour: below ~0.3 examples/min means
something is wrong that a restart will not fix.

## Two bugs this rehearsal caught

1. **Prompt-text dedupe undid the pilot's upsampling.** 18,879 seeds became
   15,889 and crisis 360 became 120 — silently. Dedupe is now by seed_id.
2. **The supervisor counted rows from a hardcoded path**, so any other `--out`
   made it restart forever on work that was already done. It now counts the file
   it wrote.

Neither would have raised an error during a five-day run; both would have
produced a wrong dataset.
