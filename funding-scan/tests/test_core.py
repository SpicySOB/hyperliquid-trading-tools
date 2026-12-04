import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from funding_scan.model import (Book, Quote, annualize, book_metrics, breakeven_days, candidate_pairs,  # noqa: E402
                                net_apr, round_trip_cost_bps, vwap)
from funding_scan.scan import build_rows, price_check, set_unit_prices, variational_quote_metrics  # noqa: E402
from funding_scan.symbols import split_multiplier  # noqa: E402
from funding_scan.telegram import telegram_configured  # noqa: E402


def test_annualize_intervals():
    assert annualize(0.0001, 8) == pytest.approx(0.1095)
    assert annualize(0.0000125, 1) == pytest.approx(0.1095)
    assert annualize(0.00005, 4) == pytest.approx(0.1095)
    with pytest.raises(ValueError):
        annualize(0.0001, 0)


def test_txflow_percent_units():
    # TxFlow nodeCtx.funding is percent per hour: 0.00094636 %/h
    assert annualize(0.00094636 / 100, 1) == pytest.approx(0.0829, abs=1e-4)


@pytest.mark.parametrize("sym,base,mult", [
    ("BTC", "BTC", 1), ("BTCUSDT", "BTC", 1), ("BTC-USD-PERP", "BTC", 1), ("BTC/USDC", "BTC", 1),
    ("1000PEPE", "PEPE", 1000), ("kPEPE", "PEPE", 1000), ("PEPE1000", "PEPE", 1000), ("kBOME-USD", "BOME", 1000),
    ("xyz:GOLD", "GOLD", 1), ("XAU", "GOLD", 1), ("BZ", "BRENTOIL", 1), ("1MBABYDOGE", "BABYDOGE", 1_000_000),
    ("KAVA", "KAVA", 1), ("KBONK", "KBONK", 1),
])
def test_symbol_normalization(sym, base, mult):
    assert split_multiplier(sym) == (base, float(mult))


def test_vwap_and_book_metrics():
    book = Book(bids=[(99.0, 100), (98.0, 100)], asks=[(101.0, 100), (102.0, 100)])
    assert vwap(book.asks, 101 * 50) == pytest.approx(101.0)
    m = book_metrics(book, 5000)
    assert m["spread_bps"] == pytest.approx(200.0)
    assert m["slip_bps"] == pytest.approx(100.0)  # half of the 200 bps round-trip gap
    assert not m["thin"]
    thin = book_metrics(Book(bids=[(99, 0.001)], asks=[(101, 0.001)]), 1_000_000)
    assert thin["thin"] and thin["slip_bps"] is None


def test_costs_breakeven_net():
    rt = round_trip_cost_bps(4.5, 5.0, 1.0, 2.0, 3.0)
    assert rt == pytest.approx(2 * 5.5 + 2 * 7.0 + 3.0)
    # gross 36.5% APR => 10 bps/day; cost 73 bps => 7.3 days
    assert breakeven_days(73, 0.365) == pytest.approx(7.3)
    assert breakeven_days(10, 0) is None
    assert net_apr(0.365, 73, 30) == pytest.approx(0.365 - 0.0073 * 365 / 30)


def q(venue, asset, apr, px=100.0, mult=1.0):
    return Quote(venue=venue, asset=asset, symbol=asset, funding_apr=apr, interval_h=1, mark=px, multiplier=mult)


def test_pair_selection_short_is_higher():
    g = {"BTC": [q("a", "BTC", 0.05), q("b", "BTC", 0.20), q("c", "BTC", -0.10), q("d", "BTC", None)]}
    best = candidate_pairs(g)
    assert len(best) == 1
    s, l = best[0]
    assert (s.venue, l.venue) == ("b", "c")
    allp = candidate_pairs(g, all_pairs=True)
    assert len(allp) == 3  # C(3,2)
    assert all(s.funding_apr > l.funding_apr for s, l in allp)


def test_price_check_collisions_and_multipliers():
    a = q("hyperliquid", "PEPE", 0.1, px=0.0033, mult=1000)
    b = q("dydx", "PEPE", 0.1, px=0.0000033, mult=1)
    set_unit_prices([a, b])
    assert price_check(a, b)[0] == "ok"  # declared multiplier normalizes
    purr_hl = q("hyperliquid", "PURR", 0.1, px=0.0726)
    purr_ext = q("extended", "PURR", 0.1, px=7.55)  # ratio ~104: not a clean 10^k
    set_unit_prices([purr_hl, purr_ext])
    assert price_check(purr_hl, purr_ext)[0] == "mismatch"
    x = q("v1", "X", 0.1, px=1.0)
    y = q("v2", "X", 0.1, px=1000.0)
    set_unit_prices([x, y])
    st, scale = price_check(x, y)
    assert st == "multiplier" and scale == pytest.approx(0.001)
    z = q("v3", "X", 0.1, px=None)
    assert price_check(x, z)[0] == "unknown"


def test_variational_tier_interpolation():
    qq = q("variational", "IOTA", 0.1)
    qq.quotes = {"size_1k": {"bid": "0.03037", "ask": "0.03057"}, "size_100k": {"bid": "0.02566", "ask": "0.04215"}}
    small = variational_quote_metrics(qq, 1000)["slip_bps"]
    big = variational_quote_metrics(qq, 100000)["slip_bps"]
    mid = variational_quote_metrics(qq, 10000)["slip_bps"]
    assert small < mid < big
    assert small == pytest.approx((0.03057 - 0.03037) / (0.03057 + 0.03037) * 1e4)


def test_telegram_skipped_without_env(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert telegram_configured() is False


def test_one_failing_venue_does_not_abort(monkeypatch):
    from funding_scan import scan
    from funding_scan.venues import base

    class Good(base.Venue):
        name = "good"
        def snapshot(self):
            return [q("good", "BTC", 0.1), q("good", "ETH", 0.1)]

    class Bad(base.Venue):
        name = "bad"
        def snapshot(self):
            raise RuntimeError("HTTP 403")

    monkeypatch.setitem(scan.VENUES, "good", lambda t: Good(t))
    monkeypatch.setitem(scan.VENUES, "bad", lambda t: Bad(t))
    quotes, status, _ = scan.collect(["good", "bad"])
    assert len(quotes) == 2
    st = {s.venue: s for s in status}
    assert st["good"].ok and not st["bad"].ok and "403" in st["bad"].note


def test_extreme_flag_on_last_interval_spike():
    # Binance APEUSDT 2026-12-04 00:00 UTC: -0.771492% / 8h => about -845% APR.
    # That is a real last-interval print, not a unit bug; it should be flagged, not dropped.
    short = q("hyperliquid", "APE", 0.109)
    long = q("binance", "APE", -7.116)
    rows = build_rows([(short, long)], {}, {"hyperliquid": {"taker": 4.5}, "binance": {"taker": 5.0}}, "taker", 30)
    assert "extreme" in rows[0].flags
    assert rows[0].gross_apr == pytest.approx(7.225)
    normal = build_rows([(q("a", "BTC", 0.11), q("b", "BTC", -0.12))], {}, {}, "taker", 30)
    assert "extreme" not in normal[0].flags
    disabled = build_rows([(short, long)], {}, {}, "taker", 30, extreme_apr=0)
    assert "extreme" not in disabled[0].flags
