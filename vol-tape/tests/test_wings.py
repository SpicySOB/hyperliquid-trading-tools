import csv
import datetime as dt
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vol_tape import cli, sources, wings  # noqa: E402
from vol_tape.core import OptionQuote  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 4, 8, tzinfo=UTC)
EXPIRIES = {1: dt.datetime(2026, 12, 5, 8, tzinfo=UTC), 7: dt.datetime(2026, 12, 11, 8, tzinfo=UTC)}
DELTAS = [0.04, 0.11, 0.15, 0.21, 0.32]


@pytest.fixture
def market(monkeypatch):
    state = {"fail": set(), "calls": []}
    chain = []
    tickers = {}
    for days, e in EXPIRIES.items():
        tickers[e.strftime("%Y%m%d")] = {}
        for kind in ("P", "C"):
            pairs = list(DELTAS) + [0.5]
            for i, d in enumerate(pairs):
                k = (95000 + i * 1000) if kind == "P" else (105000 - i * 1000)
                dn = f"BTC-{e.day}DEC{e:%y}-{k}-{kind}"
                vn = f"BTC-{e:%Y%m%d}-{k}-{kind}"
                delta = -d if kind == "P" else d
                chain.append(OptionQuote(e, k, kind, 50.0, 0.001, 0.002, 100000, dn))
                tickers[e.strftime("%Y%m%d")][vn] = {
                    "t": int(NOW.timestamp() * 1000), "b": "10", "B": "0.2", "a": "12", "A": "0.3",
                    "I": "99900", "option_pricing": {"d": str(delta), "i": "0.6", "m": "11", "f": "100000"}}
                tickers[dn] = {"timestamp": int(NOW.timestamp() * 1000), "greeks": {"delta": delta},
                               "mark_iv": 55, "best_bid_price": None, "best_bid_amount": 0,
                               "best_ask_price": 0.002, "best_ask_amount": 3, "mark_price": 0.0015,
                               "index_price": 99900, "underlying_price": 100000}

    def request(url, body=None, **kwargs):
        state["calls"].append(url)
        if url.startswith(sources.DERIVE):
            if body["expiry_date"] in state["fail"]:
                raise RuntimeError("TimeoutError: timed out")
            return {"result": {"tickers": tickers[body["expiry_date"]]}}
        name = url.split("instrument_name=")[1]
        if "deribit" in state["fail"] or name in state["fail"]:
            raise RuntimeError("TimeoutError: timed out")
        return {"result": tickers[name]}

    monkeypatch.setattr(wings, "request_json", request)
    monkeypatch.setattr(sources, "deribit_chain", lambda coin: chain)
    monkeypatch.setattr(sources, "derive_expiries", lambda coin: [e.strftime("%Y%m%d") for e in EXPIRIES.values()])
    monkeypatch.setattr(sources, "deribit_dvol", lambda coin, now: 50.0)
    monkeypatch.setattr(cli.time, "time", lambda: NOW.timestamp())

    def main_rows(venue):
        def fn(*args):
            return [{"run_utc": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "coin": "BTC", "venue": venue, "tenor": t,
                     "expiry_utc": EXPIRIES[d].strftime("%Y-%m-%dT%H:%MZ"), "atm_iv": 48.0,
                     **({"dvol": 40.0} if venue == "deribit" else {})} for t, d in (("1d", 1), ("7d", 7))]
        return fn

    monkeypatch.setattr(cli, "deribit_rows", main_rows("deribit"))
    monkeypatch.setattr(cli, "derive_rows", main_rows("derive"))
    return state


def read(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


ARGS = ["--coins", "BTC", "--venues", "deribit,derive"]


def test_default_run_does_not_log_wings(market, tmp_path):
    out = tmp_path / "vol_tape.csv"
    assert cli.main(ARGS + ["--out", str(out)]) == 0
    assert not market["calls"]
    assert [p.name for p in tmp_path.iterdir()] == ["vol_tape.csv"]
    assert out.read_text().splitlines()[0].split(",") == cli.COLS


def test_wings_write_separate_csv_and_append(market, tmp_path):
    out = tmp_path / "vol_tape.csv"
    wing = tmp_path / "vol_tape_wings.csv"
    for _ in range(2):
        assert cli.main(ARGS + ["--wings", "--out", str(out)]) == 0
    assert out.read_text().splitlines()[0].split(",") == cli.COLS
    assert wing.read_text().splitlines()[0].split(",") == wings.WING_COLS
    rows = read(wing)
    assert len(rows) == 120
    assert not any(r.get("error") for r in rows)
    assert wing.read_text().count("run_utc,") == 1

    p = next(r for r in rows if r["venue"] == "derive" and r["tenor"] == "1d"
             and r["option_type"] == "put" and r["target_delta"] == "0.05")
    assert float(p["strike"]) == 95000
    assert float(p["delta"]) == -0.04
    assert (float(p["mark_iv"]), float(p["bid"]), float(p["bid_size"])) == (60, 10, 0.2)
    assert (float(p["ask"]), float(p["ask_size"]), float(p["mark"])) == (12, 0.3, 11)
    assert float(p["index_price"]) == 99900
    assert float(p["hours_to_expiry"]) == 24
    assert p["expiry_utc"] == "2026-12-05T08:00Z"
    assert float(p["atm_iv"]) == 48 and float(p["dvol"]) == 40
    assert p["quote_ccy"] == "USDC"

    d = next(r for r in rows if r["venue"] == "deribit" and r["tenor"] == "7d"
             and r["option_type"] == "call" and float(r["target_delta"]) == 0.30)
    assert float(d["delta"]) == 0.32
    assert d["bid"] == "" and float(d["bid_size"]) == 0
    assert float(d["ask"]) == 0.002 and d["quote_ccy"] == "BTC"
    assert float(d["hours_to_expiry"]) == 168


def test_derive_only_fetches_dvol_and_dry_run_writes_nothing(market, tmp_path, capsys):
    out = tmp_path / "vol_tape.csv"
    assert cli.main(["--coins", "BTC", "--venues", "derive", "--wings", "--dry-run", "--out", str(out)]) == 0
    assert list(tmp_path.iterdir()) == []
    assert "target" in capsys.readouterr().out
    rows = wings.collect_wings(["BTC"], ["derive"], NOW.timestamp(), [])
    assert len(rows) == 30
    assert all(r["dvol"] == 50 and r["atm_iv"] == 60 for r in rows)


def test_timeout_isolated_to_one_expiry(market, tmp_path, capsys):
    market["fail"].add("20261205")
    out = tmp_path / "vol_tape.csv"
    assert cli.main(ARGS + ["--wings", "--out", str(out)]) == 0
    rows = read(tmp_path / "vol_tape_wings.csv")
    errors = [r for r in rows if r.get("error")]
    assert len(errors) == 2
    assert [(e["venue"], e["tenor"]) for e in errors] == [("derive", "0d"), ("derive", "1d")]
    assert "timed out" in errors[0]["error"]
    assert len(rows) == 42
    assert len(read(out)) == 4
    assert "timed out" in capsys.readouterr().err


def test_deribit_partial_and_full_failure(market):
    market["fail"].add("BTC-5DEC26-95000-P")
    rows = wings.collect_wings(["BTC"], ["deribit"], NOW.timestamp(), [])
    errors = [r for r in rows if r.get("error")]
    assert len(errors) == 2 and all("1 Deribit ticker request(s) failed" in e["error"] for e in errors)
    assert len([r for r in rows if not r.get("error")]) == 30
    market["fail"].add("deribit")
    rows = wings.collect_wings(["BTC"], ["deribit", "derive"], NOW.timestamp(), [])
    assert len([r for r in rows if r["venue"] == "deribit" and r.get("error")]) == 3
    assert len([r for r in rows if r["venue"] == "derive" and not r.get("error")]) == 30


def test_wings_file_mismatch_does_not_crash(market, tmp_path, capsys):
    out = tmp_path / "vol_tape.csv"
    wing = tmp_path / "custom.csv"
    wing.write_text("a,b\n1,2\n")
    assert cli.main(ARGS + ["--wings", "--out", str(out), "--wings-out", str(wing)]) == 0
    assert wing.read_text() == "a,b\n1,2\n"
    assert len(read(out)) == 4
    assert "different header" in capsys.readouterr().err


def test_wings_paths_and_duplicate_strikes(tmp_path, capsys):
    assert wings.default_wings_path("data/vol_tape.csv") == "data/vol_tape_wings.csv"
    assert wings.default_wings_path("data/log") == "data/log_wings.csv"
    out = str(tmp_path / "vol_tape.csv")
    with pytest.raises(SystemExit):
        cli.main(["--wings", "--out", out, "--wings-out", out])
    with pytest.raises(SystemExit):
        cli.main(["--wings-out", out])
    qs = [{"kind": "P", "strike": 90, "delta": -0.08}, {"kind": "P", "strike": 95, "delta": None}]
    assert wings.nearest(qs, "P", 0.05)["strike"] == 90
    assert wings.nearest(qs, "P", 0.10)["strike"] == 90
    assert wings.nearest(qs, "C", 0.10) is None
