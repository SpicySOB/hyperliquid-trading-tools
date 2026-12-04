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
| Bybit linear | direct API, else Lighter's public cross-venue funding feed | Bybit geo-blocks some regions (HTTP 403); mirror gives funding only, labelled `bybit*` |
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
--venues hyperliquid,hl-xyz,binance,bybit,lighter,dydx,paradex,extended,variational,risex,arcus,txflow
--assets BTC,ETH        --exclude ...
--notional 10000        USD per leg for slippage
--hold-days 30          amortize round-trip cost into net APR
--exec taker|maker      fee schedule (config in funding_scan/fees.json, base tier, editable with --fees)
--min-oi 0              min liquidity (OI, or 24h volume where no OI) on both legs
--all-pairs             every venue pair per asset, not just the best
--depth-pairs 60        max pairs for which books are fetched
--csv PATH  --json  --log PATH  --snapshot
--telegram              send top table to Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
--no-bybit-mirror       disable Lighter mirror fallback for Bybit
```

### Telegram digest (optional)

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (see [`.env.example`](../.env.example)) and pass `--telegram`. Nothing is sent otherwise. Cron example:

```
0 */4 * * * cd /path/free-tools/funding-scan && funding-scan --min-oi 1000000 --telegram >> funding.log 2>&1
```

## Example output (live, 2026-12-04 03:17 UTC, `--min-oi 1000000`)

```
asset     short        long         shortAPR  longAPR grossAPR   netAPR  sprdS  sprdL  slipS  slipL  basis  RTcost   BE d OI short  OI long  flags
--------------------------------------------------------------------------------------------------------------------------------------------------
APE       hyperliquid  binance          10.9%   -711.6%    722.5%    690.7%   12.0   19.7   13.9   16.0  182.8   261.6    1.3    $1.9M    $7.3M  
MEME      binance      hyperliquid    -568.9%   -913.0%    344.1%    335.0%    2.4   49.0    8.5   27.7  -17.1    74.3    0.8    $5.9M    $1.4M  
NATGAS    binance      hl-xyz           -6.2%   -133.7%    127.5%    129.0%    2.7    0.3    1.7    0.3  -35.2   -12.2   -0.3   $17.2M   $27.5M  
POPCAT    bybit*       hyperliquid      10.9%    -44.3%     55.3%     52.8%    n/a   10.8    n/a    n/a    0.0    20.0    1.3      n/a    $1.0M  px_unverified,thin_long,short:lighter-mirror
IBM       hl-xyz       bybit*           51.5%      0.0%     51.5%     47.7%    3.3    n/a    5.9    n/a    0.0    31.9    2.3    $3.6M      n/a  px_unverified,long:lighter-mirror
SMH       hl-xyz       binance          53.7%      0.0%     53.7%     44.7%    8.8    6.4    6.2    7.6   26.8    73.3    5.0    $3.0M    $1.4M  
SOL       dydx         risex            18.3%    -23.9%     42.3%     39.3%   13.2    0.1    6.6    1.7   -7.8    24.8    2.1    $8.6M    $1.1M  
EUR       bybit*       extended         18.6%    -18.4%     37.0%     32.7%    n/a   19.6    n/a    9.9    0.0    35.7    3.5      n/a    $2.8M  px_unverified,short:lighter-mirror
ICP       hyperliquid  bybit*           10.9%    -25.9%     36.8%     32.4%    5.4    n/a    8.3    n/a    0.0    36.6    3.6    $1.9M      n/a  px_unverified,long:lighter-mirror
SNXX      binance      hl-xyz            0.0%    -32.1%     32.1%     28.3%    4.1    8.2    3.2    8.1  -10.2    31.3    3.6   $26.6M    $3.5M  
SPY       txflow       risex            10.9%    -19.4%     30.4%     27.0%    3.7    1.1    2.0    0.8    7.4    28.1    3.4    $1.9M    $9.4M  
META      bybit*       binance          28.5%      0.0%     28.5%     25.5%    n/a    0.2    n/a    1.8    0.0    24.5    3.1      n/a   $20.0M  px_unverified,short:lighter-mirror
PLTR      bybit*       binance          26.4%      0.0%     26.4%     22.9%    n/a    1.1    n/a    3.8    0.0    28.7    4.0      n/a    $9.6M  px_unverified,short:lighter-mirror
HYPE      extended     arcus            11.4%    -11.8%     23.2%     22.1%    0.2    0.6    0.1    0.5   -6.4     8.9    1.4    $4.0M    $1.3M  
ORCL      binance      bybit*           25.3%      0.0%     25.3%     21.8%    1.9    n/a    3.8    n/a    0.0    28.7    4.1   $14.3M      n/a  px_unverified,long:lighter-mirror
```

Flags: `thin_*` = book too thin for the notional on that leg; `px_unverified` = one leg has no price (Bybit mirror); `*:lighter-mirror` = Bybit funding from Lighter's feed.

## Tests

```bash
pip install pytest && python -m pytest -q
```

## Referral links

Referral links are listed in the [top-level README](../README.md#referral-links).

## License

Apache-2.0.
