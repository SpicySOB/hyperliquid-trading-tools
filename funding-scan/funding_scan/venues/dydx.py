from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

DYDX = "https://indexer.dydx.trade/v4"


class Dydx(Venue):
    name = "dydx"

    def snapshot(self):
        d = self.get(f"{DYDX}/perpetualMarkets")
        out = []
        for t, m in (d.get("markets") or {}).items():
            if m.get("status") not in (None, "ACTIVE"):
                continue
            f = fnum(m.get("nextFundingRate"))
            px = fnum(m.get("oraclePrice"))
            oi = fnum(m.get("openInterest"))
            out.append(Quote(
                venue=self.name, asset=split_multiplier(t)[0], multiplier=split_multiplier(t)[1], symbol=t,
                funding_apr=annualize(f, 1) if f is not None else None, interval_h=1,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                vol24_usd=fnum(m.get("volume24H")),
            ))
        return out

    def book(self, q):
        d = self.get(f"{DYDX}/orderbooks/perpetualMarket/{q.symbol}")
        conv = lambda side: [(float(x["price"]), float(x["size"])) for x in side or []]
        return Book(conv(d.get("bids")), conv(d.get("asks"))).sorted()
