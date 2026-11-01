#!/usr/bin/env python3
"""Watch the pilot run and emit structured progress for the monitor.

A long run cannot be supervised by a foreground command: the monitor's timeout is
inactivity-based, and a piped `tail` buffers everything so the monitor sees
nothing and eventually kills the run. This emits one JSON progress line per
interval, which renews the timeout, and exits when the supervisor is gone so the
completion wake fires.

    python3 -u scripts/watch_pilot.py --out data/pilot-gen.jsonl --total 18879
"""
import argparse
import json
import os
import subprocess
import sys
import time


def supervisor_alive():
    return subprocess.run(["pgrep", "-f", "run_pilot.sh"],
                          capture_output=True).returncode == 0


def count(out):
    rows = passed = 0
    faults = 0
    if os.path.exists(out):
        with open(out) as f:
            for line in f:
                rows += 1
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("passed"):
                    passed += 1
                if r.get("mech_faults"):
                    faults += 1
    return rows, passed, faults


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/pilot-gen.jsonl")
    ap.add_argument("--total", type=int, required=True)
    ap.add_argument("--every", type=int, default=600)
    ap.add_argument("--concurrency", default="8")
    ap.add_argument("--seeds", default="data/pilot-seeds.jsonl")
    args = ap.parse_args()

    start = time.time()
    prev_passed, prev_t = None, None
    misses = 0
    while True:
        rows, passed, faults = count(args.out)
        el = time.time() - start
        rate = ""
        eta = ""
        if prev_passed is not None and el > prev_t:
            d = (passed - prev_passed) / ((el - prev_t) / 60.0)
            rate = f" | {d:.2f} ex/min"
            eta = ""
            if d > 0:
                eta = f" | eta {(args.total - passed) / d / 60:.1f} h"
            else:
                eta = " | eta unknown (stalled)"
        prev_passed, prev_t = passed, el

        print(json.dumps({"progress": {
            "current": passed, "total": args.total,
            "message": f"{rows} rows, {passed} passed, {faults} with mech faults{rate}{eta}",
        }}), flush=True)

        if passed >= args.total:
            print(json.dumps({"progress": {
                "current": passed, "total": args.total,
                "message": "complete",
            }}), flush=True)
            return 0

        # One missed pgrep is not proof of death: the supervisor restarts the
        # builder between iterations, and a single check can land in that gap.
        # An earlier version exited on the first miss and ended supervision of a
        # healthy run. Require two consecutive misses, then restart the
        # supervisor rather than giving up.
        if supervisor_alive():
            misses = 0
        else:
            misses += 1
            if misses >= 2:
                print(json.dumps({"progress": {
                    "current": passed, "total": args.total,
                    "message": "supervisor gone, restarting it",
                }}), flush=True)
                subprocess.Popen(["setsid", "bash", "scripts/run_pilot.sh", str(args.concurrency),
                                  args.seeds, args.out],
                                 stdout=open("logs/pilot.log", "a"),
                                 stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL,
                                 start_new_session=True)
                misses = 0
        time.sleep(args.every)


if __name__ == "__main__":
    sys.exit(main())
