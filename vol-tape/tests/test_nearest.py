import datetime as dt
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vol_tape import cli, sources, wings  # noqa: E402
from vol_tape.core import OptionQuote, select_tenors  # noqa: E402

UTC = dt.timezone.utc


def expiry(day):
    return dt.datetime(2026, 12, day, 8, tzinfo=UTC)


E1, E2, E3 = expiry(29), expiry(30), expiry(31)
E7 = dt.datetime(2027, 1, 6, 8, tzinfo=UTC)


@pytest.mark.parametrize("minutes,expected", [
    (-10, E2), (0, E2), (29, E2), (30, E1), (60, E1), (600, E1), (1440, E1),
])
def test_nearest_expiry_minimum_30_minutes(minutes, expected):
    now = E1 - dt.timedelta(minutes=minutes)
    assert select_tenors([E3, E2, E1], now, ["0d"])["0d"] == expected


def test_zero_day_does_not_change_other_tenors():
    assert select_tenors([], E1, ["0d"]) == {"0d": None}
    for hours in (1, 10, 18, 24):
        now = E1 - dt.timedelta(hours=hours)
        before = select_tenors([E1, E2, E3, E7], now, ["1d", "7d", "30d"])
        after = select_tenors([E1, E2, E3, E7], now, ["0d", "1d", "7d", "30d"])
        assert {k: v for k, v in after.items() if k != "0d"} == before
    now = E1 - dt.timedelta(hours=18)
    assert select_tenors([E1, E2], now, ["0d", "1d"]) == {"0d": E1, "1d": E1}


def test_cli_logs_nearest_atm_and_wings(monkeypatch, tmp_path):
    import csv

    now = E1 - dt.timedelta(hours=10)
    exps = [E1, E2, E3, E7]

    def chain(e):
        return [
            OptionQuote(e, 100, "C", 50, 2, 3, 100, f"call-{e:%Y%m%d}"),
            OptionQuote(e, 100, "P", 52, 2, 3, 100, f"put-{e:%Y%m%d}"),
        ]

    def quotes(e):
        return [
            {"name": f"{k}-{e:%Y%m%d}", "strike": 100, "kind": k, "delta": 0.1 if k == "C" else -0.1,
             "mark_iv": 50, "bid": 2, "bid_size": 1, "ask": 3, "ask_size": 1, "mark": 2.5,
             "index": 100, "forward": 100, "quote_utc": ""}
            for k in ("P", "C")
        ]

    monkeypatch.setattr(cli.time, "time", lambda: now.timestamp())
    monkeypatch.setattr(cli, "deribit_chain", lambda coin: [q for e in exps for q in chain(e)])
    monkeypatch.setattr(cli, "deribit_index", lambda coin: 100)
    monkeypatch.setattr(cli, "deribit_dvol", lambda coin, now: 60)
    monkeypatch.setattr(cli, "deribit_perp_hourly", lambda coin, now: [])
    monkeypatch.setattr(cli, "derive_expiries", lambda coin: [e.strftime("%Y%m%d") for e in exps])
    monkeypatch.setattr(cli, "derive_chain",
                        lambda coin, c: chain(next(e for e in exps if e.strftime("%Y%m%d") == c)))
    monkeypatch.setattr(sources, "deribit_chain", cli.deribit_chain)
    monkeypatch.setattr(sources, "derive_expiries", cli.derive_expiries)
    monkeypatch.setattr(wings, "derive_quotes", lambda coin, e: quotes(e))
    monkeypatch.setattr(wings, "deribit_quotes", lambda ch, e, now: (quotes(e), ""))

    def run(name, extra):
        out = tmp_path / f"{name}.csv"
        assert cli.main(["--coins", "BTC", "--venues", "deribit,derive", "--out", str(out)] + extra) == 0
        with open(out, newline="") as f:
            main = list(csv.DictReader(f))
        wing = []
        wp = tmp_path / f"{name}_wings.csv"
        if wp.exists():
            with open(wp, newline="") as f:
                wing = list(csv.DictReader(f))
        return main, wing

    plain, _ = run("plain", [])
    assert {r["tenor"] for r in plain} == {"1d", "7d", "30d"}

    main, wing = run("wings", ["--wings"])
    for rows in (main, wing):
        zero = [r for r in rows if r["tenor"] == "0d"]
        assert {r["venue"] for r in zero} == {"deribit", "derive"}
        assert {r["expiry_utc"] for r in zero} == {"2026-12-29T08:00Z"}
        assert all(float(r["atm_iv"]) == 51 for r in zero)
        assert {r["expiry_utc"] for r in rows if r["tenor"] == "1d"} == {"2026-12-30T08:00Z"}
    assert len([r for r in main if r["tenor"] == "0d"]) == 2
    assert len([r for r in wing if r["tenor"] == "0d"]) == 20
    assert all(float(r["hours_to_expiry"]) == 10 for r in wing if r["tenor"] == "0d")

    explicit, _ = run("explicit", ["--tenors", "0d,1d", "--wings"])
    assert [(r["tenor"]) for r in explicit] == ["0d", "1d", "0d", "1d"]
    without_wings, _ = run("only", ["--tenors", "0d"])
    assert [r["tenor"] for r in without_wings] == ["0d", "0d"]
