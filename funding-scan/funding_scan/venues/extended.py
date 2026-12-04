from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

EXT = "https://api.starknet.extended.exchange/api/v1/info"


class Extended(Venue):
    name = "extended"

    def snapshot(self):
        d = self.get(f"{EXT}/markets").get("data", [])
        out = []
        for m in d:
            if m.get("type") not in (None, "PERPETUAL") or m.get("active") is False:
                continue
            if "_24_5" in m["name"]:  # separate weekday-hours listing of the same underlying
                continue
            st = m.get("marketStats") or {}
            f = fnum(st.get("fundingRate"))
            out.append(Quote(
                venue=self.name, asset=split_multiplier(m.get("assetName") or m["name"])[0], multiplier=split_multiplier(m.get("assetName") or m["name"])[1], symbol=m["name"],
                funding_apr=annualize(f, 1) if f is not None else None, interval_h=1,
                mark=fnum(st.get("markPrice")), oi_usd=fnum(st.get("openInterest")),
                bid=fnum(st.get("bidPrice")), ask=fnum(st.get("askPrice")),
                vol24_usd=fnum(st.get("dailyVolume")),
            ))
        return out

    def book(self, q):
        d = self.get(f"{EXT}/markets/{q.symbol}/orderbook").get("data") or {}
        conv = lambda side: [(float(x["price"]), float(x["qty"])) for x in side or []]
        return Book(conv(d.get("bid")), conv(d.get("ask"))).sorted()
