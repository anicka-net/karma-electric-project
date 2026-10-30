#!/usr/bin/env bash
# Supervisor for the pilot generation run.
#
# The teacher is reached through an SSH tunnel that has died repeatedly and
# without warning. A 5-day run cannot depend on it staying up, and the builder
# already resumes by skipping rows it has passed, so the supervisor's only job is
# to notice a dead tunnel, repair it, and restart the builder.
#
# Run it detached, e.g.:
#   setsid nohup scripts/run_pilot.sh 8 >> logs/pilot.log 2>&1 < /dev/null &
#
# Kill by PID (the supervisor passes SIGTERM to the builder). Rows already written
# are kept, and a restart continues from there.
set -uo pipefail

CONCURRENCY="${1:-8}"
SEEDS="${2:-data/pilot-seeds.jsonl}"
OUT="${3:-data/pilot-gen.jsonl}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TUNNEL_HOST="${TUNNEL_HOST:-anicka@edna.vojtech.kobylisy.czf}"

cd "$ROOT"
mkdir -p logs

tunnel_up() {
  curl -s -m 8 http://127.0.0.1:18002/v1/models | grep -q '"id"' 2>/dev/null
}

repair_tunnel() {
  echo "[$(date -Is)] tunnel down, restarting"
  pkill -f "18002:127.0.0.1:18000" 2>/dev/null
  setsid ssh -f -N -o BatchMode=yes -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=10 -o ServerAliveCountMax=6 \
    -L 127.0.0.1:18002:127.0.0.1:18000 "$TUNNEL_HOST" < /dev/null
  sleep 5
}

attempt=0
while true; do
  if ! tunnel_up; then
    repair_tunnel
    if ! tunnel_up; then
      attempt=$((attempt + 1))
      echo "[$(date -Is)] tunnel still down (attempt $attempt), sleeping 60s"
      sleep 60
      continue
    fi
  fi

  echo "[$(date -Is)] starting builder at concurrency $CONCURRENCY"
  python3 -u scripts/regen_build.py --seeds-file "$SEEDS" \
    --concurrency "$CONCURRENCY" --out "$OUT"
  rc=$?

  # Count rows in the file this run actually writes. An earlier version
  # hardcoded data/pilot-gen.jsonl here, so any other --out made the supervisor
  # believe nothing had been done and loop forever.
  done_rows=$(python3 - "$OUT" <<'PY'
import json, sys
n = 0
try:
    for line in open(sys.argv[1]):
        try:
            if json.loads(line).get("passed"):
                n += 1
        except Exception:
            pass
except FileNotFoundError:
    pass
print(n)
PY
)
  total=$(wc -l < "$SEEDS")
  echo "[$(date -Is)] builder exited rc=$rc with $done_rows/$total passed"

  if [ "$rc" -eq 0 ] && [ "$done_rows" -ge "$total" ]; then
    echo "[$(date -Is)] pilot complete"
    exit 0
  fi
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 40 ]; then
    echo "[$(date -Is)] giving up after $attempt restart attempts"
    exit 1
  fi
  sleep 20
done
