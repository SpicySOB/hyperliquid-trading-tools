"""Scan orchestration: collect venue snapshots, build pairs, price costs, format output."""
from __future__ import annotations

import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from importlib import resources

from .model import (PairRow, Quote, book_metrics, breakeven_days, candidate_pairs, net_apr,
                    round_trip_cost_bps)
from .venues import DEFAULT_VENUES, VENUES
from .venues.base import VenueStatus


def load_fees(path: str | None = None) -> dict:
    if path:
        with open(path) as fh:
            d = json.load(fh)
    else:
        d = json.loads(resources.files("funding_scan").joinpath("fees.json").read_text())
    return {k: v for k, v in d.items() if not k.startswith("_")}


def collect(venue_names: list[str], timeout: float = 20) -> tuple[list[Quote], list[VenueStatus], dict]:
    clients = {}
    for n in venue_names:
        clients[n] = VENUES[n](timeout)
    quotes: list[Quote] = []
    status: list[VenueStatus] = []

    def run(n):
        t = time.time()
        try:
            qs = clients[n].snapshot()
            return n, qs, VenueStatus(n, True, len(qs), time.time() - t, getattr(clients[n], "note", ""))
        except Exception as e:
            return n, [], VenueStatus(n, False, 0, time.time() - t, f"{type(e).__name__}: {str(e)[:100]}")

    with ThreadPoolExecutor(max_workers=min(8, len(venue_names) or 1)) as ex:
        for n, qs, st in ex.map(run, venue_names):
            quotes += qs
            status.append(st)
    return quotes, status, clients


def dedupe_venue_assets(quotes: list[Quote]) -> list[Quote]:
    """If one venue lists the same underlying twice (e.g. CAT and 1000CAT), keep the plain symbol."""
    best: dict[tuple[str, str], Quote] = {}
    for q in quotes:
        k = (q.venue, q.asset)
        cur = best.get(k)
        if cur is None or (len(q.symbol) < len(cur.symbol)):
            best[k] = q
    return list(best.values())


PRICE_TOL = 0.05  # max relative unit-price gap between two legs before they are treated as different underlyings
POW10 = (1e-6, 1e-3, 1e-2, 1e-1, 1e1, 1e2, 1e3, 1e6)


def set_unit_prices(quotes: list[Quote]) -> None:
    for q in quotes:
        px = q.mark
        if px is None and q.bid and q.ask:
            px = (q.bid + q.ask) / 2
        q.unit_px = px / (q.multiplier or 1.0) if px else None


def price_check(a: Quote, b: Quote, tol: float = PRICE_TOL) -> tuple[str, float]:
    """Compare unit prices of two legs. Returns (status, scale) where scale converts b's price units to a's.
    status: ok | multiplier (undeclared 10^k contract multiplier) | mismatch (different underlying) | unknown."""
    if not a.unit_px or not b.unit_px:
        return "unknown", 1.0
    r = b.unit_px / a.unit_px
    if abs(r - 1) <= tol:
        return "ok", 1.0
    # An undeclared 10^k contract multiplier is only inferred with a tight tolerance; a looser match
    # (e.g. ratio 104) is more likely a different underlying that happens to share a ticker.
    tight = min(tol, 0.02)
    for k in POW10:
        if abs(r / k - 1) <= tight:
            return "multiplier", 1.0 / k
    return "mismatch", 1.0


def group_by_asset(quotes: list[Quote], assets: set[str] | None, exclude: set[str]) -> dict[str, list[Quote]]:
    g: dict[str, list[Quote]] = {}
    for q in quotes:
        if q.funding_apr is None:
            continue
        if assets and q.asset not in assets:
            continue
        if q.asset in exclude:
            continue
        g.setdefault(q.asset, []).append(q)
    return {a: qs for a, qs in g.items() if len({q.venue for q in qs}) >= 2}


def variational_quote_metrics(q: Quote, notional: float) -> dict:
    """Variational publishes size-tiered bid/ask quotes (1k, 100k, 1M). Interpolate the half-spread in
    log-notional between the tiers bracketing `notional`; clamp outside the tier range."""
    out = {"bid": q.bid, "ask": q.ask, "spread_bps": None, "slip_bps": None, "thin": False}
    tiers = []
    for k, v in (q.quotes or {}).items():
        if k.startswith("size_") and isinstance(v, dict):
            mult = {"k": 1e3, "m": 1e6}.get(k[-1].lower(), 1)
            try:
                size = float(k[5:-1]) * mult
                b, a = float(v["bid"]), float(v["ask"])
            except (KeyError, TypeError, ValueError):
                continue
            if b > 0 and a > 0:
                tiers.append((size, (a - b) / (a + b) * 1e4))  # half-spread bps = per-side slippage
    if not tiers:
        base = (q.quotes or {}).get("base") or {}
        try:
            b, a = float(base["bid"]), float(base["ask"])
            tiers.append((0.0, (a - b) / (a + b) * 1e4))
        except (KeyError, TypeError, ValueError):
            return out
    tiers.sort()
    x = math.log(max(notional, 1.0))
    if notional <= tiers[0][0] or len(tiers) == 1:
        half = tiers[0][1]
    elif notional >= tiers[-1][0]:
        half = tiers[-1][1]
        out["thin"] = True
    else:
        half = tiers[-1][1]
        for (s0, h0), (s1, h1) in zip(tiers, tiers[1:]):
            if s0 <= notional <= s1:
                w = (x - math.log(s0)) / (math.log(s1) - math.log(s0))
                half = h0 + w * (h1 - h0)
                break
    out["slip_bps"] = half
    out["spread_bps"] = 2 * half
    return out


def fetch_books(pairs, clients, notional: float, workers: int = 8) -> dict:
    """Fetch book metrics for each distinct (venue, symbol) appearing in pairs."""
    need = {}
    for s, l in pairs:
        need[(s.venue, s.symbol)] = s
        need[(l.venue, l.symbol)] = l

    def one(k):
        q = need[k]
        c = clients[q.venue]
        if q.venue == "variational":
            return k, variational_quote_metrics(q, notional)
        try:
            bk = c.book(q)
        except Exception:
            bk = None
        m = book_metrics(bk, notional)
        if q.venue == "binance" and q.oi_usd is None:
            try:
                q.oi_usd = c.open_interest_usd(q)
            except Exception:
                pass
        return k, m

    res = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for k, m in ex.map(one, list(need)):
            res[k] = m
    return res


def build_rows(pairs, books, fees: dict, exec_mode: str, hold_days: float, extreme_apr: float = 1.0) -> list[PairRow]:
    rows = []
    for s, l in pairs:
        ms = books.get((s.venue, s.symbol), {})
        ml = books.get((l.venue, l.symbol), {})
        fs = fees.get(s.venue, {}).get(exec_mode, 0.0)
        fl = fees.get(l.venue, {}).get(exec_mode, 0.0)
        basis = 0.0
        status, scale = price_check(s, l)
        sb, la = ms.get("bid"), ml.get("ask")
        if sb and la:
            la_s = la * scale
            sb_s = sb
            mid = (sb_s + la_s) / 2
            basis = (la_s - sb_s) / mid * 1e4  # signed: negative = favorable entry
        flags = []
        if status == "multiplier":
            flags.append("mult_inferred")
        if status == "mismatch":
            flags.append("px_mismatch")
        if status == "unknown":
            flags.append("px_unverified")
        if ms.get("thin") or not ms:
            flags.append("thin_short")
        if ml.get("thin") or not ml:
            flags.append("thin_long")
        if s.source != "direct":
            flags.append(f"short:{s.source}")
        if l.source != "direct":
            flags.append(f"long:{l.source}")
        if extreme_apr and extreme_apr > 0:
            for leg in (s, l):
                if leg.funding_apr is not None and abs(leg.funding_apr) >= extreme_apr:
                    flags.append("extreme")
                    break
        gross = s.funding_apr - l.funding_apr
        rt = round_trip_cost_bps(fs, fl, ms.get("slip_bps"), ml.get("slip_bps"), basis)
        rows.append(PairRow(
            asset=s.asset, short=s, long=l, gross_apr=gross, net_apr=net_apr(gross, rt, hold_days),
            spread_short_bps=ms.get("spread_bps"), spread_long_bps=ml.get("spread_bps"),
            slip_short_bps=ms.get("slip_bps"), slip_long_bps=ml.get("slip_bps"),
            pair_basis_bps=basis, rt_cost_bps=rt, be_days=breakeven_days(rt, gross), flags=flags,
        ))
    rows.sort(key=lambda r: -r.net_apr)
    return rows


# ---------- formatting ----------

def pct(x, w=7, d=1):
    return f"{'n/a':>{w}}" if x is None else f"{x * 100:>{w}.{d}f}%"


def bps(x, w=6, d=1):
    return f"{'n/a':>{w}}" if x is None else f"{x:>{w}.{d}f}"


def usd(x, w=7):
    if x is None:
        return f"{'n/a':>{w}}"
    if abs(x) >= 1e9:
        return f"{'$' + format(x / 1e9, '.1f') + 'B':>{w}}"
    if abs(x) >= 1e6:
        return f"{'$' + format(x / 1e6, '.1f') + 'M':>{w}}"
    return f"{'$' + format(x / 1e3, '.0f') + 'k':>{w}}"


def vlabel(q: Quote) -> str:
    return q.venue + ("*" if q.source != "direct" else "")


def format_table(rows: list[PairRow], top: int, notional: float, hold_days: float, exec_mode: str) -> str:
    hdr = (f"{'asset':<9} {'short':<12} {'long':<12} {'shortAPR':>8} {'longAPR':>8} {'grossAPR':>8} {'netAPR':>8} "
           f"{'sprdS':>6} {'sprdL':>6} {'slipS':>6} {'slipL':>6} {'basis':>6} {'RTcost':>7} {'BE d':>6} "
           f"{'OI short':>8} {'OI long':>8}  flags")
    lines = [f"notional ${notional:,.0f} per leg | exec {exec_mode} | net APR amortizes round-trip cost over {hold_days:g} days | APR = simple annualized",
             hdr, "-" * len(hdr)]
    for r in rows[:top]:
        be = "n/a" if r.be_days is None else (f"{r.be_days:.1f}" if r.be_days < 1000 else ">999")
        lines.append(
            f"{r.asset:<9} {vlabel(r.short):<12} {vlabel(r.long):<12} {pct(r.short.funding_apr, 8)} {pct(r.long.funding_apr, 8)} "
            f"{pct(r.gross_apr, 8)} {pct(r.net_apr, 8)} {bps(r.spread_short_bps)} {bps(r.spread_long_bps)} "
            f"{bps(r.slip_short_bps)} {bps(r.slip_long_bps)} {bps(r.pair_basis_bps)} {bps(r.rt_cost_bps, 7)} {be:>6} "
            f"{usd(r.short.oi_usd, 8)} {usd(r.long.oi_usd, 8)}  {','.join(r.flags)}")
    return "\n".join(lines)


def format_status(status: list[VenueStatus]) -> str:
    parts = []
    for s in status:
        tag = "ok" if s.ok else "FAILED"
        extra = f" ({s.note})" if s.note else ""
        parts.append(f"{s.venue}: {tag} {s.markets} mkts {s.seconds:.1f}s{extra}")
    return "venues | " + " | ".join(parts)


CSV_COLS = ["asset", "short_venue", "long_venue", "short_apr", "long_apr", "gross_apr", "net_apr",
            "spread_short_bps", "spread_long_bps", "slip_short_bps", "slip_long_bps", "pair_basis_bps",
            "rt_cost_bps", "breakeven_days", "oi_short_usd", "oi_long_usd", "short_source", "long_source", "flags"]


def row_dict(r: PairRow) -> dict:
    return {
        "asset": r.asset, "short_venue": vlabel(r.short), "long_venue": vlabel(r.long),
        "short_apr": r.short.funding_apr, "long_apr": r.long.funding_apr, "gross_apr": r.gross_apr, "net_apr": r.net_apr,
        "spread_short_bps": r.spread_short_bps, "spread_long_bps": r.spread_long_bps,
        "slip_short_bps": r.slip_short_bps, "slip_long_bps": r.slip_long_bps, "pair_basis_bps": r.pair_basis_bps,
        "rt_cost_bps": r.rt_cost_bps, "breakeven_days": r.be_days,
        "oi_short_usd": r.short.oi_usd, "oi_long_usd": r.long.oi_usd,
        "short_source": r.short.source, "long_source": r.long.source, "flags": ",".join(r.flags),
    }
