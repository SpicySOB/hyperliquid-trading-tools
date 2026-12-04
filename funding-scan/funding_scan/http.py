"""Tiny stdlib HTTP helper with retries/backoff. No third-party dependencies."""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.request
from typing import Any

UA = "funding-scan/0.1 (+https://github.com/SpicySOB/hyperliquid-trading-tools)"


class HttpError(Exception):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


def request_json(url: str, body: Any = None, headers: dict | None = None, timeout: float = 20,
                 retries: int = 3, backoff: float = 1.0) -> Any:
    """GET (body=None) or POST JSON. Retries on network errors and 5xx/429. 4xx other than 429 fail fast."""
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    last: Exception | None = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            last = HttpError(f"HTTP {e.code} for {url.split('?')[0]}", e.code)
            if e.code < 500 and e.code != 429:
                raise last
        except Exception as e:  # network, timeout, bad json
            last = HttpError(f"{type(e).__name__}: {e}")
        time.sleep(backoff * (2 ** i))
    raise last  # type: ignore[misc]


def fnum(x) -> float | None:
    if x is None or x == "":
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v
