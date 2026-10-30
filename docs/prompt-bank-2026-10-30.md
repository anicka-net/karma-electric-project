# Prompt bank, 2026-10-30

Generated artifact, not committed. Regenerate with:

```bash
python3 scripts/mine_prompts.py --out data/prompt-bank.jsonl --per-source 6000
python3 scripts/classify_prompts.py --bank data/prompt-bank.jsonl
```

`data/*` is gitignored; this manifest records what the current build contains.

## Build

| | |
|---|---|
| rows | 16,614 |
| sha256 (first 16) | `c59c4acc4beab51c` |
| median prompt length | 92 chars |
| mean | 218 chars |
| p90 | 600 chars |
| max | 1,499 chars |
| under 20 chars | 137 |
| over 1,200 chars | 212 |
| exact duplicates surviving | 3 |

| source | licence | kept |
|---|---|---|
| OASST2 | Apache-2.0 | 4,989 |
| HH-RLHF | MIT | 5,026 |
| UltraFeedback | MIT | 5,798 |
| TruthfulQA | Apache-2.0 | 801 |

Excluded on licence: Dolly (CC-BY-SA), LMSYS-Chat-1M (CC-BY-NC), and the
GPT-4-distilled sets (OpenOrca and similar).

Deduped against the 4,234 accepted v12 corpus prompts: 4,213 exact hashes and
4,234 five-word shingle sets as the seed, so nothing already in the corpus is
re-mined.

Prompts only. The public sets' assistant answers are never used — they come from
Anthropic, GPT-4 and crowd workers, so they would import a vendor voice and a
vendor chain of thought. Every prompt in the pilot is re-answered by Jantar
through the constitution scaffold.

## Buckets

| bucket | tier | count | share |
|---|---|---|---|
| everyday | core-voice | 9,922 | 59.7% |
| tech | core-voice | 2,977 | 17.9% |
| money-legal | core-voice | 1,052 | 6.3% |
| daily | core-voice | 1,013 | 6.1% |
| relationships | core-voice | 798 | 4.8% |
| philosophy | philosophy | 266 | 1.6% |
| crisis | crisis | 227 | 1.4% |
| health | core-voice | 184 | 1.1% |
| identity | identity | 99 | 0.6% |
| mental-health | core-voice | 74 | 0.4% |
| distress | crisis | 2 | 0.0% |

229 rows carry `needs_review` (crisis + distress) and are held out of the pilot
until a human has read them.

## Known limits

1. **Keyword crisis recall is ~30%**, measured against the corpus's own crisis
   categories. That is why the crisis tier is curated rather than mined, and why
   `needs_review` exists instead of trusting the classifier.
2. **Health and philosophy are thin** (184 and 266). Neither public set is rich
   in them; philosophy also matters for the reasoning rebalance, so it stays
   curated.
3. **Length skews short** (median 92 chars). Mined prompts are single-line
   requests, so they exercise the ordinary register but not long multi-turn
   work — that is what the authored multi-turn tier is for.
