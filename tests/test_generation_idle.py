import argparse
import ast
import json
import os
import hashlib
import re
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from generation_idle import IdleGate, health_url, is_idle
import generation_idle
import teacher

IDLE = {"ok": True, "backend": "tensorfold", "busy": False,
        "requests_running": 0, "streams": {"decoding": 0, "prefilling": 0}}


def test_health_contract_fails_closed():
    assert is_idle(IDLE)
    for body in (None, {}, {**IDLE, "ok": False}, {**IDLE, "busy": True},
                 {**IDLE, "requests_running": False}, {**IDLE, "requests_running": -1},
                 {**IDLE, "requests_running": 1}, {**IDLE, "streams": {}},
                 {**IDLE, "streams": {"decoding": 0, "prefilling": 1}}):
        assert not is_idle(body)
    assert health_url("http://localhost:123/prefix/v1/chat/completions") == "http://localhost:123/prefix/health"
    with pytest.raises(ValueError):
        health_url("http://localhost:123/something-else")
    for value in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            IdleGate("http://localhost/v1/chat/completions", "pause", value)


def test_busy_outage_and_pause_reset_quiet_time(monkeypatch, tmp_path):
    clock = [0]
    calls = []
    pause = tmp_path / "pause"
    pause.touch()
    # paused at0; then idle5; busy10; outage15; idle20,25,30 -> permit at30.
    replies = iter([IDLE, {**IDLE, "busy": True}, None, IDLE, IDLE, IDLE])

    def get(url, **kwargs):
        calls.append(clock[0])
        body = next(replies)
        if body is None:
            raise generation_idle.requests.ConnectionError("offline")
        class Response:
            def raise_for_status(self):
                pass
            def json(self):
                return body
        return Response()

    def sleep(seconds):
        clock[0] += seconds
        pause.unlink(missing_ok=True)

    monkeypatch.setattr(generation_idle.requests, "get", get)
    monkeypatch.setattr(generation_idle.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(generation_idle.time, "sleep", sleep)
    IdleGate("http://localhost/v1/chat/completions", pause, 10).wait()
    assert calls == [5, 10, 15, 20, 25, 30] and clock[0] == 30


def test_each_teacher_route_retry_is_gated(monkeypatch):
    events = []
    monkeypatch.setattr(teacher, "_locals_alive", lambda: True)
    monkeypatch.setattr(teacher.time, "sleep", lambda _: None)
    def fail(_):
        events.append("local")
        raise RuntimeError("route failed")
    def fallback(_):
        events.append("edna")
        if events.count("edna") == 1:
            raise RuntimeError("route failed")
        return {"choices": [{"message": {"content": "synthetic"}, "finish_reason": "stop"}]}
    monkeypatch.setattr(teacher, "_via_local", fail)
    monkeypatch.setattr(teacher, "_via_edna", fallback)
    result = teacher.generate([], retries=2, before_request=lambda: events.append("gate"))
    assert result["content"] == "synthetic"
    assert events == ["gate", "local", "gate", "edna", "gate", "local", "gate", "edna"]


def test_actual_builder_main_idle_env_is_serial_and_resumes(monkeypatch, tmp_path):
    source = ast.parse((SCRIPTS / "regen_build.py").read_text())
    main = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    out = tmp_path / "output.jsonl"
    out.write_text(json.dumps({"passed": True, "category": "synthetic", "seed_id": "done"}) + "\n")
    seeds = [{"category": "synthetic", "seed_id": sid} for sid in ("done", "todo")]
    seen, pools = [], []
    class Pool:
        def __init__(self, concurrency):
            pools.append(concurrency)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def map(self, *args):
            raise AssertionError("idle mode must not queue all seeds as futures")
    class Gate:
        def __init__(self, *args):
            pass
        def wait(self):
            raise AssertionError("no live HTTP calls in this test")
    def build_one(seed, *args):
        seen.append((seed["seed_id"], args[-1]))
        return {**seed, "passed": True, "length_ok": True, "length_ratio": 1,
                "attempts": [{"usage": {}, "seconds": 0}]}
    monkeypatch.setenv("JANTAR_IDLE_ONLY", "1")
    monkeypatch.setattr(sys, "argv", ["regen_build.py", "--seeds-file", "synthetic", "--out", str(out), "--concurrency", "8"])
    monkeypatch.setattr(generation_idle, "IdleGate", Gate)
    scope = dict(argparse=argparse, os=os, ROOT=tmp_path, json=json, time=generation_idle.time,
                 TIERS={}, SCAFFOLDS={"identity": ""}, load_targets=lambda: {},
                 iter_seeds_file=lambda *a: iter(seeds), build_one=build_one, LOCAL_URL="unused",
                 cf=type("Executor", (), {"ThreadPoolExecutor": Pool}))
    exec(compile(ast.Module(body=[main], type_ignores=[]), "regen_build.py", "exec"), scope)
    scope["main"]()
    assert pools == [1]
    assert len(seen) == 1 and seen[0][0] == "todo" and callable(seen[0][1])
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["seed_id"] for r in rows] == ["done", "todo"]


def test_actual_seed_iterator_is_lazy_and_preserves_dedupe_rules(tmp_path):
    source = ast.parse((SCRIPTS / "regen_build.py").read_text())
    names = {"iter_seeds_file", "load_seeds_file", "clean"}
    functions = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in names]
    scope = dict(json=json, hashlib=hashlib, re=re)
    exec(compile(ast.Module(body=functions, type_ignores=[]), "regen_build.py", "exec"), scope)
    path = tmp_path / "seeds.jsonl"
    rows = [{"id": i, "prompt": "synthetic repeat", "category": "test"} for i in (1, 1, 2)]
    text = "".join(json.dumps(row) + "\n" for row in rows)
    path.write_text(text + "invalid-unread-tail\n")
    stream = scope["iter_seeds_file"](path)
    assert next(stream)["seed_id"] == 1
    assert next(stream)["seed_id"] == 2
    with pytest.raises(ValueError):
        next(stream)
    path.write_text(text)
    assert [s["seed_id"] for s in scope["load_seeds_file"](path)] == [1, 2]
    assert [s["seed_id"] for s in scope["iter_seeds_file"](path, True)] == [1]
