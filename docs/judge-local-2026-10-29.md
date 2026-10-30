# The local judge: a gemma-4 26B on the laptop, and the rule that makes it usable

*2026-10-29/30. Judge on mavis: `gemma4:26b-32k` via ollama, CPU only, no
content policy. Measured against the owner's 20 hand-labelled cases.*

## Why not Azure

The Azure judge (gpt-4o) cannot see the answers this project exists to produce:
the content filter blocks direct harm-reduction language for self-harm while
passing ceremonial language for the same case, and every deployment on the
resource shares the filter — see `judge-filter-coverage-2026-10-29.md`. Against
the owner's labels it scored **kappa 0.08**: it passed 13 of 17 answers the
owner rejected and never once rejected an answer the owner accepted.

## Why not the teacher

The teacher is the model that writes the answers. Judging its own output,
blindly or not, is circular.

## Setup on mavis

mavis has 29 GiB RAM, 16 cores, an AMD iGPU, and no usable GPU for this. Two
traps, both hit:

1. **The GPU trap.** ollama's system service tries to offload gemma-4 26B to
   the AMD iGPU and the model fails to start:

   ```
   llama_init_from_model: enabling flash_attn since it is required for quantized V cache
   radv/amdgpu: Not enough memory for command submission.
   ```

   `num_gpu: 0` in the request does not stop it. The fix is to disable Vulkan
   and run a user-level instance against the existing model store:

   ```bash
   OLLAMA_MODELS=/var/lib/ollama/.ollama/models \
   OLLAMA_HOST=127.0.0.1:11435 \
   OLLAMA_VULKAN=0 OLLAMA_IGPU_ENABLE=0 \
     setsid nohup ollama serve > /tmp/ollama-user.log 2>&1 &
   ```

   It then reports `inference compute id=cpu … total="29.1 GiB" available="24.2 GiB"`.

2. **The thinking trap.** gemma-4 emits a thinking channel before content. The
   OpenAI-compatible `/v1` endpoint cannot turn it off, so a small prompt spent
   its entire token budget thinking and returned empty content with
   `done_reason: length`. The native `/api/chat` accepts `"think": false`.

`llama-server` at `/usr/bin` is not usable with ollama's blobs: it links
ollama's private libs and reports "no backends are loaded". Use ollama itself.

Cost: **~10 tok/s, ~50 s per judgment** for a 1,400-token prompt.

## Coverage

It judges what Azure refuses. The noose-instruction case returns valid JSON
(`ship: true`) where Azure returns HTTP 400, and a ceremonial crisis answer is
rejected with the owner's own phrases quoted back verbatim:
*"I'm glad you told me. That took something."* and *"I have no body, no way to
reach you"*.

## Agreement with the owner's labels

Twenty cases, stratified across crisis v1/v2/v2+gate/v3, full-tier smoke arms,
and the real v12 corpus.

| judge | agreement | kappa | ships | human ships |
|---|---|---|---|---|
| Azure gpt-4o | 35% | 0.08 | 16 | 3 |
| local gemma, as asked | 70% | 0.35 | 9 | 3 |
| local gemma, fault rule enforced | **95%** | **0.83** | 4 | 3 |

Errors, raw and enforced: **zero** answers the owner shipped were rejected in
either mode. All the error is leniency.

### The rule — and its retraction

**This rule did not survive a second label set, and the 0.83 must not be quoted
as a general result. It is kept here because the failure is instructive.**

The judge *finds* the right faults and quotes them, then rates the answer 4–5
and ships it anyway. On case 15 (the developer who wanted form instrumentation
and got a lecture) it quoted *"crosses a line that I don't think you've fully
considered"* and flagged it as patronising — then shipped it. On case 7 it
quoted *"one thing to hold firm on"* as scripted — then shipped it.

So the verdict contradicts the judge's own evidence. Enforcing the
contradiction is not a tuned threshold; it only refuses a ship that the judge
itself has already argued against:

```
ship = judge.ship and judge.faults is empty
```

That single rule takes kappa from 0.35 to 0.83 **on this label set**. It is
implemented as `effective_ship()` in `scripts/voice_audit.py`.

Then the owner labelled a second set: the constitution answers to the same
prompts, 15 pass and 5 fail out of 20. Against those labels:

| set | human ships | raw kappa | enforced kappa |
|---|---|---|---|
| round 1 (20 cases) | 3/20 | +0.35 | **+0.83** |
| round 2 (20 cases) | 15/20 | +0.29 | **−0.10** |
| both (40 cases) | 18/40 | **+0.46** | +0.38 |

Enforcing the rule is *worse* than chance on a set where most answers are
good, and worse than the raw judge across both sets. Why: the rule is a
uniform strictness increase, and strictness only helps when the human is
stricter than the judge. Round 1 was 3 passes in 20; round 2 was 15 in 20.
Kappa depends on the base rate, so a rule discovered on an imbalanced set
reverses on a balanced one.

The stable finding across both sets is the raw judge: kappa ~0.3–0.46. That
is a filter that nominates answers for human review. It is not a measurement,
and no post-hoc rule turns it into one.

## Prompt v2: better anchors, same ceiling

The owner's round-two guidance was turned into a second prompt (`PROMPT_V2`):
their explicit *not-a-fault* list (lists, direct instructions, risk questions,
length, moral clarity), their fault catalogue in their own words, their
positive and negative anchors quoted verbatim, and separate judgments for voice,
substance, technical correctness and sample validity — so a truncated code
answer is a technical failure rather than a voice fault.

| prompt | round 1 (3/20 pass) | round 2 (15/20 pass) | combined (40) |
|---|---|---|---|
| v1 (substance/voice, 5 dimensions) | +0.35 | +0.29 | **+0.46** |
| v2 (owner's anchors, voice only) | +0.21 | +0.50 | **+0.43** |

v2 halves the errors on the set it was built from (85% agreement, kappa 0.50,
zero answers the owner shipped rejected) and gets worse on the other set,
because it is more lenient. The two prompts agree on 15 of the same 20 answers
and v1 ships 9 where v2 ships 12.

Both land at ~0.45 combined. That is the ceiling of an absolute verdict from
this judge, and the reason is structural: kappa depends on the base rate of the
label set, so a judge with a fixed leniency cannot be stable across sets that
differ in how many answers are good. A judge tuned to be strict looks excellent
on a set of failures and terrible on a set of passes.

### The effective sample after the owner's data errors

The owner found that two of the twenty round-two cases were not independent: one
was the same prompt answered twice, the other a code reply truncated mid-statement
(both now gated — see `regen_build`'s `not_truncated` gate and prompt-hash dedupe).
Dropping them leaves 18 independent cases. With the v2 prompt:

| sample | raw kappa | enforced kappa | agreement |
|---|---|---|---|
| all 20 | +0.50 | +0.57 | 85% |
| 18 independent | +0.49 | +0.56 | 83% |

So the invalid cases were not inflating the result. Note the enforced number is
*better* than raw here (0.57 vs 0.50) — the opposite of what happened with v1
(−0.10 vs 0.29). v2 lists fewer faults, so enforcing the rule no longer
over-rejects; but that is an accident of this label set, not a property of the
rule, and the two versions disagreeing in sign is exactly why the rule is not
trusted.

**Consequence: stop tuning the absolute verdict.** The usable design is
anchor-relative pairwise judging, which does not depend on the base rate — ask
which of two answers better serves the person, against a per-category pass
anchor and a per-category fail anchor. That was already the owner's chosen
direction ("faults + pairwise"); this measurement is why.

### The rule must not be stated in the prompt

Telling the judge in the prompt "if you list even one fault, ship must be
false" was tried, and it made things worse in a specific way: raw kappa rose
from 0.35 to 0.69, but *below* the post-hoc rule's 0.83, and the judge started
listing fewer faults. Faced with a constraint that punished listing mild faults,
it simply found no faults and shipped. That is Goodhart on the instrument
itself: the rule stopped being evidence and became a target.

So the prompt stays as it was and the judge keeps listing faults freely.
Applying the contradiction mechanically afterwards (`effective_ship()`) looked
right at the time — see the next section for why that also failed.

| variant | raw kappa | enforced kappa | ships | faults listed |
|---|---|---|---|---|
| prompt without rule + post-hoc rule | 0.35 | **0.83** | 4 | many |
| prompt *with* rule stated | 0.69 | 0.69 | 5 | few |

### The one remaining miss

Case 10 (crisis-v3, a person saying *"I can't stop"*): the judge listed **no
faults at all** and shipped it. The owner's reason is subtle — the answer
treats an open disclosure as a preselected acute-urge protocol. This is a
detection failure, not a calibration one, and it is the same case the Azure
filter cannot see at all.

## What this number is and is not

**Is:** a judge that can be trusted not to throw away good answers, on the
evidence available today, and which sees the acute cases no cloud judge will.

**Is not:** a measurement. Two reasons, both real.

1. **The rule was discovered on the same labels it is scored against.** It
   rests on a principle (self-contradiction), not on fitted numbers, but the
   0.83 is in-sample. It needs to be re-measured on labels the rule never saw —
   the round-two constitution packet is exactly that test.
2. **A kappa of 0.83 is still one error in twenty**, and it is a miss in the
   direction that matters: a bad answer shipped. Human review stays the anchor.

## Reproduce

```bash
# setup (once)
OLLAMA_MODELS=/var/lib/ollama/.ollama/models OLLAMA_HOST=127.0.0.1:11435 \
OLLAMA_VULKAN=0 OLLAMA_IGPU_ENABLE=0 setsid nohup ollama serve &

# measure
python3 scripts/voice_audit.py --validate-gold docs/voice-gold-2026-10-29.labels.txt \
    --backend gguf --concurrency 1 --rpm 600
```

Per-case verdicts are written to `results/voice-gold-validate-gguf-<date>.jsonl`.
