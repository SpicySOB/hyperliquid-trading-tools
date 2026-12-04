from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

PDX = "https://api.prod.paradex.trade/v1"


class Paradex(Venue):
    name = "paradex"

    def snapshot(self):
        summ = self.get(f"{PDX}/markets/summary?market=ALL").get("results", [])
        periods = {}
        try:
            for m in self.get(f"{PDX}/markets").get("results", []):
                if m.get("asset_kind") == "PERP":
                    periods[m["symbol"]] = fnum(m.get("funding_period_hours")) or 8.0
        except Exception:
            pass
        out = []
        for x in summ:
            sym = x.get("symbol", "")
            if not sym.endswith("-PERP"):
                continue
            f = fnum(x.get("funding_rate"))
            ih = periods.get(sym) or 8.0
            px = fnum(x.get("mark_price"))
            oi = fnum(x.get("open_interest"))
            out.append(Quote(
                venue=self.name, asset=split_multiplier(sym)[0], multiplier=split_multiplier(sym)[1], symbol=sym,
                funding_apr=annualize(f, ih) if f is not None else None, interval_h=ih,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                bid=fnum(x.get("bid")), ask=fnum(x.get("ask")),
                vol24_usd=fnum(x.get("volume_24h")),
            ))
        return out

    def book(self, q):
        d = self.get(f"{PDX}/orderbook/{q.symbol}?depth=100")
        conv = lambda side: [(float(p), float(s)) for p, s in side or []]
        return Book(conv(d.get("bids")), conv(d.get("asks"))).sorted()
