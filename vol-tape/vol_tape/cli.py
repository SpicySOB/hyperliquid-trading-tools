from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import os
import sys
import time

from . import __version__
from .core import atm_snapshot, diff, parse_tenor, ratio, realized_vol, select_tenors, window
from .wings import WING_COLS, collect_wings, default_wings_path, print_wings
from .sources import (DERIBIT_OPT, deribit_chain, deribit_dvol, deribit_index, deribit_perp_hourly,
                      derive_chain, derive_expiries, hl_hourly)

COLS = ["run_utc", "coin", "venue", "index_price", "forward", "tenor", "expiry_utc", "days_to_expiry", "atm_strike",
        "atm_call_iv", "atm_put_iv", "atm_iv", "dvol", "atm_iv_over_dvol",
        "straddle_bid", "straddle_mid", "straddle_ask", "straddle_quote_ccy", "straddle_spread_pct", "straddle_mid_pct_fwd",
        "rv_7d", "rv_30d", "iv_rv_30d", "vrp_30d", "hl_rv_7d", "hl_rv_30d", "error"]


def r(x, n=4):
    return "" if x is None else round(x, n)


def rv_pair(series, now_ms):
    return (realized_vol(window(series, now_ms, 7)), realized_vol(window(series, now_ms, 30)))


def deribit_rows(coin, now, tenors, hl_rv):
    now_dt = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    chain = deribit_chain(coin)
    idx = deribit_index(coin)
    try:
        dvol = deribit_dvol(coin, now)
    except Exception:
        dvol = None
    rv7 = rv30 = None
    try:
        rv7, rv30 = rv_pair(deribit_perp_hourly(coin, now), int(now * 1000))
    except Exception:
        pass
    h7 = h30 = None
    if hl_rv:
        try:
            h7, h30 = rv_pair(hl_hourly(coin, now), int(now * 1000))
        except Exception:
            pass
    chosen = select_tenors([q.expiry for q in chain], now_dt, tenors)
    rows = []
    for t in tenors:
        e = chosen[t]
        base = {"run_utc": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "coin": coin, "venue": "deribit", "tenor": t,
                "index_price": r(idx, 4), "dvol": r(dvol, 2), "rv_7d": r(rv7, 2), "rv_30d": r(rv30, 2),
                "hl_rv_7d": r(h7, 2), "hl_rv_30d": r(h30, 2), "straddle_quote_ccy": DERIBIT_OPT[coin]["quote"]}
        if e is None:
            base["error"] = "no listed expiry near tenor"
            rows.append(base)
            continue
        qs = [q for q in chain if q.expiry == e]
        fwd = next((q.forward for q in qs if q.forward), None) or idx
        s = atm_snapshot(qs, fwd)
        base.update({
            "forward": r(fwd, 4), "expiry_utc": e.strftime("%Y-%m-%dT%H:%MZ"),
            "days_to_expiry": r((e - now_dt).total_seconds() / 86400, 3), "atm_strike": r(s.strike, 4),
            "atm_call_iv": r(s.call_iv, 2), "atm_put_iv": r(s.put_iv, 2), "atm_iv": r(s.atm_iv, 2),
            "atm_iv_over_dvol": r(ratio(s.atm_iv, dvol), 4),
            "straddle_bid": r(s.straddle_bid, 8), "straddle_mid": r(s.straddle_mid, 8), "straddle_ask": r(s.straddle_ask, 8),
            "iv_rv_30d": r(ratio(s.atm_iv, rv30), 4), "vrp_30d": r(diff(s.atm_iv, rv30), 2),
        })
        if s.straddle_bid is not None and s.straddle_ask is not None and s.straddle_mid:
            base["straddle_spread_pct"] = r((s.straddle_ask - s.straddle_bid) / s.straddle_mid * 100, 2)
        if s.straddle_mid is not None and fwd:
            # inverse (BTC/ETH) premiums are in coin; linear SOL_USDC premiums are in USDC
            usd_mid = s.straddle_mid * fwd if DERIBIT_OPT[coin]["quote"] == coin else s.straddle_mid
            base["straddle_mid_pct_fwd"] = r(usd_mid / fwd * 100, 3)
        rows.append(base)
    return rows


def derive_rows(coin, now, tenors):
    now_dt = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    codes = derive_expiries(coin)
    exps = {}
    for c in codes:
        try:
            exps[dt.datetime.strptime(c, "%Y%m%d").replace(hour=8, tzinfo=dt.timezone.utc)] = c
        except ValueError:
            pass
    chosen = select_tenors(list(exps), now_dt, tenors)
    rows = []
    for t in tenors:
        e = chosen[t]
        base = {"run_utc": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "coin": coin, "venue": "derive", "tenor": t,
                "straddle_quote_ccy": "USDC"}
        if e is None:
            base["error"] = "no listed expiry near tenor"
            rows.append(base)
            continue
        qs = derive_chain(coin, exps[e])
        fwd = next((q.forward for q in qs if q.forward), None)
        if not fwd:
            base["error"] = "no forward"
            rows.append(base)
            continue
        s = atm_snapshot(qs, fwd)
        base.update({
            "index_price": r(fwd, 4), "forward": r(fwd, 4), "expiry_utc": e.strftime("%Y-%m-%dT%H:%MZ"),
            "days_to_expiry": r((e - now_dt).total_seconds() / 86400, 3), "atm_strike": r(s.strike, 4),
            "atm_call_iv": r(s.call_iv, 2), "atm_put_iv": r(s.put_iv, 2), "atm_iv": r(s.atm_iv, 2),
            "straddle_bid": r(s.straddle_bid, 8), "straddle_mid": r(s.straddle_mid, 8), "straddle_ask": r(s.straddle_ask, 8),
        })
        if s.straddle_bid is not None and s.straddle_ask is not None and s.straddle_mid:
            base["straddle_spread_pct"] = r((s.straddle_ask - s.straddle_bid) / s.straddle_mid * 100, 2)
            base["straddle_mid_pct_fwd"] = r(s.straddle_mid / fwd * 100, 3)
        rows.append(base)
    return rows


def append_csv(path: str, rows: list[dict], cols: list[str] | None = None) -> None:
    cols = COLS if cols is None else cols
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "a+", newline="") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0, os.SEEK_END)
        new = fh.tell() == 0
        if not new:
            fh.seek(0)
            header = fh.readline().strip().split(",")
            fh.seek(0, os.SEEK_END)
            if header != cols:
                raise SystemExit(f"{path} has a different header; use a new --out file")
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)
        fh.flush()
        fcntl.flock(fh, fcntl.LOCK_UN)


def fmt(x, w=8, d=2):
    if x in ("", None):
        return f"{'n/a':>{w}}"
    if isinstance(x, str):
        return f"{x:>{w}}"
    return f"{x:>{w}.{d}f}"


def print_table(rows):
    hdr = (f"{'coin':<5} {'venue':<8} {'tenor':<5} {'expiry_utc':<17} {'dte':>6} {'ATM K':>9} {'ATM IV':>7} {'DVOL':>6} "
           f"{'IV/DVOL':>7} {'strad bid':>10} {'strad mid':>10} {'strad ask':>10} {'RV7':>6} {'RV30':>6} {'IV/RV':>6} {'VRP':>6} "
           f"{'HL RV30':>7}  error")
    print(hdr)
    print("-" * len(hdr))
    for x in rows:
        print(f"{x.get('coin',''):<5} {x.get('venue',''):<8} {x.get('tenor',''):<5} {x.get('expiry_utc',''):<17} "
              f"{fmt(x.get('days_to_expiry'), 6, 2)} {fmt(x.get('atm_strike'), 9, 1)} {fmt(x.get('atm_iv'), 7)} {fmt(x.get('dvol'), 6)} "
              f"{fmt(x.get('atm_iv_over_dvol'), 7, 3)} {fmt(x.get('straddle_bid'), 10, 5)} {fmt(x.get('straddle_mid'), 10, 5)} "
              f"{fmt(x.get('straddle_ask'), 10, 5)} {fmt(x.get('rv_7d'), 6, 1)} {fmt(x.get('rv_30d'), 6, 1)} "
              f"{fmt(x.get('iv_rv_30d'), 6, 3)} {fmt(x.get('vrp_30d'), 6, 1)} {fmt(x.get('hl_rv_30d'), 7, 1)}  {x.get('error', '')}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vol-tape", description="Log Deribit ATM IV, DVOL, ATM straddle bid/mid/ask, "
                                 "realized vol, IV/RV and VRP to CSV (cron-friendly, public APIs, no keys).")
    ap.add_argument("--coins", default="BTC,ETH,SOL")
    ap.add_argument("--tenors", default="1d,7d,30d", help="comma list like 1d,7d,30d; 0d = nearest expiry at least 30 minutes away (--wings adds 0d)")
    ap.add_argument("--venues", default="deribit", help="deribit[,derive]")
    ap.add_argument("--hl-rv", action="store_true", help="also log Hyperliquid realized vol (7d, 30d)")
    ap.add_argument("--out", default="vol_tape.csv")
    ap.add_argument("--wings", action="store_true",
                    help="also log 0d, 1d and 7d puts and calls at 0.05, 0.10, 0.15, 0.20 and 0.30 delta to a separate CSV")
    ap.add_argument("--wings-out", default=None,
                    help="wings CSV path (default: --out with _wings before .csv, e.g. vol_tape_wings.csv)")
    ap.add_argument("--dry-run", action="store_true", help="print rows, do not write CSV")
    ap.add_argument("--version", action="version", version=f"vol-tape {__version__}")
    a = ap.parse_args(argv)

    if a.wings_out and not a.wings:
        ap.error("--wings-out requires --wings")
    wings_path = (a.wings_out or default_wings_path(a.out)) if a.wings else None
    if wings_path and os.path.realpath(wings_path) == os.path.realpath(a.out):
        ap.error("--wings-out must differ from --out")

    coins = [c.strip().upper() for c in a.coins.split(",") if c.strip()]
    tenors = [t.strip().lower() for t in a.tenors.split(",") if t.strip()]
    for t in tenors:
        parse_tenor(t)
    if a.wings and "0d" not in tenors:
        tenors.insert(0, "0d")
    venues = [v.strip().lower() for v in a.venues.split(",") if v.strip()]
    now = time.time()
    rows = []
    for coin in coins:
        if "deribit" in venues:
            try:
                if coin not in DERIBIT_OPT:
                    raise ValueError(f"unsupported coin {coin} (BTC, ETH, SOL)")
                rows += deribit_rows(coin, now, tenors, a.hl_rv)
            except Exception as e:
                rows.append({"run_utc": dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "coin": coin, "venue": "deribit", "error": f"{type(e).__name__}: {e}"[:200]})
        if "derive" in venues:
            try:
                rows += derive_rows(coin, now, tenors)
            except Exception as e:
                rows.append({"run_utc": dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "coin": coin, "venue": "derive", "error": f"{type(e).__name__}: {e}"[:200]})
    print(f"vol-tape {__version__} | {dt.datetime.fromtimestamp(now, dt.timezone.utc):%Y-%m-%d %H:%M} UTC")
    print_table(rows)
    if not a.dry_run:
        append_csv(a.out, rows)
        print(f"appended {len(rows)} rows to {a.out}", file=sys.stderr)
    if a.wings:
        try:
            wings = collect_wings(coins, venues, now, rows)
            print_wings(wings)
            if not a.dry_run and wings:
                append_csv(wings_path, wings, WING_COLS)
                print(f"appended {len(wings)} rows to {wings_path}", file=sys.stderr)
        except (Exception, SystemExit) as e:
            print(f"vol-tape wings: {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
