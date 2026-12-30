"""Pure calculations: tenor selection, ATM selection, straddle quotes, realized vol, IV/RV, VRP."""
from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, field

MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
TENOR_DAYS = {"1d": 1.0, "2d": 2.0, "7d": 7.0, "14d": 14.0, "30d": 30.0, "60d": 60.0, "90d": 90.0}
TENOR_TOLERANCE = 0.5  # max |log(days_to_expiry / target)| ; 0.5 ~ factor of 1.65


@dataclass
class OptionQuote:
    expiry: dt.datetime
    strike: float
    kind: str              # "C" or "P"
    mark_iv: float | None  # vol points
    bid: float | None      # premium in quote currency
    ask: float | None
    forward: float | None
    name: str = ""


def parse_deribit_expiry(code: str) -> dt.datetime:
    """'26DEC26' -> 2026-12-26 08:00 UTC (Deribit options expire at 08:00 UTC)."""
    m = re.fullmatch(r"(\d{1,2})([A-Z]{3})(\d{2})", code)
    if not m:
        raise ValueError(f"bad expiry code {code}")
    d, mon, y = int(m.group(1)), MONTHS[m.group(2)], 2000 + int(m.group(3))
    return dt.datetime(y, mon, d, 8, tzinfo=dt.timezone.utc)


def parse_tenor(t: str) -> float:
    t = t.strip().lower()
    if t in TENOR_DAYS:
        return TENOR_DAYS[t]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)d", t)
    if not m:
        raise ValueError(f"bad tenor {t}")
    return float(m.group(1))


def nearest_expiry(expiries: list[dt.datetime], now: dt.datetime) -> dt.datetime | None:
    """Earliest listed expiry with at least 30 minutes remaining."""
    cutoff = now + dt.timedelta(minutes=30)
    return min((e for e in expiries if e >= cutoff), default=None)


def select_tenors(expiries: list[dt.datetime], now: dt.datetime, tenors: list[str],
                  tol: float = TENOR_TOLERANCE) -> dict[str, dt.datetime | None]:
    """For each tenor, the future expiry closest in log-time to now + tenor.
    Skip if farther than `tol` in log-time. Each expiry is used for at most one tenor (closest wins)."""
    fut = sorted(e for e in set(expiries) if e > now)
    cands = []
    for t in tenors:
        if t == "0d":
            continue
        target = parse_tenor(t)
        for e in fut:
            d = (e - now).total_seconds() / 86400
            dist = abs(math.log(d / target))
            if dist <= tol:
                cands.append((dist, t, e))
    cands.sort(key=lambda c: (c[0], c[2]))
    out: dict[str, dt.datetime | None] = {t: None for t in tenors}
    used = set()
    for dist, t, e in cands:
        if out[t] is None and e not in used:
            out[t] = e
            used.add(e)
    # Independent of the other tenors: the nearest expiry may also be the 1d expiry.
    if "0d" in out:
        out["0d"] = nearest_expiry(expiries, now)
    return out


def atm_strike(quotes: list[OptionQuote], forward: float) -> float | None:
    ks = sorted({q.strike for q in quotes})
    return min(ks, key=lambda k: abs(k - forward)) if ks else None


@dataclass
class AtmSnapshot:
    strike: float | None = None
    call_iv: float | None = None
    put_iv: float | None = None
    atm_iv: float | None = None
    straddle_bid: float | None = None
    straddle_mid: float | None = None
    straddle_ask: float | None = None


def atm_snapshot(quotes: list[OptionQuote], forward: float) -> AtmSnapshot:
    k = atm_strike(quotes, forward)
    s = AtmSnapshot(strike=k)
    if k is None:
        return s
    call = next((q for q in quotes if q.strike == k and q.kind == "C"), None)
    put = next((q for q in quotes if q.strike == k and q.kind == "P"), None)
    s.call_iv = call.mark_iv if call else None
    s.put_iv = put.mark_iv if put else None
    ivs = [x for x in (s.call_iv, s.put_iv) if x is not None]
    s.atm_iv = sum(ivs) / len(ivs) if ivs else None
    if call and put and call.bid is not None and put.bid is not None:
        s.straddle_bid = call.bid + put.bid
    if call and put and call.ask is not None and put.ask is not None:
        s.straddle_ask = call.ask + put.ask
    if s.straddle_bid is not None and s.straddle_ask is not None:
        s.straddle_mid = (s.straddle_bid + s.straddle_ask) / 2
    elif call and put:
        # fall back to mark prices if one side of the book is empty? No: keep blank to avoid fake quotes.
        pass
    return s


def realized_vol(closes: list[float], hours_per_bar: float = 1.0) -> float | None:
    """Annualized realized vol (vol points) from a series of closes, sample stdev of log returns."""
    if len(closes) < 3:
        return None
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    n = len(rets)
    if n < 2:
        return None
    m = sum(rets) / n
    var = sum((r - m) ** 2 for r in rets) / (n - 1)
    bars_per_year = 24 * 365 / hours_per_bar
    return math.sqrt(var * bars_per_year) * 100


def window(series: list[tuple[int, float]], now_ms: int, days: float) -> list[float]:
    """Closes within the trailing `days` ending at now. series: [(ts_ms, close)] sorted."""
    start = now_ms - int(days * 86400 * 1000)
    return [c for t, c in series if start <= t <= now_ms]


def ratio(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def diff(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return a - b
