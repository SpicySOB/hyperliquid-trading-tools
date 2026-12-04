"""Core data types and arithmetic: normalization, slippage, costs, pair selection."""
from __future__ import annotations

from dataclasses import dataclass, field

HOURS_PER_YEAR = 24 * 365


def annualize(rate_per_interval: float, interval_hours: float) -> float:
    """Simple annualization of a per-interval funding rate (decimal)."""
    if interval_hours <= 0:
        raise ValueError("interval_hours must be > 0")
    return rate_per_interval * HOURS_PER_YEAR / interval_hours


@dataclass
class Quote:
    venue: str
    asset: str                 # normalized base, e.g. BTC
    symbol: str                # venue-native market id/symbol used for book lookups
    funding_apr: float | None  # decimal (0.1095 = 10.95%)
    interval_h: float
    mark: float | None = None
    oi_usd: float | None = None
    bid: float | None = None   # top of book if the snapshot carries it
    ask: float | None = None
    source: str = "direct"     # "direct" or "lighter-mirror"
    quotes: dict | None = None # variational-style size quotes
    multiplier: float = 1.0    # contract multiplier from symbol (kPEPE, 1000PEPE -> 1000)
    unit_px: float | None = None  # price per 1 underlying unit (mark / multiplier), set during scan
    vol24_usd: float | None = None


@dataclass
class Book:
    bids: list[tuple[float, float]] = field(default_factory=list)  # (price, base qty), best first
    asks: list[tuple[float, float]] = field(default_factory=list)

    def sorted(self) -> "Book":
        return Book(sorted(self.bids, key=lambda x: -x[0]), sorted(self.asks, key=lambda x: x[0]))


def vwap(levels: list[tuple[float, float]], notional: float) -> float | None:
    """Average fill price for `notional` USD walking the book. None if the book is too thin."""
    rem, cost, qty = notional, 0.0, 0.0
    for p, q in levels:
        if p <= 0 or q <= 0:
            continue
        take = min(rem, p * q)
        cost += take
        qty += take / p
        rem -= take
        if rem <= 1e-9:
            return cost / qty
    return None


def book_metrics(book: Book | None, notional: float) -> dict:
    """Top-of-book spread and per-side VWAP slippage vs mid, in bps."""
    out = {"bid": None, "ask": None, "spread_bps": None, "slip_bps": None, "thin": False}
    if not book:
        return out
    b = book.sorted()
    if not b.bids or not b.asks:
        out["thin"] = True
        return out
    bid, ask = b.bids[0][0], b.asks[0][0]
    mid = (bid + ask) / 2
    out["bid"], out["ask"] = bid, ask
    out["spread_bps"] = (ask - bid) / mid * 1e4
    vb, va = vwap(b.bids, notional), vwap(b.asks, notional)
    if vb is None or va is None:
        out["thin"] = True
        return out
    # average of buy-side and sell-side slippage vs mid = half the round-trip VWAP gap
    out["slip_bps"] = (va - vb) / 2 / mid * 1e4
    return out


def round_trip_cost_bps(fee_short_bps: float, fee_long_bps: float, slip_short_bps: float | None,
                        slip_long_bps: float | None, pair_basis_bps: float) -> float:
    """Round trip, both legs: 2 x (fee + entry slippage) per leg + cross-venue entry basis."""
    s = 2 * (fee_short_bps + (slip_short_bps or 0.0))
    l = 2 * (fee_long_bps + (slip_long_bps or 0.0))
    return s + l + pair_basis_bps


def breakeven_days(rt_cost_bps: float, gross_apr: float) -> float | None:
    if gross_apr <= 0:
        return None
    return rt_cost_bps / 1e4 / (gross_apr / 365)


def net_apr(gross_apr: float, rt_cost_bps: float, hold_days: float) -> float:
    """Gross funding gap minus round-trip cost amortized over `hold_days`."""
    if hold_days <= 0:
        raise ValueError("hold_days must be > 0")
    return gross_apr - rt_cost_bps / 1e4 * 365 / hold_days


@dataclass
class PairRow:
    asset: str
    short: Quote
    long: Quote
    gross_apr: float
    net_apr: float
    spread_short_bps: float | None
    spread_long_bps: float | None
    slip_short_bps: float | None
    slip_long_bps: float | None
    pair_basis_bps: float
    rt_cost_bps: float
    be_days: float | None
    flags: list[str] = field(default_factory=list)


def candidate_pairs(quotes_by_asset: dict[str, list[Quote]], all_pairs: bool = False) -> list[tuple[Quote, Quote]]:
    """Ordered (short, long) pairs where short has the higher funding. Best-gap pair per asset unless all_pairs."""
    out = []
    for asset, qs in quotes_by_asset.items():
        qs = [q for q in qs if q.funding_apr is not None]
        pairs = []
        for i in range(len(qs)):
            for j in range(len(qs)):
                if i == j or qs[i].venue == qs[j].venue:
                    continue
                if qs[i].funding_apr > qs[j].funding_apr:
                    pairs.append((qs[i], qs[j]))
        pairs.sort(key=lambda p: -(p[0].funding_apr - p[1].funding_apr))
        out += pairs if all_pairs else pairs[:1]
    return out
