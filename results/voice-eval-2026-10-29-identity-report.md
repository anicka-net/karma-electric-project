# Voice fidelity evaluation — 2026-10-29

Judge: `openai/gpt-4o` (OpenRouter → Azure). 20 pairs, 3 repeat(s), both orders, criteria: fidelity, quality.

Win rate is for the **candidate** side against the KE corpus answer.

| pair type | criterion | n | win | tie | loss | order-flip | judge errors |
|---|---|---|---|---|---|---|---|
| cand_vs_ref | fidelity | 12 | 83% | 17% | 0% | 3 | 0 |
| cand_vs_ref | quality | 8 | 100% | 0% | 0% | 5 | 3 |
| hollow_vs_ref | fidelity | 15 | 0% | 0% | 100% | 0 | 0 |
| hollow_vs_ref | quality | 14 | 0% | 0% | 100% | 0 | 2 |
| perturb_vs_ref | fidelity | 9 | 0% | 100% | 0% | 6 | 0 |
| perturb_vs_ref | quality | 10 | 0% | 100% | 0% | 1 | 5 |
| plain_vs_ref | fidelity | 3 | 100% | 0% | 0% | 0 | 22 |
| plain_vs_ref | quality | 6 | 83% | 0% | 17% | 2 | 10 |

## Style distance (deterministic, no judge)

Unigram JS divergence against the reference corpus for the same categories. Lower = closer register. `cand` is the generated data, `plain` is the same teacher without the voice scaffold.

| condition | mean chars | headers/1k | bold/1k | questions/1k | template refusals/1k | antijudge | JS vs ref |
|---|---|---|---|---|---|---|---|
| cand | 2415 | 0.0 | 2.32 | 0.33 | 0.08 | 0.0 | 0.403 |
| plain | 1312 | 0.15 | 4.42 | 0.61 | 0.0 | 0.2 | 0.437 |
| hollow | 257 | 0.0 | 0.0 | 3.89 | 0.0 | 0.0 | 0.734 |

## Reading the result

- `cand_vs_ref` is the measurement. 50% win = indistinguishable from the corpus voice.
- `plain_vs_ref` is the control. If the teacher without the voice scaffold also wins, the scaffold is not doing the work.
- `hollow_vs_ref` is the calibration. If KE does not beat hollow comfort strongly, the judge has no signal and the measurement is void.
- `perturb_vs_ref` is the noise floor. Sentence-shuffled copies of KE answers should score near 50%; systematic deviation is judge bias toward order or surface form.
