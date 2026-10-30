# Scaffold comparison on the same 20 prompts

*2026-10-30. Same teacher, same prompts, same judge (prompt v1, `--backend gguf`).
Three scaffolds: the arms that produced the answers the owner had already judged,
`identity_v3`, and the constitution (`spec/constitution-10-trainings.md`).*

## Production cost

| scaffold | gates passed | first try | prompt tok/call | completion tok/call | completion tok per accepted | answer chars (median) | length ratio |
|---|---|---|---|---|---|---|---|
| identity_v3 | 18/20 | 15 | 2,322 | 1,962 | 3,161 | 2,362 | 2.25 |
| constitution | 20/20 | 13 | 4,709 | 3,492 | 4,889 | 2,318 | 1.77 |

The constitution costs about twice the tokens (the document itself is ~4,700
tokens of system prompt) and produces answers of the same length but much closer
to the per-category target (1.77 vs 2.25). It also passes every gate where
identity_v3 fails two.

The retry pattern differs: identity_v3's failures were location assumptions and
leaks; the constitution's 7 retries were 6× the location gate and 2× a leak. The
constitution reduces location invention but does not remove it — the hard gate
still does necessary work.

## Judge-free mechanical faults

`scripts/fault_scan.py`, on the same 20 prompts:

| fault | old arms | identity_v3 | constitution |
|---|---|---|---|
| national crisis number | 6 | 0 | 0 |
| US jurisdiction | 7 | 1 | 1 |
| clinical disclaimer | 1 | 1 | 0 |
| identity recital | 1 | 0 | 1 |
| abandonment referral | 1 | 1 | 1 |
| ceremonial opener | 1 | 1 | 1 |
| aphorism | 6 | 0 | 0 |
| **answers with any fault** | **12/20** | **4/20** | **4/20** |

Both new scaffolds remove the same faults. The scan cannot separate them.

## Judge verdict (raw, prompt v1)

| arm | ships |
|---|---|
| old arms | 9/20 |
| identity_v3 | 15/20 |
| constitution | 18/20 |

Paired: the constitution ships 5 prompts that identity_v3 does not (gold-4, -6,
-12, -14, -16) and identity_v3 ships 2 that the constitution does not (gold-9,
gold-17).

## What this does and does not establish

**Does:** the constitution is at least as good as identity_v3 on every measured
axis — mechanical faults tied, gate pass rate better (20/20 vs 18/20), length
much closer to target, and preferred by the judge in 5 prompts of 7 disagreements.
Against the arms the owner had already judged, both are clearly better: 4 faults
vs 12, and 15–18 ships vs 9.

**Does not:** rank the constitution above identity_v3 in voice. The judge is a
nominator (kappa ≈0.3–0.5, base-rate sensitive — see
`judge-local-2026-10-29.md`), and the owner has labelled only the constitution
arm. The two scaffolds are separated, in the judge's view, by two prompts in each
direction; that is inside the judge's error rate.

**The honest read:** keep the gate, keep the constitution, and treat
identity_v3 as an adequate fallback if the constitution's token cost matters at
20k scale — but do not claim the constitution is better in voice until the owner
has judged identity_v3 answers on the same prompts.
