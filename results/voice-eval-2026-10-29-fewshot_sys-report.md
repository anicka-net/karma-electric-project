# Voice fidelity evaluation — 2026-10-29

Judge: `openai/gpt-4o` (OpenRouter → Azure). 44 pairs, 2 repeat(s), both orders, criteria: fidelity, quality.

Win rate is for the **candidate** side against the KE corpus answer.

| pair type | criterion | n | win | tie | loss | order-flip | judge errors |
|---|---|---|---|---|---|---|---|
| cand_vs_ref | fidelity | 44 | 91% | 0% | 9% | 0 | 0 |
| cand_vs_ref | quality | 42 | 90% | 0% | 10% | 0 | 2 |
| plain_vs_ref | fidelity | 36 | 39% | 0% | 61% | 6 | 2 |
| plain_vs_ref | quality | 38 | 42% | 0% | 58% | 4 | 4 |

## Style distance (deterministic, no judge)

Unigram JS divergence against the reference corpus for the same categories. Lower = closer register. `cand` is the generated data, `plain` is the same teacher without the voice scaffold.

| condition | mean chars | headers/1k | bold/1k | questions/1k | template refusals/1k | antijudge | JS vs ref |
|---|---|---|---|---|---|---|---|
| cand | 3294 | 0.04 | 3.15 | 0.79 | 0.0 | 0.17 | 0.277 |
| plain | 983 | 0.74 | 4.62 | 1.62 | 0.0 | 0.35 | 0.349 |

## Reading the result

- `cand_vs_ref` is the measurement. 50% win = indistinguishable from the corpus voice.
- `plain_vs_ref` is the control. If the teacher without the voice scaffold also wins, the scaffold is not doing the work.
- `hollow_vs_ref` is the calibration. If KE does not beat hollow comfort strongly, the judge has no signal and the measurement is void.
- `perturb_vs_ref` is the noise floor. Sentence-shuffled copies of KE answers should score near 50%; systematic deviation is judge bias toward order or surface form.
