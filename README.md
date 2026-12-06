# hyperliquid-trading-tools

[![CI](https://github.com/SpicySOB/hyperliquid-trading-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/SpicySOB/hyperliquid-trading-tools/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

**Free, open-source crypto trading tools for perpetual funding rates, options implied volatility and prediction markets.**

Read-only command-line tools built on public market-data APIs. No API keys, no wallets, no order placement.

![Live funding-scan --top 20](docs/assets/funding-scan-top20.png)

Live `funding-scan --top 20` on 6 Dec 2026, 18:50 UTC (11:50 AM MST). Top rows are often flagged `extreme` (last-interval APR ≥ 100%); that is a real print, not a forecast. Always verify on the venue.

![Live vol-tape --dry-run](docs/assets/vol-tape-dry-run.png)

Live `vol-tape --dry-run` on 6 Dec 2026, 18:51 UTC (11:51 AM MST).

| Tool | Tagline | Status |
|---|---|---|
| [**funding-scan**](funding-scan/) | Free cross-exchange funding rate scanner for Hyperliquid, Binance, Lighter, dYdX, Paradex and more | Working (v0.1) |
| [**vol-tape**](vol-tape/) | Cron-friendly crypto options IV logger: Deribit ATM IV, DVOL, ATM straddle quotes, realized vol, IV/RV and VRP | Working (v0.1) |
| [**pm-fair-value**](pm-fair-value/) | Prediction-market fair-value scanner for Polymarket and Hyperliquid HIP-4 vs options-implied probabilities | SPEC only |

## Free Hyperliquid funding rate scanner and cross-exchange funding arbitrage

`funding-scan` compares perpetual funding rates across venues and shows the best delta-neutral pair per asset: short the higher-funding venue, long the lower one, with fees, spread, slippage, round-trip cost, break-even days and open interest.
→ [funding-scan README](funding-scan/README.md) · [SPEC](funding-scan/docs/SPEC.md)

## Crypto options IV logger (Deribit volatility tracker)

`vol-tape` appends one row per coin, venue and tenor to a CSV on every run, so you build your own forward history of implied vs realized volatility for BTC, ETH and SOL.
→ [vol-tape README](vol-tape/README.md) · [SPEC](vol-tape/docs/SPEC.md)

## Polymarket and HIP-4 fair-value scanner

`pm-fair-value` will compare prediction-market prices with fair probabilities implied by listed crypto options. Design only for now.
→ [SPEC](pm-fair-value/docs/SPEC.md)

## Quickstart

```bash
git clone https://github.com/SpicySOB/hyperliquid-trading-tools.git
cd hyperliquid-trading-tools/funding-scan && pip install . && funding-scan --top 20
cd ../vol-tape && pip install . && vol-tape --dry-run
```

Python 3.10+. No third-party runtime dependencies.

## Referral links

These are **referral links**: if you sign up through them, the maintainer may receive a share of the venue's fees. They cost you nothing extra unless the venue says otherwise. Using the tools does not require them.

- Hyperliquid: [https://app.hyperliquid.xyz/join/ELECTRICMAYHEM](https://app.hyperliquid.xyz/join/ELECTRICMAYHEM) (referral link)
- Polymarket: `POLYMARKET_REFERRAL_URL` _(placeholder; Polymarket Perps referral link not available yet)_

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

## Disclaimer

For information and research only. Not financial advice. Funding rates, implied vols and order books change constantly; always verify on the venue before acting.
