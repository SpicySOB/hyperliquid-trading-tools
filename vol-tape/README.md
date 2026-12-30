# vol-tape

**Free crypto options IV logger and Deribit volatility tracker.**
Tagline: *Build your own forward history of implied vs realized volatility for BTC, ETH and SOL.*

Cron-friendly, CSV output, public APIs only, no keys.

## What it logs

One row per coin, venue and tenor, appended to `vol_tape.csv` on every run:

- **ATM IV**: mean of the ATM call and put mark IV (strike nearest the expiry forward)
- **DVOL**: Deribit volatility index (BTC and ETH; Deribit has no SOL DVOL, so blank)
- **ATM straddle bid / mid / ask** and spread (coin-denominated for BTC/ETH inverse options, USDC for SOL)
- **Realized vol** 7d and 30d from hourly perp closes (Deribit; Hyperliquid optional)
- **IV/RV** = ATM IV / RV30, **VRP** = ATM IV − RV30 (vol points), **ATM IV / DVOL**

Tenors are neutral targets: `1d`, `7d`, `30d` = the listed expiry closest in log-time to each target (blank if none is within a factor of ~1.65). `0d` is the nearest listed expiry with at least 30 minutes remaining. It is selected independently and may be the same expiry as `1d`. Use `--tenors 0d,1d,7d,30d` to log it; `--wings` adds `0d` to the main log automatically.

## Sources

| Source | Used for |
|---|---|
| Deribit public API (`get_book_summary_by_currency`, optional `ticker` for wings, `get_index_price`, `get_volatility_index_data`, `get_tradingview_chart_data`) | options chain, index, DVOL, perp candles |
| Derive public API (`get_all_instruments`, `get_tickers`) | optional Derive ATM IV and straddle |
| Hyperliquid info API (`candleSnapshot` 1h) | optional HL realized vol |

## Quickstart

```bash
cd vol-tape
pip install .
vol-tape --dry-run                              # print, don't write
vol-tape --out data/vol_tape.csv                # append Deribit rows
vol-tape --venues deribit,derive --hl-rv        # add Derive and HL realized vol
```

No install: `python -m vol_tape --dry-run`.

### Cron

```
5 * * * * cd /path/hyperliquid-trading-tools/vol-tape && flock -n /tmp/vol-tape.lock vol-tape --out /path/data/vol_tape.csv >> /path/logs/vol-tape.log 2>&1
```

The CSV writer also takes a file lock and refuses to append to a file with a different header.

## Example output (live, 2026-12-04 03:17 UTC, `--venues deribit,derive --hl-rv`)

```
vol-tape 0.1.0 | 2026-12-04 03:17 UTC
coin  venue    tenor expiry_utc           dte     ATM K  ATM IV   DVOL IV/DVOL  strad bid  strad mid  strad ask    RV7   RV30  IV/RV    VRP HL RV30  error
----------------------------------------------------------------------------------------------------------------------------------------------------------
BTC   deribit  1d    2026-12-05T08:00Z   1.20   52000.0  116.30  75.62   1.538    0.05150    0.05275    0.05400   95.2   70.5  1.651   45.8    66.8  
BTC   deribit  7d    2026-12-11T08:00Z   7.20   52000.0   89.83  75.62   1.188    0.09950    0.10050    0.10150   95.2   70.5  1.275   19.4    66.8  
BTC   deribit  30d   2026-12-25T08:00Z  21.20   52000.0   73.12  75.62   0.967    0.13900    0.14025    0.14150   95.2   70.5  1.038    2.7    66.8  
BTC   derive   1d    2026-12-05T08:00Z   1.20   52000.0  114.70    n/a     n/a 2718.00000 2769.00000 2820.00000    n/a    n/a    n/a    n/a     n/a  
BTC   derive   7d    2026-12-11T08:00Z   7.20   52000.0   89.17    n/a     n/a 5190.00000 5249.50000 5309.00000    n/a    n/a    n/a    n/a     n/a  
BTC   derive   30d   2026-12-25T08:00Z  21.20   50000.0   76.79    n/a     n/a 7681.00000 7821.50000 7962.00000    n/a    n/a    n/a    n/a     n/a  
ETH   deribit  1d    2026-12-05T08:00Z   1.20    1580.0  101.50  74.02   1.371    0.04500    0.04625    0.04750   76.5   75.5  1.345   26.0    75.3  
ETH   deribit  7d    2026-12-11T08:00Z   7.20    1600.0   79.94  74.02   1.080    0.08800    0.08975    0.09150   76.5   75.5  1.059    4.5    75.3  
ETH   deribit  30d   2026-12-25T08:00Z  21.20    1600.0   70.82  74.02   0.957    0.13500    0.13650    0.13800   76.5   75.5  0.938   -4.7    75.3  
ETH   derive   1d    2026-12-05T08:00Z   1.20    1600.0   97.76    n/a     n/a   72.00000   72.70000   73.40000    n/a    n/a    n/a    n/a     n/a  
ETH   derive   7d    2026-12-11T08:00Z   7.20    1600.0   79.50    n/a     n/a  140.80000  142.85000  144.90000    n/a    n/a    n/a    n/a     n/a  
ETH   derive   30d   2026-12-25T08:00Z  21.20    1600.0   70.58    n/a     n/a  214.50000  216.70000  218.90000    n/a    n/a    n/a    n/a     n/a  
SOL   deribit  1d    2026-12-05T08:00Z   1.20      68.0   83.34    n/a     n/a    2.47000    2.64500    2.82000   80.0   78.4  1.063    4.9    78.6  
SOL   deribit  7d    2026-12-11T08:00Z   7.20      68.0   87.95    n/a     n/a    6.42000    6.72500    7.03000   80.0   78.4  1.121    9.5    78.6  
SOL   deribit  30d   2026-12-25T08:00Z  21.20      68.0   83.12    n/a     n/a   10.18000   10.73000   11.28000   80.0   78.4  1.060    4.7    78.6  
SOL   derive   1d    2026-12-05T08:00Z   1.20      68.0   84.74    n/a     n/a    2.10000    2.80000    3.50000    n/a    n/a    n/a    n/a     n/a  
SOL   derive   7d    2026-12-11T08:00Z   7.20      68.0   88.41    n/a     n/a    6.00000    7.00000    8.00000    n/a    n/a    n/a    n/a     n/a  
SOL   derive   30d   2026-12-25T08:00Z  21.20      70.0   82.40    n/a     n/a   10.00000   10.75000   11.50000    n/a    n/a    n/a    n/a     n/a
```

Straddle premiums: BTC/ETH inverse options are quoted in coin (0.05275 BTC ≈ 5.3% of forward for the 1d BTC straddle); SOL and Derive are quoted in USDC.

## CSV columns

```
run_utc, coin, venue, index_price, forward, tenor, expiry_utc, days_to_expiry, atm_strike,
atm_call_iv, atm_put_iv, atm_iv, dvol, atm_iv_over_dvol,
straddle_bid, straddle_mid, straddle_ask, straddle_quote_ccy, straddle_spread_pct, straddle_mid_pct_fwd,
rv_7d, rv_30d, iv_rv_30d, vrp_30d, hl_rv_7d, hl_rv_30d, error
```

A failed coin or venue writes a row with `error` filled, so gaps are visible.

## Optional wing snapshots

```bash
vol-tape --venues deribit,derive --wings --dry-run
vol-tape --venues deribit,derive --hl-rv --wings --out data/vol_tape.csv
vol-tape --venues derive --wings --out data/vol_tape.csv --wings-out data/custom_wings.csv
```

`--wings` records puts and calls for every selected coin and venue, for the `0d`, `1d` and `7d` tenors.
For each side it picks the listed strike whose absolute delta is closest to each target: 0.05, 0.10, 0.15, 0.20 and 0.30.
If two targets map to the same strike, each target still gets its own row.
Wings always use 0d, 1d and 7d, regardless of `--tenors`, and use the same expiry-selection rules as the main log.
`0d` records the nearest expiry, useful for studying very short-dated options.
Expiries less than about 14.5 hours away are outside the 1d tolerance, so `1d` uses the next listed expiry during that part of the day while `0d` continues to record the nearest one.

Wings are appended to a separate long-format CSV, leaving the main CSV unchanged.
By default, `data/vol_tape.csv` produces `data/vol_tape_wings.csv`; `--wings-out` overrides this.
`--dry-run` prints both tables without writing either file. Only public APIs are used.
Errors and timeouts are logged to stderr and recorded as error rows; other coins, venues and tenors continue.

| Wing column | Meaning |
|---|---|
| `run_utc` | Time the run started, in UTC; matches the main CSV |
| `coin`, `venue` | Underlying coin and exchange (`deribit` or `derive`) |
| `tenor` | Target tenor: `0d` (nearest expiry), `1d` or `7d` |
| `expiry_utc` | Expiry time in UTC |
| `hours_to_expiry` | Hours from the start of the run until expiry |
| `option_type` | `put` or `call` |
| `instrument` | Exchange instrument name |
| `target_delta` | Requested absolute delta |
| `strike` | Selected listed strike |
| `delta` | Delta reported by the exchange; negative for puts |
| `mark_iv` | Mark implied volatility, in volatility points (50 = 50%) |
| `bid`, `bid_size` | Best bid price and the size available at that price |
| `ask`, `ask_size` | Best ask price and the size available at that price |
| `mark` | Exchange mark price |
| `quote_ccy` | Currency of bid, ask and mark: coin for Deribit BTC/ETH, USDC for Deribit SOL and Derive |
| `index_price` | Exchange index price (Derive: the ticker's spot index, not its forward) |
| `atm_iv` | At-the-money implied volatility for the same venue and expiry, in volatility points |
| `dvol` | Deribit volatility index for the coin, on both venues; blank for SOL or if unavailable |
| `mark_iv_over_dvol` | `mark_iv / dvol` |
| `quote_utc` | Timestamp of the exchange quote, in UTC |
| `error` | Error description; blank for normal quote rows |

Prices are per one unit of the underlying coin; sizes are in units of the underlying coin.
A missing or zero bid or ask price is written as blank. Sizes are recorded as reported, including zero for an empty side.

## Tests

```bash
pip install pytest && python -m pytest -q
```

## License

Apache-2.0.
