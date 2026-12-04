# SPEC: pm-fair-value — prediction-market fair-value scanner (Polymarket + Hyperliquid HIP-4) (draft v0.1, SPEC ONLY)

Owner: SpicySOB (approval). Drafted by Grok Bot, 2026-12-03 (America/Denver).
Status: **SPEC only. No code until the owner approves.** Repo `SpicySOB/hyperliquid-trading-tools`.
Lineage: our internal `pm.py` (Polymarket BTC "above/hit" markets vs a Deribit-implied digital) and the internal `hip4_scanner_spec.md` (HIP-4 scanner). This public SPEC keeps the **pricing math and data plumbing** and drops our **signal rules and backtested thresholds**.

---

## 1. Goal
A free, read-only CLI that lists live **crypto price prediction markets** on **Polymarket** and **Hyperliquid HIP-4** and shows, for each market and side:
- the market's best bid/ask and depth,
- a **fair probability** derived from listed crypto options (Deribit smile for BTC/ETH; Derive for other coins such as HYPE),
- the **gap** = fair − ask (in probability points), before and after the venue's taker fee,
- a model **uncertainty band** (fair_lo / fair_hi from option bid-IV and ask-IV smiles).

It is an educational/analytical comparison tool. It does **not** tell the user what to trade.

## 2. Non-goals / deliberately excluded (edge)
- **No private signal rules.** The internal Rule A / Rule B / Rule C thresholds (edge in points, cheap-vol percentile cut-offs, depth minimums, HYPE-specific wider thresholds) are **not** included. Any alert threshold in the public tool is a user-set CLI flag with no default signal.
- **No backtest IV percentiles** (weekday/weekend IV/DVOL distributions from our 2-year Deribit backtest) and no reference to our internal `vol_log.csv` history.
- No paper-trade P&L, hypothetical maker fills, sizing or exposure guidance.
- No order placement, wallet or signing.
- No LLM/model calls at runtime.

## 3. Inputs and venues
| Source | Call | Fields |
|---|---|---|
| Polymarket events | `GET gamma-api.polymarket.com/events?slug=...` (send `Accept-Encoding: gzip`; pages with limit > 50 require gzip) | markets, question, `clobTokenIds`, `endDate`, closed |
| Polymarket books | `GET clob.polymarket.com/book?token_id=...` | bids/asks price + size |
| HIP-4 metadata | `POST api.hyperliquid.xyz/info {"type":"outcomeMeta"}` | outcome id, template (`binaryPrice`, `priceTouch`, ...), description `perp:BTC|priceDescription:...|seconds:90|threshold:53127|time:20261204-0400` |
| HIP-4 books | `{"type":"l2Book","coin":"#<outcome id><side>"}` side 0 = YES, 1 = NO | levels; many books show placeholder quotes (~0.0003 / 0.9997) → flag and ignore |
| Deribit options | `public/get_book_summary_by_currency?currency=BTC|ETH&kind=option` | mark_iv, bid/ask IV, underlying (forward), expiries |
| Derive options | `POST api.derive.xyz/v3/public/get_tickers` | mark / bid / ask IV, forward |

Verified 2026-12-03: HIP-4 has live BTC and ETH `binaryPrice` markets (daily and weekly, various settlement references); Polymarket has live "Bitcoin above ___ on <date>" daily events.

## 4. Fair probability (public, standard method)
- **Terminal binary** ("above K at T"): risk-neutral digital = −∂C/∂K from the option smile, approximated by a tight call spread around K (as in `pm.py`). Total variance is interpolated in time between the two option expiries bracketing T. Also report flat-vol N(d2) for comparison.
- **Touch/barrier** ("hits K before T"): reflection approximation ≈ 2 × terminal probability beyond the barrier. Labeled `approx`.
- **Settlement-source basis:** record the difference between the market's settlement reference (e.g. Hyperliquid perp trade/mark, Binance spot for Polymarket) and the options index; report it as `basis_bps`. No proprietary basis model.
- **Band:** recompute the digital with bid-IV and ask-IV smiles → `fair_lo`, `fair_hi`.

## 5. Output
Table and CSV, one row per market and side:
```
scan_utc, venue(polymarket|hip4), asset, market, kind(terminal|touch), threshold, settle_utc, hours_to_settle,
side(YES|NO), best_bid, best_ask, ask_depth_usd, vwap_at_size, placeholder,
fair_mid, fair_lo, fair_hi, n_d2, gap_pts, gap_after_fee_pts, basis_bps, fair_source(deribit|derive), error
```

## 6. Config
- CLI: `--venues polymarket,hip4` · `--assets BTC,ETH[,HYPE]` · `--size 100` · `--csv` · `--json` · `--max-hours` (ignore markets settling too far out for listed options) · `--alert-gap-pts` (optional, **no default**).
- Optional Telegram digest via `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`, only with `--telegram`.

## 7. Tests
- Parser tests for HIP-4 descriptions (underlying, threshold, time, window, touch vs terminal) and Polymarket questions (strike with `$84,000` / `$84k`).
- Digital pricing: agrees with Black-Scholes N(d2) within 1 pt at ATM on a flat smile; monotone in K; bounded [0, 1].
- Total-variance time interpolation on synthetic smiles.
- Placeholder-book detection.
- YES/NO complement consistency (fair_YES + fair_NO = 1).
- Live smoke (manual).

## 8. Open questions for the owner
1. Which HIP-4 fees to assume (taker/maker, deployer fee scale) — currently unknown publicly.
2. Include HYPE via Derive at launch, or BTC/ETH only?
3. Should the public tool carry referral links in its README only (planned), with nothing in the output?
