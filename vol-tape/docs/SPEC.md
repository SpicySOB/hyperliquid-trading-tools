# SPEC: vol-tape — crypto options volatility logger (draft v0.1)

Owner: SpicySOB (approval). Drafted by Grok Bot, 2026-12-03 (America/Denver).
Status: **Draft for owner review.** Repo `SpicySOB/hyperliquid-trading-tools`.
Lineage: our internal `/workspace/vol_logger/vol_logger.py` (Deribit forward-test logger for short-dated straddles) plus the public-API parts of `vrp.py` (DVOL vs realized), `iv.py`/`iv2.py` (Derive ATM IV and 25-delta skew) and `rv2.py` (Hyperliquid realized vol).

---

## 1. Goal
A free, cron-friendly logger that appends one row per coin, venue and tenor to a CSV on every run, building a **forward volatility tape**:
- **ATM implied vol** (Deribit; Derive optional)
- **DVOL** (Deribit volatility index; BTC and ETH only)
- **ATM straddle bid / mid / ask** and spread
- **Realized vol** over trailing 7d and 30d (Deribit perp; Hyperliquid optional)
- **IV/RV** and **VRP** (variance risk premium = ATM IV − RV30, in vol points)

Coins: **BTC, ETH, SOL**.

## 2. Non-goals / deliberately excluded (edge)
- **No short-straddle schedule or fill model.** The internal logger's expiry buckets `next08` / `gt24h` and its settlement P&L columns (`pnl_sell_bid_pct`, `pnl_sell_mid_pct`, delivery-price settlement) encode our short-vol entry timing and fill assumptions. They are not included. Tenors here are plain, neutral targets: `1d`, `7d`, `30d` (nearest listed expiry to each).
- No `ivhour.py` (intraday IV timing), no HYPE ladder, no Monte Carlo.
- No trading signals, thresholds or alerts about when to sell vol.
- No keys: public endpoints only.

## 3. Inputs and venues
| Source | Endpoint | Used for |
|---|---|---|
| Deribit options | `public/get_book_summary_by_currency?currency=BTC|ETH&kind=option`; SOL: `currency=USDC` filtered to `SOL_USDC-*` | ATM IV, straddle bid/ask |
| Deribit index | `public/get_index_price?index_name=btc_usd|eth_usd|sol_usdc` | spot |
| Deribit DVOL | `public/get_volatility_index_data?currency=BTC|ETH` | DVOL (none exists for SOL → blank) |
| Deribit perp candles | `public/get_tradingview_chart_data?instrument_name=BTC-PERPETUAL|ETH-PERPETUAL|SOL_USDC-PERPETUAL&resolution=60` | realized vol |
| Derive (stretch) | `POST api.derive.xyz/v3/public/get_all_instruments`, `get_tickers {currency, instrument_type:option, expiry_date}` | Derive ATM IV |
| Hyperliquid (stretch) | `POST api.hyperliquid.xyz/info {"type":"candleSnapshot"}` 1h | HL realized vol |

Verified 2026-12-03: SOL options on Deribit are USDC-settled linear (`SOL_USDC-*`); Deribit has no SOL DVOL index.

## 4. Definitions
- **Expiry selection:** from listed expiries after now, pick the one closest to now + 1d, + 7d, + 30d (ties → later expiry). If the closest is more than 50% away from the target tenor in log-time, leave that tenor blank. Each expiry appears at most once per coin.
- **ATM strike:** listed strike nearest the expiry's forward (`underlying_price`).
- **ATM IV:** mean of call and put `mark_iv` at the ATM strike (one side if the other is missing).
- **Straddle bid** = call bid + put bid; **ask** = call ask + put ask; **mid** = average. Quoted in the option's quote currency (coin for BTC/ETH inverse, USDC for SOL linear). Also logged as % of forward.
- **Realized vol:** stdev (sample) of hourly log returns of closes over the trailing window × √8760 × 100. Windows: 7d (168h), 30d (720h).
- **IV/RV** = ATM IV / RV30. **VRP** = ATM IV − RV30 (vol points). Also `atm_iv_over_dvol` where DVOL exists.

## 5. Output (CSV, append-only)
`vol_tape.csv` columns:
```
run_utc, coin, venue, index_price, forward, tenor, expiry_utc, days_to_expiry, atm_strike,
atm_call_iv, atm_put_iv, atm_iv, dvol, atm_iv_over_dvol,
straddle_bid, straddle_mid, straddle_ask, straddle_spread_pct, straddle_mid_pct_fwd,
rv_7d, rv_30d, iv_rv_30d, vrp_30d, hl_rv_7d, hl_rv_30d, error
```
- Header written once; later runs append. Column set is stable.
- Console: a compact table of the new rows.
- A failed coin/venue writes a row with `error` filled so gaps are visible, and never aborts the run.

## 6. Config
- CLI: `--coins BTC,ETH,SOL` · `--tenors 1d,7d,30d` · `--venues deribit[,derive]` · `--hl-rv` · `--out PATH` (default `./vol_tape.csv`) · `--dry-run` (print, don't write).
- Cron example in README (hourly or daily, UTC). Uses `flock` note to avoid overlap.

## 7. Tests
- Unit (offline fixtures): expiry-to-tenor selection incl. the 50% tolerance and no-duplicate rule; ATM strike selection; straddle bid/mid/ask math; realized-vol annualization on a synthetic series; IV/RV and VRP; CSV header stability and append behavior; error row on simulated source failure; excluded columns absent.
- Live smoke (manual): one run for BTC, ETH, SOL.

## 8. Acceptance
- One cron run appends rows for all three coins with ATM IV, straddle quotes, RV, IV/RV and VRP.
- None of the excluded internal logic is present.
- Secrets scan clean.
