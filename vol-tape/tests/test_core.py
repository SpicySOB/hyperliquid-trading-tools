import datetime as dt
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vol_tape import cli  # noqa: E402
from vol_tape.core import (OptionQuote, atm_snapshot, atm_strike, diff, parse_deribit_expiry, parse_tenor,  # noqa: E402
                           ratio, realized_vol, select_tenors, window)

UTC = dt.timezone.utc


def exp(y, m, d):
    return dt.datetime(y, m, d, 8, tzinfo=UTC)


def test_parse_expiry_and_tenor():
    assert parse_deribit_expiry("26DEC26") == exp(2026, 12, 26)
    assert parse_deribit_expiry("4DEC26") == exp(2026, 12, 4)
    assert parse_tenor("7d") == 7
    assert parse_tenor("3d") == 3
    with pytest.raises(ValueError):
        parse_tenor("1w")


def test_tenor_selection_nearest_and_no_duplicates():
    now = dt.datetime(2026, 12, 4, 3, tzinfo=UTC)
    exps = [exp(2026, 12, 4), exp(2026, 12, 5), exp(2026, 12, 6), exp(2026, 12, 11), exp(2026, 12, 25), exp(2027, 1, 29)]
    sel = select_tenors(exps, now, ["1d", "7d", "30d"])
    assert sel["1d"] == exp(2026, 12, 5)     # Dec 4 08:00 is 5h away -> closer to 0 than 1d
    assert sel["7d"] == exp(2026, 12, 11)
    assert sel["30d"] == exp(2026, 12, 25)   # 21d is closer in log-time to 30 than 56d
    assert len({e for e in sel.values() if e}) == 3


def test_tenor_tolerance_leaves_blank():
    now = dt.datetime(2026, 12, 4, 3, tzinfo=UTC)
    sel = select_tenors([exp(2026, 12, 5)], now, ["1d", "30d"])
    assert sel["1d"] == exp(2026, 12, 5)
    assert sel["30d"] is None


def chain(e, fwd=100.0):
    return [
        OptionQuote(e, 90, "C", 50, 11.0, 11.5, fwd), OptionQuote(e, 90, "P", 52, 1.0, 1.2, fwd),
        OptionQuote(e, 100, "C", 40, 2.0, 2.2, fwd), OptionQuote(e, 100, "P", 42, 1.9, 2.1, fwd),
        OptionQuote(e, 110, "C", 45, 0.5, 0.6, fwd), OptionQuote(e, 110, "P", 47, 10.0, 10.4, fwd),
    ]


def test_atm_and_straddle():
    e = exp(2026, 12, 11)
    qs = chain(e)
    assert atm_strike(qs, 101.0) == 100
    s = atm_snapshot(qs, 101.0)
    assert s.atm_iv == pytest.approx(41.0)
    assert s.straddle_bid == pytest.approx(3.9)
    assert s.straddle_ask == pytest.approx(4.3)
    assert s.straddle_mid == pytest.approx(4.1)


def test_straddle_blank_if_one_side_missing():
    e = exp(2026, 12, 11)
    qs = chain(e)
    qs[2].bid = None  # ATM call has no bid
    s = atm_snapshot(qs, 100.0)
    assert s.straddle_bid is None
    assert s.straddle_ask == pytest.approx(4.3)


def test_realized_vol_annualization():
    # alternating +/-1% hourly log returns
    closes = [100.0]
    for i in range(720):
        closes.append(closes[-1] * math.exp(0.01 if i % 2 == 0 else -0.01))
    rv = realized_vol(closes, 1.0)
    assert rv == pytest.approx(0.01 * math.sqrt(8760) * 100, rel=0.01)
    assert realized_vol([100, 101]) is None


def test_window_and_ratios():
    now_ms = 1_000_000_000_000
    series = [(now_ms - d * 86400_000, float(d)) for d in range(40, -1, -1)]
    assert len(window(series, now_ms, 7)) == 8
    assert ratio(40, 20) == 2
    assert ratio(40, 0) is None
    assert diff(40, 55) == -15


def test_csv_header_stable_append_and_lock(tmp_path):
    p = tmp_path / "t.csv"
    row = {"run_utc": "2026-12-04T00:00:00Z", "coin": "BTC", "venue": "deribit", "tenor": "1d"}
    cli.append_csv(str(p), [row])
    cli.append_csv(str(p), [row, row])
    lines = p.read_text().strip().splitlines()
    assert lines[0].split(",") == cli.COLS
    assert len(lines) == 4
    assert sum(1 for l in lines if l.startswith("run_utc")) == 1


def test_csv_refuses_foreign_header(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(SystemExit):
        cli.append_csv(str(p), [{}])


def test_excluded_internal_columns_absent():
    banned = ["pnl_sell", "entry_hour", "weekday", "delivery_price", "next08", "gt24h", "bucket"]
    for b in banned:
        assert not any(b in c for c in cli.COLS)
