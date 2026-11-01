# Idle generation

Opt in with `scripts/regen_build.py --idle-only` plus the normal seed/output
arguments. Existing invocations retain their behaviour. Idle mode forces one
worker even if a larger `--concurrency` was supplied. It checks the teacher's
`/health` endpoint and requires ten observed quiet seconds before every actual
teacher request, including route fallback and transport/gate retries. Override
the quiet period with `--idle-seconds` (finite, at least one second).

Create `OUTPUT.pause` to stop new submissions; remove it to allow them again.
Choose a different file with `--pause-file`. Unknown/missing health, HTTP errors,
nonzero request counts and active prefill/decode streams all prevent submission.
No inference requests are made to probe readiness. An unavailable health route
leaves the builder waiting, not failing open to the fallback route.

This is admission throttling, not server preemption. Another request can arrive
between the final poll and submission, and a running generation is allowed to
finish. Its compute and prompt cache can still compete with interactive work.
The server's background-priority flag must not be relied on until the actual
DeepSeek engine forwards it and its replay/priority path is qualified.

Successful rows use the existing append/resume format and gates; prompts,
sampling, token caps and acceptance rules are unchanged. A restart skips passed
rows and retries failed/incomplete seeds. Do not delete or rewrite the output.
Durability is the existing per-row flush, not a power-loss guarantee.

Alternatively set `JANTAR_IDLE_ONLY=1`. The existing supervisor and watcher
inherit this environment variable, including supervisor restarts, so it can be
used with the existing supervised launch. Concurrency one alone does not enable
idle mode. Set the variable on both supervisor and watcher when starting them;
an existing watcher without it could otherwise restart a normal supervisor.
Idle mode streams seed-file records and consumes them serially without eagerly
creating a future per seed or retaining every prompt. Dedupe and passed-ID sets
still grow with the number of seeds; this is not a disk-backed index.

No running job or supervisor is changed by this branch. Never launch a second
builder against an output file already being written by another process. Safe
adoption needs a coordinated stop/resume of the current builder, supervisor and
watcher; this branch does not kill or modify those processes automatically.

Test without a teacher or training data:

```
python3 -m pytest -q tests/test_generation_idle.py
```
