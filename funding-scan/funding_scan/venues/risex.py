from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

RX = "https://api.rise.trade"


class Risex(Venue):
    name = "risex"

    def snapshot(self):
        d = self.get(f"{RX}/v1/markets")
        out = []
        for m in d["data"]["markets"]:
            if not m.get("active") or "deprecated" in m.get("display_name", "") or (m.get("config") or {}).get("unlocked") is False:
                continue
            f = fnum(m.get("current_funding_rate"))  # hourly decimal
            ih = (fnum(m.get("funding_interval")) or 3.6e12) / 3.6e12  # ns -> hours
            px = fnum(m.get("mark_price"))
            oi = fnum(m.get("open_interest"))
            base = m["display_name"].split("/")[0]
            out.append(Quote(
                venue=self.name, asset=split_multiplier(base)[0], multiplier=split_multiplier(base)[1], symbol=str(m["market_id"]),
                funding_apr=annualize(f, ih) if f is not None else None, interval_h=ih,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                vol24_usd=fnum(m.get("quote_volume_24h")),
            ))
        return out

    def book(self, q):
        d = (self.get(f"{RX}/v1/orderbook?market_id={q.symbol}&limit=100") or {}).get("data") or {}
        conv = lambda side: [(float(x["price"]), float(x["quantity"])) for x in side or []]
        return Book(conv(d.get("bids")), conv(d.get("asks"))).sorted()
