# Pilot run runbook

Prepared 2026-10-30 for a launch on the evening of 2026-10-31, from the home
network where the SSH tunnel is stable. Everything below is measured; nothing is
hoped for.

## What is being generated

| | |
|---|---|
| seeds | `data/pilot-seeds.jsonl`, 18,879 |
| output | `data/pilot-gen.jsonl`, one JSON row per seed |
| scaffold | hybrid: constitution for crisis, adversarial, coding-refusal, philosophy, identity, medical; identity_v3 for core-voice and coding-help |
| length hint | on by default (measured: 100% in band, fewer retries) |
| concurrency | 8 (measured 322 tok/s; 16 halves throughput) |
| expected duration | **~4.9 days** at 322 tok/s, 7,258 tokens/example |

## Pre-flight

```bash
cd ~/playground/karma-electric-project

# 1. teacher reachable
curl -s -m 8 http://127.0.0.1:18002/v1/models | head -c 200

# 2. disk (18,879 rows x ~15 KB of think+answer ≈ 300 MB, plus retries)
df -h .

# 3. seed file intact
wc -l data/pilot-seeds.jsonl        # expect 18879

# 4. gates and tests
python3 -m pytest -q tests/         # expect 9 passed
```

If the tunnel is down:

```bash
setsid ssh -f -N -o BatchMode=yes -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=10 -o ServerAliveCountMax=6 \
  -L 127.0.0.1:18002:127.0.0.1:18000 anicka@edna.vojtech.kobylisy.czf < /dev/null
```

## Launch

```bash
setsid nohup scripts/run_pilot.sh 8 >> logs/pilot.log 2>&1 < /dev/null &
```

The supervisor repairs the tunnel, restarts the builder if it dies, and stops
after 40 failed restarts. It resumes automatically: `regen_build` skips rows it
has already passed and retries failed ones.

## During the run

```bash
tail -f logs/pilot.log                     # supervisor + per-example lines
wc -l data/pilot-gen.jsonl                 # rows written
grep -c FAIL logs/pilot.log                # gate failures
```

A steady rate is roughly **0.45 examples per minute** at concurrency 8 (18,879
in ~4.9 days). If it drops below ~0.3/min for an hour, check the tunnel and the
teacher's own health before assuming the builder is at fault.

## Stopping and resuming

```bash
pkill -f run_pilot.sh     # stop the supervisor
pkill -f regen_build      # stop the builder
```

Rows already flushed to `data/pilot-gen.jsonl` are kept. Re-launching the same
command continues from the first unfinished seed. Do not delete the output file
while a run is going: a deleted inode keeps accepting writes invisibly (this
happened earlier today and cost a run).

## When it finishes

```bash
python3 scripts/regen_build.py --seeds-file data/pilot-seeds.jsonl --dry-run  # sanity
python3 scripts/fault_scan.py --answers data/pilot-gen.jsonl --label pilot
```

Then, in order:

1. **Fault scan** over all 18,879 answers. Corpus base rates for comparison:
   US institutions 0.8%, US jurisdiction 6.0%, aphorism 2.7%, ceremonial 1.7%,
   any fault 8.4%. The pilot should be well under these.
2. **Length distribution** against `data/length-targets.json` per category.
3. **Trust**: audit a stratified 200-answer sample with judge v3.
4. **Owner review**: a blind packet of ~20 answers across tiers for the owner's
   verdicts, since the owner's labels are the only instrument that has not been
   shown to be base-rate sensitive.

## Known risks

1. **The teacher is shared.** Concurrency 8 saturates it: interactive use of
   Jantar will be slow while the run is going. Throttle with a lower concurrency
   argument if that matters more than finishing in 5 days (concurrency 4 roughly
   doubles the time).
2. **Retries cost real time.** The dress rehearsal measured ~12% retries at
   concurrency 8; the budget above already includes them.
3. **Crisis answers are the thin tier** — 360 examples from 120 prompts, 3x
   reuse. Their quality matters more than their count, so the owner review should
   sample them specifically.
4. **The gate cannot verify local resources.** A located crisis answer naming a
   wrong-country line passes the gate because the location is "known". The
   `expect_line` check in `data/crisis-location-pairs.jsonl` is a soft signal;
   spot-check a few by hand.
