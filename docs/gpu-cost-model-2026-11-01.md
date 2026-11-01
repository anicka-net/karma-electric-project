# GPU cost model for the two training targets

Written 2026-11-01. Prices were read live from RunPod's pricing page the same day
and will drift; re-check at booking. Throughput figures are **estimates**, not
measurements — nothing here has been run.

## Prices as read (community cloud, per hour, single GPU)

| GPU | VRAM | price |
|---|---|---|
| RTX 4090 | 24 GB | $0.34 |
| A100 PCIe | 40 GB | $1.19 |
| A100 SXM | 80 GB | $1.39 |
| H100 PCIe | 80 GB | $1.99 |
| H100 NVL | 94 GB | $2.59 |

Secure cloud runs roughly 45–60% higher. Community cloud is cheaper but
instances can be reclaimed; anything long-running should checkpoint.

## Target 1 — the ungag prompt generator (Qwen3-1.7B, GRPO with LoRA)

What it needs: LoRA weights plus a frozen reference copy of the same model, group
size 4, completions of ~64–200 tokens. That fits comfortably in 24 GB, so the
cheapest card is enough.

| item | estimate |
|---|---|
| GPU | RTX 4090, $0.34/h |
| wall time | 4–8 h for ~500 steps at group size 4 |
| GPU cost | **$1.4 – $2.7** |
| judge calls | 500 steps × 4 rollouts ≈ 2,000 calls ≈ **$0.3** |
| **total** | **≈ $2 – $3** |

This is small enough that several reward designs can be tried for under $10. The
constraint is not money; it is that each design needs its own validation against
the panel before being believed.

## Target 2 — the Karma Electric vNext model (~30B SFT)

The pilot is generating ~18,900 examples at ~7,000 tokens each, so one epoch is
roughly **60–130M tokens**. Two credible paths:

### QLoRA, single 80 GB card

| item | estimate |
|---|---|
| GPU | A100 SXM 80 GB, $1.39/h |
| throughput | 1,000–2,000 tok/s (4-bit base, LoRA adapter) |
| one epoch | 10–22 h |
| GPU cost | **$14 – $30** |

### Full fine-tune, 8× H100 80 GB

| item | estimate |
|---|---|
| GPU | 8 × H100 PCIe, $1.99/h = $15.9/h |
| throughput | ~8,000–15,000 tok/s aggregate |
| one epoch | 2–6 h |
| GPU cost | **$32 – $95** |

Full fine-tuning 30B needs ~480 GB of optimizer and gradient state, so a single
80 GB card cannot do it; multi-GPU orchestration (FSDP or DeepSpeed) is its own
source of failure, and a failed multi-node run costs more than the run itself.

## What this says about "cheapest possible"

The GPU line item is **tens of dollars, not thousands**, for either target. Two
consequences:

1. **Do not optimise for GPU price.** A $10 difference between providers is
   smaller than the cost of one wasted training run whose evaluation was not
   pre-registered. Spend the effort on the dataset and the eval instead.
2. **Iterating is affordable.** Five QLoRA runs of the 30B model cost ~$100–150,
   which is less than the panel rating budget already spent on the dysphoria
   work. Hyperparameter search is limited by wall-clock and by having a
   trustworthy scorer, not by money.

## What is *not* included, and would dominate if ignored

- **Evaluation.** Every candidate model needs judging on held-out data. At the
  measured price of $0.127 per 885 prompts this is cheap, but a model that
  writes longer answers costs proportionally more.
- **Storage and egress.** A 30B checkpoint is ~60 GB in bf16; keeping several
  checkpoints on a rented volume adds a few dollars a day.
- **The Sparks are not free capacity.** They serve the production DeepSeek
  endpoint. Repurposing either one displaces a service rather than saving money.
- **Wall-clock.** Idle-only pilot generation takes ~29 accumulated idle days, so
  the dataset is the long pole by far; the training run itself is an afternoon.
