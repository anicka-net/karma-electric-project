"""Conservative client-side admission for a single background teacher worker."""
import math
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests


def health_url(completions_url):
    url = urlsplit(completions_url)
    suffix = "/v1/chat/completions"
    if url.scheme not in ("http", "https") or not url.netloc or not url.path.endswith(suffix):
        raise ValueError("idle mode requires a /v1/chat/completions URL")
    return urlunsplit((url.scheme, url.netloc, url.path[:-len(suffix)] + "/health", "", ""))


def is_idle(body):
    """Unknown or incomplete telemetry must never authorize batch work."""
    def zero(value):
        return type(value) is int and value == 0

    if not isinstance(body, dict):
        return False
    streams = body.get("streams")
    return (body.get("ok") is True and body.get("backend") == "tensorfold"
            and body.get("busy") is False and zero(body.get("requests_running"))
            and isinstance(streams, dict) and zero(streams.get("decoding"))
            and zero(streams.get("prefilling")))


class IdleGate:
    def __init__(self, url, pause_file, quiet_seconds=10):
        if not math.isfinite(quiet_seconds) or quiet_seconds < 1:
            raise ValueError("idle seconds must be finite and at least 1")
        self.url = health_url(url)
        self.pause_file = Path(pause_file)
        self.quiet_seconds = quiet_seconds

    def wait(self):
        # Polling is not atomic with submission and never preempts an in-flight request.
        since, previous = None, None
        while True:
            if self.pause_file.exists():
                state = "paused"
            else:
                try:
                    response = requests.get(self.url, timeout=(2, 3))
                    response.raise_for_status()
                    state = "quiet" if is_idle(response.json()) else "busy or unknown"
                except (requests.RequestException, ValueError):
                    state = "health unavailable"
            now = time.monotonic()
            if state == "quiet":
                if since is None:
                    since = now
                if now - since >= self.quiet_seconds:
                    return
            else:
                since = None
            if state != previous:
                print(f"background generation: {state}", flush=True)
                previous = state
            time.sleep(min(5, self.quiet_seconds))
