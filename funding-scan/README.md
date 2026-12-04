# funding-scan

**Free cross-exchange funding rate scanner for perpetual futures and perp DEXes.**
Tagline: *See where funding is highest and lowest across venues, and whether the gap pays for the round-trip cost.*

Read-only. Public market-data APIs only: no API keys, no wallet, no orders.

## What it does

For every asset listed on two or more venues, it finds the best pair **short venue A / long venue B** (short the higher-funding venue, long the lower) and reports:

- each leg's current funding, simple-annualized (APR)
- **gross APR** = funding gap
- **net APR** = gross APR minus the round-trip cost amortized over `--hold-days` (default 30)
- top-of-book **spread** and VWAP **slippage** at `--notional` USD per leg, from live order books (Variational: size-tiered quotes)
- cross-venue price **basis** at entry (signed; negative = you enter at a favorable price)
- **round-trip cost** (fees + slippage, both legs, in and out, plus basis) and **break-even days**
- **open interest** (USD) on each leg

A ticker can mean different underlyings on different venues (e.g. PURR, QNT, CVX). Pairs whose unit prices differ by more than 5% are dropped as price mismatches; 1000x / k-prefixed contracts are normalized.

## Venues

| Venue | Funding source | Notes |
|---|---|---|
| Hyperliquid (main) | `metaAndAssetCtxs` | hourly |
| Hyperliquid HIP-3 (`hl-xyz`) | `metaAndAssetCtxs` dex=xyz | stocks, commodities, indices |
| Binance USDⓈ-M | `premiumIndex` + `fundingInfo` | per-symbol interval (1/4/8h); uses `www.binance.com` because `fapi.binance.com` is geo-blocked in some regions |
| Lighter | `funding-rates`, `orderBookDetails` | 8h-equivalent rate |
| dYdX v4 | indexer `perpetualMarkets` | hourly |
| Paradex | `markets/summary` | per funding period |
| Extended | `info/markets` | hourly |
| Variational | Omni stats | annualized in source; 0 treated as unknown |
| RISEx | `v1/markets` | hourly |
| Arcus | `v1/markets` | hourly |
| TxFlow | `perpMeta` + `activeAssetCtx` | percent per hour |

## Quickstart

```bash
cd funding-scan
pip install .
funding-scan --top 20                      # all venues
funding-scan --assets BTC,ETH,SOL --all-pairs
funding-scan --min-oi 1000000 --snapshot   # liquid markets + fee & depth snapshot
funding-scan --csv out.csv --log history.csv
```

No install: `python -m funding_scan --top 20`.

### Options

```
--venues hyperliquid,hl-xyz,binance,lighter,dydx,paradex,extended,variational,risex,arcus,txflow
--assets BTC,ETH        --exclude ...
--notional 10000        USD per leg for slippage
--hold-days 30          amortize round-trip cost into net APR
--exec taker|maker      fee schedule (config in funding_scan/fees.json, base tier, editable with --fees)
--min-oi 0              min liquidity (OI, or 24h volume where no OI) on both legs
--all-pairs             every venue pair per asset, not just the best
--depth-pairs 60        max pairs for which books are fetched
--csv PATH  --json  --log PATH  --snapshot
--telegram              send top table to Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
--extreme-apr 1.0       flag rows where either leg |APR| >= this (100%); 0 disables
```

### Telegram digest (optional)

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (see [`.env.example`](../.env.example)) and pass `--telegram`. Nothing is sent otherwise. Cron example:

```
0 */4 * * * cd /path/hyperliquid-trading-tools/funding-scan && funding-scan --min-oi 1000000 --telegram >> funding.log 2>&1
```

## Example output (live, 2026-12-04 03:17 UTC, `--min-oi 1000000`)

```
asset     short        long         shortAPR  longAPR grossAPR   netAPR  sprdS  sprdL  slipS  slipL  basis  RTcost   BE d OI short  OI long  flags
--------------------------------------------------------------------------------------------------------------------------------------------------
APE       hyperliquid  binance          10.9%   -711.6%    722.5%    690.7%   12.0   19.7   13.9   16.0  182.8   261.6    1.3    $1.9M    $7.3M  extreme
MEME      binance      hyperliquid    -568.9%   -913.0%    344.1%    335.0%    2.4   49.0    8.5   27.7  -17.1    74.3    0.8    $5.9M    $1.4M  extreme
NATGAS    binance      hl-xyz           -6.2%   -133.7%    127.5%    129.0%    2.7    0.3    1.7    0.3  -35.2   -12.2   -0.3   $17.2M   $27.5M  extreme
SMH       hl-xyz       binance          53.7%      0.0%     53.7%     44.7%    8.8    6.4    6.2    7.6   26.8    73.3    5.0    $3.0M    $1.4M  
SOL       dydx         risex            18.3%    -23.9%     42.3%     39.3%   13.2    0.1    6.6    1.7   -7.8    24.8    2.1    $8.6M    $1.1M  
SNXX      binance      hl-xyz            0.0%    -32.1%     32.1%     28.3%    4.1    8.2    3.2    8.1  -10.2    31.3    3.6   $26.6M    $3.5M  
SPY       txflow       risex            10.9%    -19.4%     30.4%     27.0%    3.7    1.1    2.0    0.8    7.4    28.1    3.4    $1.9M    $9.4M  
HYPE      extended     arcus            11.4%    -11.8%     23.2%     22.1%    0.2    0.6    0.1    0.5   -6.4     8.9    1.4    $4.0M    $1.3M  
```

Flags: `thin_*` = book too thin for the notional on that leg; `px_unverified` = one leg has no price; `extreme` = either leg's |APR| is at least 100% (default `--extreme-apr`).

The APE 690.7% net APR row is real, not a unit bug. Binance APEUSDT uses an 8h interval. Around 2026-12-03/04, during a drop from about $0.07 to $0.05, its last-interval funding was about −0.65% to −0.77% per 8h, which simple-annualizes to roughly −710% to −845% APR. That is the last print, not a forecast it will last: by 16:00 UTC the same day the 8h rate was back to −0.037% (−41% APR).

## Tests

```bash
pip install pytest && python -m pytest -q
```

## Referral links

Referral links are listed in the [top-level README](../README.md#referral-links).

## License

Apache-2.0.
