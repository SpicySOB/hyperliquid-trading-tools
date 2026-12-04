from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue
from .lighter import LIGHTER, mirror_rates


class Bybit(Venue):
    """Bybit USDT linear perpetuals. All Bybit API hosts geo-block some regions (HTTP 403).
    When the direct API fails, fall back to Lighter's public cross-venue funding feed
    (funding rate only: no OI, no order book)."""
    name = "bybit"

    def __init__(self, timeout: float = 20, allow_mirror: bool = True):
        super().__init__(timeout)
        self.base = self.env("BYBIT_BASE", "https://api.bybit.com").rstrip("/")
        self.allow_mirror = allow_mirror
        self.note = ""

    def snapshot(self):
        try:
            return self._direct()
        except Exception as e:
            if not self.allow_mirror:
                raise
            self.note = f"direct API failed ({str(e)[:60]}); funding from Lighter mirror, no OI/book"
            return mirror_rates(self, "bybit", venue_name="bybit")

    def _direct(self):
        out, cursor = [], ""
        for _ in range(10):
            url = f"{self.base}/v5/market/tickers?category=linear" + (f"&cursor={cursor}" if cursor else "")
            r = self.get(url)
            res = r.get("result") or {}
            for x in res.get("list", []):
                sym = x.get("symbol", "")
                if not sym.endswith("USDT"):
                    continue
                f = fnum(x.get("fundingRate"))
                ih = fnum(x.get("fundingIntervalHour")) or 8.0
                out.append(Quote(
                    venue=self.name, asset=split_multiplier(sym)[0], multiplier=split_multiplier(sym)[1], symbol=sym,
                    funding_apr=annualize(f, ih) if f is not None else None, interval_h=ih,
                    mark=fnum(x.get("markPrice")), oi_usd=fnum(x.get("openInterestValue")),
                    bid=fnum(x.get("bid1Price")), ask=fnum(x.get("ask1Price")),
                ))
            cursor = res.get("nextPageCursor") or ""
            if not cursor:
                break
        return out

    def book(self, q):
        if q.source != "direct":
            return None
        r = self.get(f"{self.base}/v5/market/orderbook?category=linear&symbol={q.symbol}&limit=100")
        res = r.get("result") or {}
        conv = lambda side: [(float(p), float(s)) for p, s in side]
        return Book(conv(res.get("b", [])), conv(res.get("a", [])))
