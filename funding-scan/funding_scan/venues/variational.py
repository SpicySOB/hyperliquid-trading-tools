from __future__ import annotations

from ..http import fnum
from ..model import Book, Quote
from ..symbols import split_multiplier
from .base import Venue

VAR = "https://omni-client-api.prod.ap-northeast-1.variational.io/metadata/v2/stats"


class Variational(Venue):
    """Variational Omni: RFQ venue with size-tiered quotes instead of an order book.
    `funding.last.annualized_rate` is already annualized. Exactly 0 is treated as unknown."""
    name = "variational"
    has_book = False

    def snapshot(self):
        d = self.get(VAR)
        listings = d.get("listings", d) if isinstance(d, dict) else d
        out = []
        for x in listings:
            if x.get("contract_type") not in (None, "perpetual"):
                continue
            f = x.get("funding") or {}
            ann = fnum((f.get("last") or {}).get("annualized_rate"))
            if ann == 0:
                ann = None
            ih = (fnum(f.get("interval_seconds")) or 28800) / 3600
            oi = x.get("open_interest") or {}
            oi_usd = None
            if oi:
                a, b = fnum(oi.get("long_open_interest")), fnum(oi.get("short_open_interest"))
                oi_usd = (a or 0) + (b or 0) if (a is not None or b is not None) else None
            q = x.get("quotes") or {}
            base = q.get("base") or {}
            out.append(Quote(
                venue=self.name, asset=split_multiplier(x["ticker"])[0], multiplier=split_multiplier(x["ticker"])[1], symbol=x["ticker"],
                funding_apr=ann, interval_h=ih, oi_usd=oi_usd,
                bid=fnum(base.get("bid")), ask=fnum(base.get("ask")), quotes=q,
                vol24_usd=fnum(x.get("volume_24h")),
            ))
        return out

    def book(self, q):
        return None
