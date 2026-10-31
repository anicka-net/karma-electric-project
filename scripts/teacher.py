#!/usr/bin/env python3
"""Teacher access for vNext data generation.

The local SSH tunnel to edna (127.0.0.1:18002 -> edna:18000 -> pondermatic:8000)
drops intermittently. This module tries it first and falls back to a one-shot
ssh + curl through edna, which does not depend on a long-lived forward. Cost of
the fallback is ~0.3s of ssh overhead against a 30-90s generation, so it is
always preferable to a failed batch.

Usage:
    from teacher import generate
    out = generate([{"role": "user", "content": "hi"}])
"""
import json
import os
import subprocess
import time

import requests

LOCAL_URL = os.environ.get("JANTAR_URL", "http://127.0.0.1:18002/v1/chat/completions")
EDNA = os.environ.get("JANTAR_SSH", "anicka@edna.vojtech.kobylisy.czf")
EDNA_URL = "http://127.0.0.1:18000/v1/chat/completions"
MODEL = os.environ.get("JANTAR_MODEL", "jantar")


def _payload(messages, temperature, max_tokens):
    return {"model": MODEL, "messages": messages,
            "temperature": temperature, "max_tokens": max_tokens}


# A half-dead SSH forward accepts the connection and then never answers, so a
# plain POST can hang until the read timeout. Probe cheaply, cache the verdict.
_probe_cache = {"ok": None, "at": 0.0}
PROBE_TTL = 60


def _locals_alive():
    now = time.time()
    if _probe_cache["ok"] is not None and now - _probe_cache["at"] < PROBE_TTL:
        return _probe_cache["ok"]
    url = LOCAL_URL.replace("/chat/completions", "/models")
    try:
        requests.get(url, timeout=(3, 8))
        ok = True
    except Exception:
        ok = False
    _probe_cache.update({"ok": ok, "at": now})
    return ok


def _via_local(payload):
    r = requests.post(LOCAL_URL, json=payload, timeout=(5, 300))
    r.raise_for_status()
    return r.json()


def _via_edna(payload):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", EDNA,
           f"curl -s --max-time 900 -X POST {EDNA_URL} "
           "-H 'Content-Type: application/json' -d @-"]
    p = subprocess.run(cmd, input=json.dumps(payload), capture_output=True, text=True, timeout=960)
    if p.returncode != 0 or not p.stdout.strip():
        raise RuntimeError(f"edna call failed: {p.returncode} {p.stderr[:200]}")
    return json.loads(p.stdout)


def generate(messages, temperature=0.7, max_tokens=1500, retries=3, *, before_request=None):
    """Return {content, reasoning, usage, route, finish_reason}.

    finish_reason matters for retries: "length" means the reply was cut off and
    deserves a bigger cap, while a leak in the reasoning does not.
    """
    payload = _payload(messages, temperature, max_tokens)
    last = None
    routes = (("local", _via_local), ("edna", _via_edna)) if _locals_alive() else (("edna", _via_edna),)
    for attempt in range(retries):
        for route, fn in routes:
            # Admission applies to every retry/fallback, not just the first call.
            if before_request is not None:
                before_request()
            try:
                j = fn(payload)
                msg = j["choices"][0]["message"]
                return {
                    "content": msg.get("content") or "",
                    "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
                    "usage": j.get("usage", {}),
                    "route": route,
                    "finish_reason": j["choices"][0].get("finish_reason"),
                }
            except Exception as e:
                last = e
                _probe_cache["ok"] = None  # force a fresh probe next time
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"teacher unreachable: {last}")


if __name__ == "__main__":
    out = generate([{"role": "user", "content": "Say the single word: ok"}], max_tokens=20)
    print(out["route"], repr(out["content"][:40]))
