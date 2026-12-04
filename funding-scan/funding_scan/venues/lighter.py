from __future__ import annotations

from collections import defaultdict

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

LIGHTER = "https://mainnet.zklighter.elliot.ai"


def mirror_rates(client: Venue, exchange: str, venue_name: str) -> list[Quote]:
    """Read Lighter's public cross-venue funding feed. `rate` is an 8h-equivalent decimal for every exchange."""
    d = client.get(f"{LIGHTER}/api/v1/funding-rates")
    out = []
    for x in d.get("funding_rates", []):
        if x.get("exchange") != exchange:
            continue
        r = fnum(x.get("rate"))
        out.append(Quote(
            venue=venue_name, asset=split_multiplier(x["symbol"])[0], multiplier=split_multiplier(x["symbol"])[1], symbol=str(x.get("market_id")),
            funding_apr=annualize(r, 8) if r is not None else None, interval_h=8,
            source="direct" if exchange == "lighter" else "lighter-mirror",
        ))
    return out


class Lighter(Venue):
    name = "lighter"

    def snapshot(self):
        qs = mirror_rates(self, "lighter", "lighter")
        det = self.get(f"{LIGHTER}/api/v1/orderBookDetails")
        by_id = {}
        for m in det.get("order_book_details", []):
            if m.get("market_type") == "perp" and m.get("status") == "active":
                by_id[str(m["market_id"])] = m
        out = []
        for q in qs:
            m = by_id.get(q.symbol)
            if not m:
                continue
            q.mark = fnum(m.get("mark_price"))
            q.oi_usd = fnum(m.get("open_interest_usd"))
            if q.oi_usd is None:
                oi = fnum(m.get("open_interest"))
                q.oi_usd = oi * q.mark if oi is not None and q.mark else None
            q.vol24_usd = fnum(m.get("daily_quote_token_volume"))
            out.append(q)
        return out

    def book(self, q):
        d = self.get(f"{LIGHTER}/api/v1/orderBookOrders?market_id={q.symbol}&limit=250")
        def agg(orders):
            lv = defaultdict(float)
            for o in orders or []:
                p, s = fnum(o.get("price")), fnum(o.get("remaining_base_amount"))
                if p and s:
                    lv[p] += s
            return list(lv.items())
        return Book(agg(d.get("bids")), agg(d.get("asks"))).sorted()
