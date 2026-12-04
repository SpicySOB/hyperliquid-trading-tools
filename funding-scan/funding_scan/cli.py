from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys

from . import __version__
from .model import candidate_pairs
from .scan import (CSV_COLS, build_rows, collect, dedupe_venue_assets, fetch_books, format_status, price_check,
                   set_unit_prices,
                   format_table, group_by_asset, load_fees, row_dict, bps, pct, usd)
from .telegram import send_telegram, telegram_configured
from .venues import DEFAULT_VENUES


def parse_set(s: str | None) -> set[str]:
    return {x.strip().upper() for x in (s or "").split(",") if x.strip()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="funding-scan",
        description="Cross-venue perpetual funding-rate scanner (read-only, public APIs, no keys).")
    ap.add_argument("--venues", default=",".join(DEFAULT_VENUES), help="comma list; default all: " + ",".join(DEFAULT_VENUES))
    ap.add_argument("--assets", default="", help="only these base assets, e.g. BTC,ETH,SOL")
    ap.add_argument("--exclude", default="", help="skip these base assets")
    ap.add_argument("--notional", type=float, default=10_000, help="USD per leg for slippage (default 10000)")
    ap.add_argument("--hold-days", type=float, default=30, help="holding period used to amortize round-trip cost into net APR")
    ap.add_argument("--exec", choices=["taker", "maker"], default="taker", help="fee schedule used for both legs")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--min-oi", type=float, default=0,
                    help="minimum liquidity in USD on BOTH legs: open interest, or 24h volume where the venue has no public OI")
    ap.add_argument("--strict-oi", action="store_true", help="drop pairs where either leg's liquidity is unknown")
    ap.add_argument("--sort", choices=["net", "gross"], default="net", help="rank rows by net APR (default) or gross funding gap")
    ap.add_argument("--all-pairs", action="store_true", help="show every venue pair per asset, not just the best")
    ap.add_argument("--depth-pairs", type=int, default=60, help="max candidate pairs for which order books are fetched")
    ap.add_argument("--fees", default=None, help="path to a fees JSON (bps) overriding the bundled config")
    ap.add_argument("--csv", default=None, help="write all rows to CSV")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    ap.add_argument("--log", default=None, help="append a timestamped snapshot of all rows to this CSV")
    ap.add_argument("--snapshot", action="store_true", help="also print a per-venue fee and depth snapshot")
    ap.add_argument("--telegram", action="store_true", help="send the top table to Telegram (needs TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)")
    ap.add_argument("--price-tol", type=float, default=0.05,
                    help="drop pairs whose unit prices differ by more than this fraction (ticker collisions), default 0.05")
    ap.add_argument("--keep-mismatch", action="store_true", help="keep price-mismatched pairs (flagged px_mismatch)")
    ap.add_argument("--extreme-apr", type=float, default=1.0,
                    help="flag rows where either leg's |APR| is at least this (default 1.0 = 100%); 0 disables")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--version", action="version", version=f"funding-scan {__version__}")
    a = ap.parse_args(argv)

    venues = [v.strip() for v in a.venues.split(",") if v.strip()]
    bad = [v for v in venues if v not in DEFAULT_VENUES]
    if bad:
        ap.error(f"unknown venue(s): {','.join(bad)}; choose from {','.join(DEFAULT_VENUES)}")

    now = dt.datetime.now(dt.timezone.utc)
    quotes, status, clients = collect(venues, a.timeout)
    quotes = dedupe_venue_assets(quotes)
    set_unit_prices(quotes)
    grouped = group_by_asset(quotes, parse_set(a.assets) or None, parse_set(a.exclude))
    pairs = candidate_pairs(grouped, all_pairs=a.all_pairs)
    dropped = 0
    if not a.keep_mismatch:
        keep = []
        for p in pairs:
            st, _ = price_check(p[0], p[1], a.price_tol)
            if st == "mismatch":
                dropped += 1
            else:
                keep.append(p)
        pairs = keep
    if a.min_oi > 0 or a.strict_oi:
        pairs = [p for p in pairs if all(_liq_ok(q, a.min_oi, a.strict_oi) for q in p)]
    pairs.sort(key=lambda p: -(p[0].funding_apr - p[1].funding_apr))
    pairs = pairs[: a.depth_pairs]
    books = fetch_books(pairs, clients, a.notional)
    fees = load_fees(a.fees)
    rows = build_rows(pairs, books, fees, a.exec, a.hold_days, extreme_apr=a.extreme_apr)

    if a.min_oi > 0 or a.strict_oi:
        rows = [r for r in rows if all(_liq_ok(q, a.min_oi, a.strict_oi) for q in (r.short, r.long))]
    if a.sort == "gross":
        rows.sort(key=lambda r: -r.gross_apr)

    header = f"funding-scan {__version__} | {now:%Y-%m-%d %H:%M} UTC | assets on 2+ venues: {len(grouped)} | price-mismatch pairs dropped: {dropped}"
    table = format_table(rows, a.top, a.notional, a.hold_days, a.exec)
    snap = snapshot_table(quotes, books, fees, a) if a.snapshot else ""
    if a.json:
        print(json.dumps({"run_utc": now.isoformat(), "venues": [s.__dict__ for s in status],
                          "rows": [row_dict(r) for r in rows]}, indent=1, default=str))
    else:
        print(header)
        print(format_status(status))
        print(table)
        if snap:
            print()
            print(snap)

    if a.csv:
        write_csv(a.csv, rows, None)
        print(f"wrote {a.csv}", file=sys.stderr)
    if a.log:
        write_csv(a.log, rows, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        print(f"appended {a.log}", file=sys.stderr)
    if a.telegram:
        if not telegram_configured():
            print("telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set; nothing sent", file=sys.stderr)
        else:
            ok = send_telegram(header + "\n" + table)
            print("telegram: sent" if ok else "telegram: send failed", file=sys.stderr)
    return 0 if any(s.ok for s in status) else 2


def liquidity(q) -> float | None:
    return q.oi_usd if q.oi_usd is not None else q.vol24_usd


def _liq_ok(q, min_oi: float, strict: bool) -> bool:
    lq = liquidity(q)
    if lq is None:
        return not strict
    return lq >= min_oi


def write_csv(path: str, rows, run_utc: str | None):
    exists = os.path.exists(path) and os.path.getsize(path) > 0
    cols = (["run_utc"] if run_utc else []) + CSV_COLS
    with open(path, "a" if run_utc else "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        if not (run_utc and exists):
            w.writeheader()
        for r in rows:
            d = row_dict(r)
            if run_utc:
                d["run_utc"] = run_utc
            w.writerow(d)


def snapshot_table(quotes, books, fees, a) -> str:
    """Fee and depth snapshot for the assets that appear in fetched books."""
    lines = ["fee & depth snapshot (fees = base tier from config, bps; spread/slip from live books)"]
    hdr = f"{'venue':<12} {'asset':<9} {'maker':>6} {'taker':>6} {'spread':>7} {'slip@page':>9} {'OI':>8}"
    lines += [hdr, "-" * len(hdr)]
    seen = set()
    for (venue, sym), m in sorted(books.items()):
        q = next((x for x in quotes if x.venue == venue and x.symbol == sym), None)
        if not q or (venue, q.asset) in seen:
            continue
        seen.add((venue, q.asset))
        f = fees.get(venue, {})
        lines.append(f"{venue + ('*' if q.source != 'direct' else ''):<12} {q.asset:<9} {bps(f.get('maker'))} {bps(f.get('taker'))} "
                     f"{bps(m.get('spread_bps'), 7)} {bps(m.get('slip_bps'), 9)} {usd(q.oi_usd, 8)}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
