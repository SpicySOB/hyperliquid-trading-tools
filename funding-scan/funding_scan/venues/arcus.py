from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

AR = "https://api.arcus.xyz"


class Arcus(Venue):
    name = "arcus"

    def snapshot(self):
        d = self.get(f"{AR}/v1/markets")
        out = []
        for m in d.get("markets", []):
            if m.get("status") not in (None, "ONLINE") or m.get("type") not in (None, "PERPETUAL"):
                continue
            f = fnum(m.get("fundingRate"))  # hourly
            px = fnum(m.get("markPrice"))
            oi = fnum(m.get("openInterest"))
            out.append(Quote(
                venue=self.name, asset=split_multiplier(m.get("baseAsset") or m["marketDisplayName"])[0], multiplier=split_multiplier(m.get("baseAsset") or m["marketDisplayName"])[1], symbol=m["marketDisplayName"],
                funding_apr=annualize(f, 1) if f is not None else None, interval_h=1,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                vol24_usd=fnum(m.get("volume24hNotional")),
            ))
        return out

    def book(self, q):
        d = self.get(f"{AR}/v1/l2OrderBook/{q.symbol}?nLevels=100") or {}
        conv = lambda side: [(float(p), float(s)) for p, s in side or []]
        return Book(conv(d.get("bids")), conv(d.get("asks"))).sorted()
