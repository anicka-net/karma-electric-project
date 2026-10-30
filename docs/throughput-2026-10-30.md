# Teacher throughput for the pilot, 2026-10-30

Two probes against the live teacher, measured from the `created` timestamps of
the output rows (wall clock) and the per-attempt `seconds` (stream time). The
ratio of the two is the parallelism actually achieved.

| | c8 | c16 |
|---|---|---|
| seeds | 16, 4 categories | 24, stratified over all 8 tiers |
| wall clock | 361 s | 1,429 s |
| sum of stream time | 2,470 s | 15,609 s |
| parallelism achieved | **6.8×** | 10.9× |
| aggregate throughput | **322 tok/s** | **156 tok/s** |
| per-stream speed | ~47 tok/s | ~14 tok/s |
| tokens per example | 7,258 | 9,313 |
| retries | 12% | 33% |
| pass rate | 16/16 | 21/24 |
| length in band | 16/16 | 24/24 |
| extrapolated full 18,879 seeds | **4.9 days** | 13.0 days |

## Concurrency 16 is worse than 8

Doubling concurrency halved aggregate throughput. Per-stream speed fell from ~47
to ~14 tok/s while 10.9 streams ran, so the extra concurrency bought queueing,
not work. The cause is visible in the configuration: 40% of the pilot uses the
constitution scaffold, whose prompt is 4,709 tokens. Sixteen concurrent 4.7k-token
prompts plus their growing completions is a large KV cache, and the server
thrashes on it.

The retry difference (12% vs 33%) is confounded — the c16 sample was stratified
across all eight tiers including the hard ones, while c8 used four easier
categories — so it should not be read as a concurrency effect. The throughput
numbers are not confounded: wall clock and token counts are direct measurements.

## Recommendation

Run the pilot at **concurrency 8**, not 16. If it is worth another probe, the
better direction is *per-scaffold* concurrency rather than a single global
number: high for the short identity_v3 prompts (core-voice, coding-help) and low
for the long constitution ones, since prompt length, not seed count, is what
fills the cache.

At 322 tok/s the full 18,879-seed pilot is ~4.9 days of teacher time, and
`--length-hint` keeps 100% of examples in band while cutting retries.

## Caveat

Both probes ran while other local work (the trust audit) was using CPUs, but the
teacher is remote, so that should not affect these numbers. Neither probe
measured server-side queue depth, so "the server saturates around 300 tok/s" is
an inference from throughput, not a direct reading.
