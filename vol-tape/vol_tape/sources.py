"""Public data sources. No API keys."""
from __future__ import annotations

import datetime as dt
import time

from .core import OptionQuote, parse_deribit_expiry
from .http import fnum, request_json

DERIBIT = "https://www.deribit.com/api/v2/public/"
DERIVE = "https://api.derive.xyz/v3/public/"
HL = "https://api.hyperliquid.xyz/info"

# Deribit: BTC/ETH options are inverse (coin-margined); SOL options are USDC-settled linear (SOL_USDC-*).
DERIBIT_OPT = {
    "BTC": {"currency": "BTC", "prefix": "BTC-", "index": "btc_usd", "perp": "BTC-PERPETUAL", "dvol": "BTC", "quote": "BTC"},
    "ETH": {"currency": "ETH", "prefix": "ETH-", "index": "eth_usd", "perp": "ETH-PERPETUAL", "dvol": "ETH", "quote": "ETH"},
    "SOL": {"currency": "USDC", "prefix": "SOL_USDC-", "index": "sol_usdc", "perp": "SOL_USDC-PERPETUAL", "dvol": None, "quote": "USDC"},
}


def deribit(method: str, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return request_json(DERIBIT + method + ("?" + q if q else ""))["result"]


def deribit_chain(coin: str) -> list[OptionQuote]:
    cfg = DERIBIT_OPT[coin]
    rows = deribit("get_book_summary_by_currency", currency=cfg["currency"], kind="option")
    out = []
    for r in rows:
        name = r["instrument_name"]
        if not name.startswith(cfg["prefix"]):
            continue
        parts = name.split("-")
        if len(parts) != 4:
            continue
        try:
            exp = parse_deribit_expiry(parts[1])
            k = float(parts[2].replace("d", "."))
        except (ValueError, KeyError):
            continue
        out.append(OptionQuote(exp, k, parts[3], fnum(r.get("mark_iv")), fnum(r.get("bid_price")),
                               fnum(r.get("ask_price")), fnum(r.get("underlying_price")), name))
    return out


def deribit_index(coin: str) -> float | None:
    return fnum(deribit("get_index_price", index_name=DERIBIT_OPT[coin]["index"]).get("index_price"))


def deribit_dvol(coin: str, now: float) -> float | None:
    cur = DERIBIT_OPT[coin]["dvol"]
    if not cur:
        return None
    d = deribit("get_volatility_index_data", currency=cur, start_timestamp=int((now - 3 * 3600) * 1000),
                end_timestamp=int(now * 1000), resolution=60).get("data") or []
    return fnum(d[-1][4]) if d else None


def deribit_perp_hourly(coin: str, now: float, days: float = 31) -> list[tuple[int, float]]:
    r = deribit("get_tradingview_chart_data", instrument_name=DERIBIT_OPT[coin]["perp"], resolution=60,
                start_timestamp=int((now - days * 86400) * 1000), end_timestamp=int(now * 1000))
    return sorted(zip([int(t) for t in r.get("ticks", [])], [float(c) for c in r.get("close", [])]))


def hl_hourly(coin: str, now: float, days: float = 31) -> list[tuple[int, float]]:
    r = request_json(HL, {"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h",
                                                           "startTime": int((now - days * 86400) * 1000),
                                                           "endTime": int(now * 1000)}})
    # use candle close time; drop the still-open candle
    out = [(int(x["T"]), float(x["c"])) for x in r or [] if int(x["T"]) <= now * 1000]
    return sorted(out)


def derive_expiries(coin: str) -> list[str]:
    r = request_json(DERIVE + "get_all_instruments", {"currency": coin, "instrument_type": "option",
                                                      "expired": False, "page_size": 1000})
    inst = (r.get("result") or {}).get("instruments") or []
    return sorted({i["instrument_name"].split("-")[1] for i in inst if i.get("is_active")})


def derive_chain(coin: str, expiry_code: str) -> list[OptionQuote]:
    r = request_json(DERIVE + "get_tickers", {"currency": coin, "instrument_type": "option", "expiry_date": expiry_code})
    tick = (r.get("result") or {}).get("tickers") or {}
    exp = dt.datetime.strptime(expiry_code, "%Y%m%d").replace(hour=8, tzinfo=dt.timezone.utc)
    out = []
    for name, x in tick.items():
        parts = name.split("-")
        if len(parts) != 4:
            continue
        op = x.get("option_pricing") or {}
        iv = fnum(op.get("i"))
        out.append(OptionQuote(exp, float(parts[2]), parts[3], iv * 100 if iv else None,
                               fnum(x.get("b")) or None, fnum(x.get("a")) or None,
                               fnum(op.get("f")) or fnum(x.get("I")), name))
    return out
