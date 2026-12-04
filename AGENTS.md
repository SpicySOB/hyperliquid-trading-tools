# AGENTS.md

Machine-readable notes for agents using or changing this repo. Public APIs only: no keys, no wallets, no order placement. Apache-2.0.

Repo: https://github.com/SpicySOB/hyperliquid-trading-tools

## funding-scan

Compares perpetual funding rates across Hyperliquid (main + HIP-3 `xyz`), Binance, Lighter, dYdX, Paradex, Extended, Variational, RISEx, Arcus and TxFlow. For each asset, ranks the best delta-neutral pair (short the higher-funding venue, long the lower) by net APR after fees, spread, slippage and cross-venue basis.

Install: `cd funding-scan && pip install .`

```bash
funding-scan --top 20
funding-scan --min-oi 1000000 --snapshot
funding-scan --assets BTC,ETH,SOL --csv out.csv
```

Inputs: public market-data APIs (no keys). Flags: `--venues`, `--assets`, `--exclude`, `--notional` (USD/leg, default 10000), `--hold-days` (default 30), `--exec taker|maker`, `--min-oi`, `--extreme-apr` (default 1.0 = flag |APR| ≥ 100%; 0 disables).

Outputs: table / `--csv` / `--json` / `--log`. Columns include short/long venue, shortAPR, longAPR, grossAPR, netAPR, spread, slip, basis, RTcost, break-even days, OI, flags. Optional `--telegram` digest only if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set.

APR is the last interval, simple-annualized (`rate × 24 / interval_hours × 365`), not a forecast. Rows with |leg APR| ≥ `--extreme-apr` are flagged `extreme` (e.g. a −0.65%/8h print annualizes to about −710% APR). Ticker collisions whose unit prices differ by more than 5% are dropped.

## vol-tape

Cron-friendly CSV logger of options implied vs realized vol for BTC, ETH and SOL.

Install: `cd vol-tape && pip install .`

```bash
vol-tape --dry-run
vol-tape --out data/vol_tape.csv
vol-tape --venues deribit,derive --hl-rv
```

Inputs: Deribit public API (required); optional Derive and Hyperliquid realized vol. No keys.

Outputs: one appended row per coin, venue and tenor (`1d`, `7d`, `30d`) with ATM IV, DVOL (BTC/ETH only), ATM straddle bid/mid/ask, RV 7d/30d, IV/RV, VRP. `--dry-run` prints and does not write. The writer uses a file lock and will not append to a CSV with a different header.

## pm-fair-value

SPEC only (`pm-fair-value/docs/SPEC.md`). No code. Planned: Polymarket and Hyperliquid HIP-4 prices vs options-implied probabilities.

## Layout

- `funding-scan/` and `vol-tape/` — installable packages, `docs/SPEC.md`, tests
- `pm-fair-value/docs/SPEC.md` — design only
- Python 3.10+, no third-party runtime dependencies
- Tests: `cd funding-scan && python -m pytest -q` (and the same in `vol-tape`)
