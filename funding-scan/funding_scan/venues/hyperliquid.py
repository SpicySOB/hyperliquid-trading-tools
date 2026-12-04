from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote, annualize
from ..symbols import split_multiplier
from .base import Venue

HL = "https://api.hyperliquid.xyz/info"


class Hyperliquid(Venue):
    def __init__(self, dex: str | None = None, timeout: float = 20):
        super().__init__(timeout)
        self.dex = dex
        self.name = f"hl-{dex}" if dex else "hyperliquid"

    def snapshot(self):
        body = {"type": "metaAndAssetCtxs"}
        if self.dex:
            body["dex"] = self.dex
        meta, ctxs = self.get(HL, body)
        out = []
        for u, c in zip(meta["universe"], ctxs):
            if u.get("isDelisted"):
                continue
            f = fnum(c.get("funding"))
            px = fnum(c.get("markPx"))
            oi = fnum(c.get("openInterest"))
            out.append(Quote(
                venue=self.name, asset=split_multiplier(u["name"])[0], multiplier=split_multiplier(u["name"])[1], symbol=u["name"],
                funding_apr=annualize(f, 1) if f is not None else None, interval_h=1,
                mark=px, oi_usd=(oi * px) if oi is not None and px else None,
                vol24_usd=fnum(c.get("dayNtlVlm")),
            ))
        return out

    def book(self, q):
        r = self.get(HL, {"type": "l2Book", "coin": q.symbol}) or {}
        lv = r.get("levels") or [[], []]
        conv = lambda side: [(float(x["px"]), float(x["sz"])) for x in side]
        return Book(conv(lv[0]), conv(lv[1]))
