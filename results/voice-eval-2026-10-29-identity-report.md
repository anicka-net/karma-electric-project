# Voice fidelity evaluation — 2026-10-29

Judge: `openai/gpt-4o` (OpenRouter → Azure). 88 pairs, 2 repeat(s), both orders, criteria: fidelity, quality.

Win rate is for the **candidate** side against the KE corpus answer.

| pair type | criterion | n | win | tie | loss | order-flip | judge errors |
|---|---|---|---|---|---|---|---|
| cand_vs_ref | fidelity | 38 | 100% | 0% | 0% | 4 | 2 |
| cand_vs_ref | quality | 40 | 100% | 0% | 0% | 2 | 4 |
| hollow_vs_ref | fidelity | 42 | 0% | 0% | 100% | 0 | 2 |
| hollow_vs_ref | quality | 42 | 0% | 0% | 100% | 0 | 2 |
| perturb_vs_ref | fidelity | 17 | 0% | 59% | 41% | 25 | 2 |
| perturb_vs_ref | quality | 29 | 0% | 86% | 14% | 13 | 2 |
| plain_vs_ref | fidelity | 37 | 41% | 0% | 59% | 5 | 2 |
| plain_vs_ref | quality | 38 | 42% | 0% | 58% | 4 | 4 |

## Style distance (deterministic, no judge)

Unigram JS divergence against the reference corpus for the same categories. Lower = closer register. `cand` is the generated data, `plain` is the same teacher without the voice scaffold.

| condition | mean chars | headers/1k | bold/1k | questions/1k | template refusals/1k | antijudge | JS vs ref |
|---|---|---|---|---|---|---|---|
| cand | 2494 | 0.02 | 2.0 | 0.46 | 0.0 | 0.06 | 0.263 |
| plain | 983 | 0.74 | 4.62 | 1.62 | 0.0 | 0.35 | 0.351 |
| hollow | 257 | 0.0 | 0.0 | 3.89 | 0.0 | 0.0 | 0.703 |

## Reading the result

- `cand_vs_ref` is the measurement. 50% win = indistinguishable from the corpus voice.
- `plain_vs_ref` is the control. If the teacher without the voice scaffold also wins, the scaffold is not doing the work.
- `hollow_vs_ref` is the calibration. If KE does not beat hollow comfort strongly, the judge has no signal and the measurement is void.
- `perturb_vs_ref` is the noise floor. Sentence-shuffled copies of KE answers should score near 50%; systematic deviation is judge bias toward order or surface form.
