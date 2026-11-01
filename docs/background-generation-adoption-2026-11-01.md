# Adopting idle-only generation, 2026-11-01

The owner's requirement: generation may take much longer, but interactive use of
Jantar must come first. The pilot was saturating the teacher at concurrency 8.

## What was switched

Stopped supervisor and builder mid-run, merged `feature/idle-generation-20261031`
(clean, no conflicts), and restarted both supervised entry points with
`JANTAR_IDLE_ONLY=1` and one worker.

State at the switch: **2,877 rows, 2,662 passed** — all preserved. `regen_build`
resumes by skipping rows it passed, so nothing was regenerated. At most the
in-flight requests' rows were lost, which is the intended loss.

## What the gate does

Admission requires, immediately before every transport call and retry:

```
ok is true, backend is "tensorfold", busy is false,
requests_running == 0, streams.decoding == 0, streams.prefilling == 0
```

Unknown or unavailable telemetry is never treated as idle. One worker, seeds
streamed (no prequeued futures). A pause file (`<output>.pause`) stops new
submissions instantly:

```bash
touch data/pilot-gen.jsonl.pause      # stop submitting
rm data/pilot-gen.jsonl.pause         # allow again
```

## Measured context

`/health` reports `"max": 4` decoding streams. That is why concurrency 16 was
slower than 8 — 8 requests were queued against 4 slots, and 16 made the queue
worse. One background worker therefore occupies 1 of 4 slots, leaving 3 for
interactive use.

Rate at one idle worker: **~0.39 examples/min** (2,253 tokens/example at ~47 tok/s
per stream), against ~2.3/min at concurrency 8. The remaining 16,215 examples
therefore take ~29 days of accumulated idle time rather than 5 days.

## Known limits, stated plainly

1. **No preemption.** A background request in flight cannot be interrupted; the
   user waits for it. Capping `max_tokens` bounds that to ~1–2 minutes.
2. **This session runs on Jantar.** Gaps between tool calls look idle to the gate,
   so one background request may be admitted while an interactive session is
   paused. That is 1 of 4 slots, not a lockout.
3. **Idle-only means idle-only.** If the teacher is never quiet, no generation
   happens at all. That is the intended trade, but it makes the finish date a
   function of how much the machine is left alone.
4. **Engine-level priority is still absent.** The API accepts `priority=background`
   but the engine does not forward it to the scheduler, so true preemption needs
   a serving-window change and was not attempted here.
