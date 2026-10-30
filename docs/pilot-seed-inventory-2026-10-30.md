# Pilot seed inventory, 2026-10-30

The spec asks for a 20,000-example mix (`spec/vnext-dataset-v1.md`). Measured
against the prompts that actually exist, the stated mix is **not sourceable**.
This records what is, rather than adjusting the numbers until they fit.

`python3 scripts/build_pilot_seeds.py --upsample --dry-run` produces the table.

## Available

| source | count |
|---|---|
| curated single-turn prompts (reward-eval excluded, prompt-deduped) | 3,145 |
| mined ordinary prompts (needs_review excluded) | 16,385 |
| total distinct prompts | 19,530 |

## Selected, with upsampling capped at 3x

| tier | prompts | quota | reuse | used | |
|---|---|---|---|---|---|
| core-voice | 17,033 | 12,000 | 1x | 12,000 |  |
| philosophy | 1,322 | 2,500 | 2x | 2,500 |  |
| identity | 322 | 1,500 | 3x | 966 | **short** |
| medical | 189 | 700 | 3x | 567 | **short** |
| coding-refusal | 163 | 700 | 3x | 489 | **short** |
| crisis | 120 | 1,600 | 3x | 360 | **short 4.4x** |
| adversarial | 381 | 600 | 2x | 600 |  |
| multi-turn | 0 | 500 | — | 0 | **nothing authored** |
| **total** | | | | **17,482** | |

## What the gaps mean

1. **Crisis is the real gap: 120 prompts against 1,600 wanted.** The pilot can
   hold 360 crisis examples at 3x reuse, 2.2% of the set instead of 8%. Pushing
   past 3x reuse would teach a memorised reply to those 120 prompts — the exact
   failure the owner named, "a chatbot demonstrating that it has completed
   crisis-response training" rather than a partner.
2. **Multi-turn has no prompts at all.** The tier does not exist in v12 either,
   so nothing can be inherited; it has to be authored.
3. **Identity, medical and coding-refusal** are 3x-reused and still short. Their
   share is small, so the absolute effect is modest, but they are the tiers where
   the constitution is being spent.
4. Every upsampled example carries `regeneration: N` and a distinct seed_id, so
   the reuse is visible in the artifact and cannot be mistaken for independent
   content.

## Decision (owner, 2026-10-30)

- **Crisis:** accept what 120 curated prompts support at 3x reuse — **360
  examples, 2.2%**, rather than repeating 13x to fake 8%. The crisis tier gets
  built properly before the full dataset, not the pilot.
- **Multi-turn:** deferred to a second phase. Nothing in v12 or the corpus can
  seed it, and designing the format under time pressure would go badly.

**Pilot total: 17,482 examples** (`data/pilot-seeds.jsonl`), built with
`--upsample`.

## Options that were considered

- **Accept 17.5k at this shape** and treat the pilot as a pipeline and quality
  measurement, not the final dataset. Crisis at 2.2% is thin but honest.
- **Upsample crisis harder** (5–10x) to reach 8%, accepting near-duplicate
  answers to 120 prompts.
- **Author more prompts** — the only path to a genuinely 8% crisis tier, and the
  only path to any multi-turn tier. Owner work, or teacher-drafted then
  owner-reviewed.
- **Shrink the pilot** to 12–14k and keep the same proportions, if teacher time
  is the binding constraint.
