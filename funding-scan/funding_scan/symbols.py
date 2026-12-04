"""Normalize venue symbols to a common base asset."""
from __future__ import annotations

import re

QUOTES = ("USDT", "USDC", "USD", "USDE", "FDUSD")

# Commodity / equity ticker aliases used by the internal scanners (same underlying only).
ALIASES = {
    "XAU": "GOLD",
    "XAG": "SILVER",
    "BZ": "BRENTOIL",
    "SKHYNIX": "SKHX",
}

_MULT_PREFIX = re.compile(r"^(1000000|100000|10000|1000|1M)(?=[A-Z])")
_K_PREFIX = re.compile(r"^k(?=[A-Z]{2,})")
_MULT_SUFFIX = re.compile(r"(1000000|100000|10000|1000)$")


def split_multiplier(symbol: str) -> tuple[str, float]:
    """Return (base asset, contract multiplier). 'kPEPE', '1000PEPE' -> ('PEPE', 1000)."""
    s = symbol.strip()
    if ":" in s:  # HIP-3 "xyz:GOLD"
        s = s.split(":", 1)[1]
    mult = 1.0
    if _K_PREFIX.match(s):
        s, mult = s[1:], 1000.0
    s = s.upper()
    for sep in ("/", "-", "_"):
        if sep in s:
            parts = [p for p in s.split(sep) if p]
            parts = [p for p in parts if p not in ("PERP", "PERPETUAL", "SWAP")]
            if len(parts) >= 2 and parts[-1] in QUOTES:
                parts = parts[:-1]
            s = parts[0] if parts else s
            break
    else:
        for q in QUOTES:
            if s.endswith(q) and len(s) > len(q) + 1:
                s = s[: -len(q)]
                break
    m = _MULT_PREFIX.match(s)
    if m and len(s) > len(m.group(1)):
        mult *= float(m.group(1).replace("M", "000000"))
        s = s[m.end():]
    m = _MULT_SUFFIX.search(s)
    if m and len(s) > len(m.group(1)):
        mult *= float(m.group(1))
        s = s[: m.start()]
    return ALIASES.get(s, s), mult


def normalize(symbol: str) -> str:
    return split_multiplier(symbol)[0]
