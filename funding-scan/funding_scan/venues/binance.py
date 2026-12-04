from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue


class Binance(Venue):
    """Binance USDⓈ-M perpetuals. fapi.binance.com is geo-blocked (HTTP 451) in some regions;
    www.binance.com serves the same public /fapi paths. Override with BINANCE_FAPI_BASE."""
    name = "binance"

    def __init__(self, timeout: float = 20):
        super().__init__(timeout)
        self.base = self.env("BINANCE_FAPI_BASE", "https://www.binance.com").rstrip("/")

    def snapshot(self):
        prem = self.get(f"{self.base}/fapi/v1/premiumIndex")
        try:
            info = {x["symbol"]: fnum(x.get("fundingIntervalHours")) for x in self.get(f"{self.base}/fapi/v1/fundingInfo")}
        except Exception:
            info = {}
        try:
            vol = {x["symbol"]: fnum(x.get("quoteVolume")) for x in self.get(f"{self.base}/fapi/v1/ticker/24hr")}
        except Exception:
            vol = {}
        out = []
        for x in prem:
            sym = x.get("symbol", "")
            if not sym.endswith("USDT"):
                continue
            f = fnum(x.get("lastFundingRate"))
            ih = info.get(sym) or 8.0
            out.append(Quote(
                venue=self.name, asset=split_multiplier(sym)[0], multiplier=split_multiplier(sym)[1], symbol=sym,
                funding_apr=annualize(f, ih) if f is not None else None, interval_h=ih,
                mark=fnum(x.get("markPrice")), vol24_usd=vol.get(sym),
            ))
        return out

    def book(self, q):
        r = self.get(f"{self.base}/fapi/v1/depth?symbol={q.symbol}&limit=100")
        conv = lambda side: [(float(p), float(s)) for p, s in side]
        return Book(conv(r.get("bids", [])), conv(r.get("asks", [])))

    def open_interest_usd(self, q: Quote) -> float | None:
        r = self.get(f"{self.base}/fapi/v1/openInterest?symbol={q.symbol}")
        oi = fnum(r.get("openInterest"))
        return oi * q.mark if oi is not None and q.mark else None
