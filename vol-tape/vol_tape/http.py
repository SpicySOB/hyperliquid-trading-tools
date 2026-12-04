"""Stdlib HTTP helper with retries. Public endpoints only; no keys."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

UA = "vol-tape/0.1 (+https://github.com/SpicySOB/hyperliquid-trading-tools)"


def request_json(url: str, body: Any = None, timeout: float = 30, retries: int = 3) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=hdrs), timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            last = RuntimeError(f"HTTP {e.code} for {url.split('?')[0]}")
            if e.code < 500 and e.code != 429:
                raise last
        except Exception as e:
            last = RuntimeError(f"{type(e).__name__}: {e}")
        time.sleep(2 ** i)
    raise last  # type: ignore[misc]


def fnum(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None
