from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

TX = "https://rpc.txflow.com/info"
TXH = {"x-api-version": "2026-08-16"}


class TxFlow(Venue):
    """TxFlow: HL-style info API. nodeCtx.funding is in PERCENT per hour. No bulk ctx endpoint,
    so one call per market."""
    name = "txflow"

    def snapshot(self):
        uni = self.get(TX, {"type": "perpMeta", "includeDelisted": False}, TXH)["data"]["universe"]
        todo = [m for m in uni if not (m.get("haltTrading") or m.get("delisted"))]

        def one(m):
            c = self.get(TX, {"type": "activeAssetCtx", "coin": str(m["index"])}, TXH)
            d = (c or {}).get("data") or {}
            n = d.get("nodeCtx") or {}
            f = fnum(n.get("funding"))
            px = fnum(d.get("markPx"))
            oi = fnum(n.get("openInterest") or d.get("openInterest"))
            return Quote(
                venue=self.name, asset=split_multiplier(m.get("baseCurrency") or m["name"])[0], multiplier=split_multiplier(m.get("baseCurrency") or m["name"])[1], symbol=str(m["index"]),
                funding_apr=annualize(f / 100, 1) if f is not None else None, interval_h=1,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                vol24_usd=fnum(d.get("dayNtlVlm")),
            )

        with ThreadPoolExecutor(max_workers=8) as ex:
            out = list(ex.map(one, todo))
        return out

    def book(self, q):
        r = self.get(TX, {"type": "l2Book", "coin": q.symbol}, TXH)
        lv = ((r or {}).get("data") or {}).get("levels") or [[], []]
        conv = lambda side: [(float(x["px"]), float(x["sz"])) for x in side]
        return Book(conv(lv[0]), conv(lv[1]))
