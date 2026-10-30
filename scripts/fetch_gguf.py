#!/usr/bin/env python3
"""Fetch a large HF blob over many connections, with verification.

huggingface.co throttles a single connection hard here (~0.1 MB/s), but the same
file over 16 range requests runs ~6-10 MB/s aggregate. This splits the file into
chunks, downloads them in parallel, verifies each chunk's length, concatenates,
and optionally checks the sha256 that HF publishes for the blob.

    python3 scripts/fetch_gguf.py --repo mradermacher/X-GGUF --file X.Q4_K_M.gguf \
        --out ~/models/X.Q4_K_M.gguf
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

import requests

CHUNK = 128 * 1024 * 1024
_print_lock = threading.Lock()


def head(session, url):
    r = session.head(url, allow_redirects=True, timeout=60)
    r.raise_for_status()
    size = int(r.headers.get("x-linked-size") or r.headers["content-length"])
    return size, r.url


def sha256_of(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        left = limit
        while left is None or left > 0:
            block = f.read(min(1 << 20, left) if left else 1 << 20)
            if not block:
                break
            h.update(block)
            if left is not None:
                left -= len(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--connections", type=int, default=16)
    ap.add_argument("--chunk-mb", type=int, default=128)
    ap.add_argument("--expect-sha256", default=None)
    ap.add_argument("--expect-bytes", type=int, default=None)
    args = ap.parse_args()

    out = Path(os.path.expanduser(args.out))
    out.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/{args.repo}/resolve/main/{args.file}"

    s = requests.Session()
    size, real_url = head(s, url)
    print(f"size {size:,} bytes", flush=True)
    if args.expect_bytes and size != args.expect_bytes:
        print(f"WARNING: expected {args.expect_bytes:,}, got {size:,}")

    chunk = args.chunk_mb * 1024 * 1024
    ranges = [(a, min(a + chunk, size) - 1) for a in range(0, size, chunk)]
    part = out.with_suffix(out.suffix + ".part")

    done = [0] * len(ranges)
    lock = threading.Lock()
    t0 = time.time()

    def get(i):
        a, b = ranges[i]
        p = out.with_name(out.name + f".{i:04d}")
        want = b - a + 1
        for attempt in range(5):
            have = p.stat().st_size if p.exists() else 0
            if have == want:
                return i
            if have > want:
                p.unlink()
                have = 0
            headers = {"Range": f"bytes={a + have}-{b}"}
            try:
                with requests.get(real_url, headers=headers, stream=True, timeout=300) as r:
                    if r.status_code not in (200, 206):
                        raise RuntimeError(f"HTTP {r.status_code}")
                    if r.status_code == 200:
                        # the range was ignored: a 200 means the whole 16 GB file is
                        # coming down the pipe for a 32 MB chunk. Refuse it.
                        raise RuntimeError("server ignored Range (200)")
                    mode = "ab" if have else "wb"
                    with open(p, mode) as f:
                        for block in r.iter_content(1 << 20):
                            f.write(block)
                            if f.tell() > want:
                                raise RuntimeError("chunk overran its range")
                continue  # loop re-checks the size
            except Exception as e:
                with _print_lock:
                    print(f"  chunk {i} attempt {attempt + 1}: {e}", flush=True)
                time.sleep(3 * (attempt + 1))
        return i

    with cf.ThreadPoolExecutor(args.connections) as ex:
        futs = {ex.submit(get, i): i for i in range(len(ranges))}
        for n, f in enumerate(cf.as_completed(futs), 1):
            i = f.result()
            with lock:
                done[i] = 1
                got = sum(p.stat().st_size for p in out.parent.glob(out.name + ".*")
                          if p.suffix != ".part")
                mb = got / 1e6
                rate = mb / max(time.time() - t0, 1)
                eta = (size / 1e6 - mb) / max(rate, 0.01) / 60
                print(f"  {n}/{len(ranges)} chunks | {mb:,.0f}/{size/1e6:,.0f} MB "
                      f"| {rate:.1f} MB/s | ETA {eta:.0f} min", flush=True)

    with open(part, "wb") as w:
        for i in range(len(ranges)):
            p = out.with_name(out.name + f".{i:04d}")
            with open(p, "rb") as f:
                while True:
                    block = f.read(1 << 22)
                    if not block:
                        break
                    w.write(block)
            p.unlink()
    if out.exists():
        out.unlink()
    part.rename(out)

    total = out.stat().st_size
    print(f"\nwrote {out} ({total:,} bytes) in {(time.time()-t0)/60:.0f} min", flush=True)
    if total != size:
        sys.exit(f"size mismatch: {total:,} != {size:,}")
    if args.expect_sha256:
        print("verifying sha256…", flush=True)
        got = sha256_of(out)
        print(f"  sha256 {got}")
        if got != args.expect_sha256:
            sys.exit(f"sha256 mismatch\n  want {args.expect_sha256}")


if __name__ == "__main__":
    main()
