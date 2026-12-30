"""Optional snapshot of out-of-the-money option wings. Public endpoints only."""
from __future__ import annotations

import datetime as dt
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from . import sources
from .core import OptionQuote, atm_snapshot, ratio, select_tenors
from .http import fnum, request_json

WING_TENORS = ["0d", "1d", "7d"]
TARGET_DELTAS = (0.05, 0.10, 0.15, 0.20, 0.30)
WING_COLS = ["run_utc", "coin", "venue", "tenor", "expiry_utc", "hours_to_expiry", "option_type", "instrument",
             "target_delta", "strike", "delta", "mark_iv", "bid", "bid_size", "ask", "ask_size", "mark", "quote_ccy",
             "index_price", "atm_iv", "dvol", "mark_iv_over_dvol", "quote_utc", "error"]


def num(x):
    v = fnum(x)
    return v if v is not None and math.isfinite(v) else None


def rnd(x, n=4):
    return "" if x is None else round(x, n)


def log(msg):
    print(f"vol-tape wings: {msg}", file=sys.stderr)


def default_wings_path(out: str) -> str:
    root, ext = os.path.splitext(out)
    return (root if ext.lower() == ".csv" else out) + "_wings.csv"


def quote_time(ms):
    v = num(ms)
    if v is None:
        return ""
    try:
        return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return ""


def nearest(quotes: list[dict], kind: str, target: float) -> dict | None:
    cands = [q for q in quotes if q["kind"] == kind and q.get("delta") is not None]
    if not cands:
        return None
    return min(cands, key=lambda q: (abs(abs(q["delta"]) - target), q["strike"]))


def derive_quotes(coin: str, expiry: dt.datetime):
    r = request_json(sources.DERIVE + "get_tickers",
                     {"currency": coin, "instrument_type": "option", "expiry_date": expiry.strftime("%Y%m%d")},
                     timeout=15, retries=2)
    if r.get("error"):
        raise RuntimeError(str(r["error"]))
    tick = (r.get("result") or {}).get("tickers") or {}
    out = []
    for name, x in tick.items():
        try:
            parts = name.split("-")
            if len(parts) != 4 or parts[3] not in ("C", "P"):
                continue
            op = x.get("option_pricing") or {}
            iv = num(op.get("i"))
            mark = num(op.get("m"))
            if mark is None:
                mark = num(x.get("M"))
            out.append({"name": name, "strike": float(parts[2]), "kind": parts[3],
                        "delta": num(op.get("d")), "mark_iv": iv * 100 if iv else None,
                        "bid": num(x.get("b")) or None, "bid_size": num(x.get("B")),
                        "ask": num(x.get("a")) or None, "ask_size": num(x.get("A")),
                        "mark": mark, "index": num(x.get("I")), "forward": num(op.get("f")) or num(x.get("I")),
                        "quote_utc": quote_time(x.get("t"))})
        except (ValueError, TypeError, AttributeError) as e:
            log(f"skipping malformed Derive ticker {name}: {e}")
    return out


def deribit_approx_delta(q: OptionQuote, now: dt.datetime, index: float | None) -> float | None:
    """Black-76 delta used only to shortlist Deribit options; final selection uses exchange deltas."""
    fwd = q.forward or index
    t = (q.expiry - now).total_seconds() / (365 * 86400)
    if not fwd or fwd <= 0 or q.strike <= 0 or not q.mark_iv or q.mark_iv <= 0 or t <= 0:
        return None
    vol = q.mark_iv / 100 * math.sqrt(t)
    d1 = (math.log(fwd / q.strike) + 0.5 * vol * vol) / vol
    call = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    return call if q.kind == "C" else call - 1


def deribit_ticker(q: OptionQuote) -> dict:
    x = request_json(sources.DERIBIT + "ticker?instrument_name=" + q.name, timeout=15, retries=2)["result"]
    return {"name": q.name, "strike": q.strike, "kind": q.kind,
            "delta": num((x.get("greeks") or {}).get("delta")), "mark_iv": num(x.get("mark_iv")),
            "bid": num(x.get("best_bid_price")) or None, "bid_size": num(x.get("best_bid_amount")),
            "ask": num(x.get("best_ask_price")) or None, "ask_size": num(x.get("best_ask_amount")),
            "mark": num(x.get("mark_price")), "index": num(x.get("index_price")),
            "forward": num(x.get("underlying_price")) or q.forward, "quote_utc": quote_time(x.get("timestamp"))}


def deribit_quotes(chain: list[OptionQuote], expiry: dt.datetime, now: dt.datetime):
    """Fetch detailed tickers around the estimated delta strikes, expanding if the estimate is off."""
    qs = [q for q in chain if q.expiry == expiry and q.kind in ("C", "P")]
    ordered = {k: sorted([q for q in qs if q.kind == k], key=lambda q: q.strike) for k in ("P", "C")}
    approx = {q.name: deribit_approx_delta(q, now, None) for q in qs}
    fetched: dict[str, dict | None] = {}
    failures: list[str] = []

    def fetch(names):
        todo = [q for q in qs if q.name in names and q.name not in fetched]

        def one(q):
            try:
                return q.name, deribit_ticker(q), None
            except Exception as e:
                return q.name, None, f"{type(e).__name__}: {e}"

        with ThreadPoolExecutor(max_workers=4) as pool:
            for name, data, err in pool.map(one, todo):
                fetched[name] = data
                if err:
                    failures.append(f"{name}: {err}")

    initial = set()
    for k, side in ordered.items():
        for target in TARGET_DELTAS:
            known = [i for i, q in enumerate(side) if approx[q.name] is not None]
            if not known:
                initial.update(q.name for q in side)
                continue
            i = min(known, key=lambda j: abs(abs(approx[side[j].name]) - target))
            initial.update(q.name for q in side[max(0, i - 1):i + 2])
            # Strikes without a usable mark IV cannot be shortlisted reliably.
            initial.update(q.name for q in side if approx[q.name] is None)
    fetch(initial)

    # If the best actual quote is at a shortlist boundary, look one strike further.
    for _ in range(3):
        more = set()
        actual = [v for v in fetched.values() if v is not None]
        for k, side in ordered.items():
            for target in TARGET_DELTAS:
                best = nearest(actual, k, target)
                if best is None:
                    continue
                i = next(j for j, q in enumerate(side) if q.name == best["name"])
                for j in (i - 1, i + 1):
                    if 0 <= j < len(side) and side[j].name not in fetched:
                        more.add(side[j].name)
        if not more or failures:
            break
        fetch(more)

    actual = [v for v in fetched.values() if v is not None]
    if not actual and failures:
        raise RuntimeError(failures[0])
    warning = f"{len(failures)} Deribit ticker request(s) failed; first: {failures[0]}" if failures else ""
    return actual, warning


def atm_from_summary(chain: list[OptionQuote]) -> float | None:
    fwd = next((q.forward for q in chain if q.forward), None)
    return atm_snapshot(chain, fwd).atm_iv if fwd else None


def collect_wings(coins: list[str], venues: list[str], now: float, main_rows: list[dict]) -> list[dict]:
    now_dt = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    run = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: list[dict] = []

    def err_row(base, exc):
        msg = (str(exc) if isinstance(exc, str) else f"{type(exc).__name__}: {exc}")[:200]
        log(f"{base.get('coin')} {base.get('venue')} {base.get('tenor', '')}: {msg}")
        rows.append(dict(base, error=msg))

    for coin in coins:
        deribit_main = [x for x in main_rows if x.get("coin") == coin and x.get("venue") == "deribit"]
        dvol = next((num(x.get("dvol")) for x in deribit_main if num(x.get("dvol")) is not None), None)
        if dvol is None and not deribit_main and coin in sources.DERIBIT_OPT:
            try:
                dvol = sources.deribit_dvol(coin, now)
            except Exception as e:
                log(f"{coin} DVOL unavailable: {type(e).__name__}: {e}")

        for venue in dict.fromkeys(v for v in venues if v in ("deribit", "derive")):
            base0 = {"run_utc": run, "coin": coin, "venue": venue, "dvol": rnd(dvol, 2),
                     "quote_ccy": (sources.DERIBIT_OPT.get(coin, {}).get("quote", "") if venue == "deribit" else "USDC")}
            try:
                main = {x.get("tenor"): x for x in main_rows
                        if x.get("coin") == coin and x.get("venue") == venue and x.get("tenor") in WING_TENORS}
                chain = []
                if venue == "deribit":
                    chain = sources.deribit_chain(coin)
                    expiries = [q.expiry for q in chain]
                else:
                    expiries = []
                    for c in sources.derive_expiries(coin):
                        try:
                            expiries.append(dt.datetime.strptime(c, "%Y%m%d").replace(hour=8, tzinfo=dt.timezone.utc))
                        except ValueError:
                            pass
                chosen = select_tenors(expiries, now_dt, ["0d", "1d", "7d", "30d"])
                # Match the main CSV's expiry when that tenor was logged there.
                for t, m in main.items():
                    if m.get("expiry_utc"):
                        chosen[t] = dt.datetime.strptime(m["expiry_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
            except Exception as e:
                for t in WING_TENORS:
                    err_row(dict(base0, tenor=t), e)
                continue

            cache = {}
            for t in WING_TENORS:
                e = chosen.get(t)
                base = dict(base0, tenor=t)
                if e is None:
                    err_row(base, "no listed expiry near tenor")
                    continue
                base.update({"expiry_utc": e.strftime("%Y-%m-%dT%H:%MZ"),
                             "hours_to_expiry": rnd((e - now_dt).total_seconds() / 3600, 3)})
                try:
                    # 0d and 1d often share an expiry; reuse the same quotes.
                    if e not in cache:
                        warning = ""
                        if venue == "derive":
                            qs = derive_quotes(coin, e)
                            atm = atm_from_summary([OptionQuote(e, q["strike"], q["kind"], q["mark_iv"], q["bid"],
                                                                q["ask"], q["forward"], q["name"]) for q in qs])
                        else:
                            qs, warning = deribit_quotes(chain, e, now_dt)
                            atm = atm_from_summary([q for q in chain if q.expiry == e])
                        cache[e] = (qs, warning, atm)
                    qs, warning, atm = cache[e]
                    m = main.get(t) or {}
                    if num(m.get("atm_iv")) is not None:
                        atm = num(m.get("atm_iv"))
                    base["atm_iv"] = rnd(atm, 2)
                    group = []
                    for kind, label in (("P", "put"), ("C", "call")):
                        for target in TARGET_DELTAS:
                            q = nearest(qs, kind, target)
                            if q is None:
                                group.append(dict(base, option_type=label, target_delta=target,
                                                  error="no listed option with delta"))
                                continue
                            group.append(dict(base, option_type=label, instrument=q["name"], target_delta=target,
                                              strike=rnd(q["strike"], 4), delta=rnd(q["delta"], 5),
                                              mark_iv=rnd(q["mark_iv"], 2), bid=rnd(q["bid"], 8),
                                              bid_size=rnd(q["bid_size"], 8), ask=rnd(q["ask"], 8),
                                              ask_size=rnd(q["ask_size"], 8), mark=rnd(q["mark"], 8),
                                              index_price=rnd(q["index"], 4),
                                              mark_iv_over_dvol=rnd(ratio(q["mark_iv"], dvol), 4),
                                              quote_utc=q["quote_utc"]))
                    rows.extend(group)
                    if warning:
                        err_row(base, warning)
                except Exception as ex:
                    err_row(base, ex)
    return rows


def print_wings(rows: list[dict]) -> None:
    def f(x, w, d=2):
        if x in ("", None):
            return f"{'n/a':>{w}}"
        return f"{x:>{w}.{d}f}"

    print()
    hdr = (f"{'coin':<5} {'venue':<8} {'tenor':<5} {'type':<4} {'target':>6} {'strike':>9} {'delta':>8} "
           f"{'IV':>7} {'bid':>10} {'bid size':>9} {'ask':>10} {'ask size':>9} {'mark':>10} {'ccy':<5}  error")
    print(hdr)
    print("-" * len(hdr))
    for x in rows:
        print(f"{x.get('coin',''):<5} {x.get('venue',''):<8} {x.get('tenor',''):<5} {x.get('option_type',''):<4} "
              f"{f(x.get('target_delta'), 6)} {f(x.get('strike'), 9, 1)} {f(x.get('delta'), 8, 4)} "
              f"{f(x.get('mark_iv'), 7)} {f(x.get('bid'), 10, 5)} {f(x.get('bid_size'), 9)} "
              f"{f(x.get('ask'), 10, 5)} {f(x.get('ask_size'), 9)} {f(x.get('mark'), 10, 5)} "
              f"{x.get('quote_ccy',''):<5}  {x.get('error', '')}")
