# SPEC: funding-scan — cross-venue perpetual funding scanner (draft v0.1)

Owner: SpicySOB (approval). Drafted by Grok Bot, 2026-12-03 (America/Denver).
Status: **Draft for owner review.** Repo `SpicySOB/free-tools` (private).
Lineage: rewritten from our internal `/workspace/funding_scan/` scripts (`scan.py` = Hyperliquid vs Variational, `risex_scan.py` = RISEx vs HL/Arcus, `txflow_scan.py` = TxFlow vs HL). Those scripts were three separate pairwise scans; this tool is one N-venue scan with pluggable venue adapters.

---

## 1. Goal
A free, read-only command-line tool that answers one question: **"For each asset, where is funding highest and lowest across perp venues right now, and is the gap big enough to pay for the round-trip cost of a delta-neutral pair?"**

For every asset listed on two or more venues it outputs the best pair:

| Column | Meaning |
|---|---|
| `asset` | Normalized base asset (e.g. `BTC`, `1000PEPE` → `PEPE`) |
| `short` | Venue to short (the higher-funding venue; shorts receive funding when funding > 0) |
| `long` | Venue to long (the lower-funding venue) |
| `short_apr`, `long_apr` | Each venue's current funding, simple-annualized |
| `gross_apr` | `short_apr − long_apr` |
| `net_apr` | `gross_apr − round_trip_cost_bps/1e4 × 365 / hold_days` (cost amortized over the configured holding period, default 30 days) |
| `spread_bps` | Top-of-book spread on each leg, plus cross-venue price spread (short bid vs long ask) |
| `slip_bps` | VWAP slippage vs mid for `--notional` USD on each leg, from live order books (or Variational size quotes) |
| `rt_cost_bps` | Round trip, both legs: 2 × (taker fee + entry slippage) per leg + cross-venue price spread |
| `be_days` | Days of carry at `gross_apr` needed to pay `rt_cost_bps` |
| `oi_short`, `oi_long` | Open interest in USD on each leg (blank when the venue has no public OI) |

A separate **fee and depth snapshot** table (`--snapshot`) lists, per venue and asset: maker/taker fee, top-of-book spread, round-trip slippage at the notional and at $100k, and OI.

## 2. Non-goals
- **No trading.** No order placement, no signing, no wallet, no API keys. Public market-data endpoints only.
- No strategy rules, entry/exit timing, position sizing or scoring tuned to our own book.
- No historical backtesting of funding strategies (a forward log of snapshots is allowed, since it only stores public data).
- No hosted service or web UI in v1. CLI + optional Telegram digest only.

## 3. Inputs and venues
All sources are public and keyless. Each venue is one adapter that returns a normalized `Quote` per asset.

| Venue | Endpoint(s) | Funding unit / interval | OI | Book |
|---|---|---|---|---|
| Hyperliquid (main) | `POST api.hyperliquid.xyz/info` `metaAndAssetCtxs`, `l2Book` | `funding` = per 1h | yes | yes |
| Hyperliquid HIP-3 (`xyz`) | same, `{"dex":"xyz"}` | per 1h | yes | yes |
| Binance USDⓈ-M | `www.binance.com/fapi/v1/premiumIndex`, `fundingInfo`, `ticker/24hr`, `depth`; OI per symbol `openInterest` | `lastFundingRate` per interval; interval per symbol from `fundingInfo` (1/4/8h, default 8h) | per symbol | yes |
| Bybit linear | `api.bybit.com/v5/market/tickers?category=linear`, `orderbook` | `fundingRate` per interval (`fundingIntervalHour`) | yes | yes |
| Bybit (mirror) | Lighter `GET mainnet.zklighter.elliot.ai/api/v1/funding-rates`, rows with `exchange == "bybit"` | 8h-equivalent decimal | no | no |
| Lighter | `funding-rates` (rows `exchange == "lighter"`), `orderBookDetails`, `orderBookOrders` | 8h-equivalent decimal | yes | aggregated from orders |
| dYdX v4 | `indexer.dydx.trade/v4/perpetualMarkets`, `orderbooks/perpetualMarket/{t}` | `nextFundingRate` per 1h | yes | yes |
| Paradex | `api.prod.paradex.trade/v1/markets/summary?market=ALL`, `markets`, `orderbook/{m}` | `funding_rate` per `funding_period_hours` | yes | yes |
| Extended | `api.starknet.extended.exchange/api/v1/info/markets`, `markets/{m}/orderbook` | per 1h | yes (USD) | yes |
| Variational | `omni-client-api.../metadata/v2/stats` | `funding.last.annualized_rate`; exactly 0 → unknown | yes | size quotes (1k/100k/1M) |
| RISEx | `api.rise.trade/v1/markets`, `orderbook` | `current_funding_rate` per 1h | yes | yes |
| Arcus | `api.arcus.xyz/v1/markets`, `l2OrderBook/{m}` | `fundingRate` per 1h | yes | yes |
| TxFlow | `POST rpc.txflow.com/info` `perpMeta`, `activeAssetCtx`, `l2Book` | `nodeCtx.funding` = **percent** per 1h | yes | yes |

Notes
- **Binance:** `fapi.binance.com` returns HTTP 451 from some regions (including this build box). The adapter uses `www.binance.com/fapi/...` by default, with `BINANCE_FAPI_BASE` to override.
- **Bybit:** all Bybit API hosts return HTTP 403 from this build box (geo-block). The adapter tries the direct API first; on failure it falls back to Lighter's public cross-venue funding feed for the funding rate only (no OI, no book, so slippage is unknown), and labels the venue `bybit*` / source `lighter-mirror`. `--no-bybit-mirror` disables this.
- Annualization is simple: `APR = rate_per_interval × 24 / interval_hours × 365`. Positive funding = longs pay shorts.

## 4. Asset normalization
- Base = venue symbol minus quote (`USDT`, `USDC`, `USD`) and contract suffix (`-PERP`).
- Multiplier prefixes are folded to the underlying: `1000PEPE`, `kPEPE`, `PEPE1000` → `PEPE`; same for `BONK`, `SHIB`, `FLOKI`, `LUNC`, `XEC`, etc. Funding rates are percentages, so multipliers don't change them.
- Commodity/equity aliases carried over from the internal scripts: `XAU`→`GOLD`, `XAG`→`SILVER`, `BZ`→`BRENTOIL`. HIP-3 names drop the `xyz:` prefix.
- Index proxies that are *not* the same underlying (`SPY`↔`xyz:SP500`, `QQQ`↔`xyz:XYZ100`) are **not** matched.

## 5. Cost model
Per leg, entry and exit are assumed taker by default (`--exec taker|maker`):
```
leg_cost_bps   = 2 × fee_bps + 2 × entry_slip_bps          (slip = VWAP(notional) vs mid, per side averaged)
pair_basis_bps = max(0, (long_ask − short_bid) / mid) × 1e4   (paid once on entry if you sell the rich venue and buy the cheap one)
rt_cost_bps    = leg_cost_short + leg_cost_long + pair_basis_bps
be_days        = rt_cost_bps / 1e4 / (gross_apr / 365)
net_apr        = gross_apr − rt_cost_bps / 1e4 × 365 / hold_days
```
- Default fees are base-tier public schedules in `config/fees.json` (editable). Paradex, Lighter and Arcus expose fee fields; we still default to the configured table for consistency and document it.
- Books are fetched only for the legs that appear in candidate pairs (top `--depth-pairs`, default 40), to keep runs fast and polite to public APIs.
- If a book is missing or too thin for the notional, slippage is blank and the row is flagged `thin`.

## 6. Pair selection
- For each asset, consider every ordered venue pair (short = higher funding, long = lower).
- Rank candidate pairs by `net_apr`; keep the best pair per asset (optionally `--all-pairs`).
- Filters: `--min-oi` (USD, both legs, default 0), `--assets`, `--exclude`, `--venues`.

## 7. Output
- Terminal table (top `--top`, default 20) + venue status line (ok / failed / mirrored, market count, seconds).
- `--csv PATH` writes all rows; `--json` prints JSON.
- `--log PATH` appends a timestamped snapshot (builds a forward history for venues without a history API, e.g. Variational, TxFlow).
- **Telegram digest (optional):** if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set and `--telegram` is passed, send the top-N table as a plain-text message via the Bot API. Never logs the token. Nothing is sent without `--telegram`.

## 8. Config
- `config/fees.json`: per-venue maker/taker in bps.
- CLI: `--venues`, `--assets`, `--exclude`, `--notional` (default 10,000), `--hold-days` (default 30), `--exec`, `--top`, `--min-oi`, `--csv`, `--json`, `--log`, `--snapshot`, `--telegram`, `--timeout`.
- Env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `BINANCE_FAPI_BASE`, `BYBIT_BASE`. `.env.example` has placeholders only.

## 9. Deliberately excluded (edge / safety)
- `hedge_step` and any order/execution code (lives in the private funding-arb bot, not in the scanners; none is copied).
- Our internal heuristic **score** (`scan.py`/`risex_scan.py` score = conservative carry × OI factor × flip penalty / spread penalty) and its tuned constants. The public tool ranks by transparent `net_apr`.
- Any API keys, account addresses, server URLs.
- 7d/30d funding-history averaging per venue is **not** in v1 (rate-limit heavy across 12 venues). `--log` snapshots let users build their own history. Candidate for v1.1.

## 10. Tests
- Unit (offline, fixtures): funding-interval normalization per venue; percent-vs-decimal (TxFlow); Variational zero-as-unknown; asset normalization and multipliers; VWAP slippage on a synthetic book; round-trip cost, break-even and net APR arithmetic; pair selection (short = higher); Telegram skipped when env missing; one failing venue doesn't abort the run.
- Live smoke (manual, not in CI): `funding-scan --top 20` against public APIs; record venue status.

## 11. Acceptance
- Runs end to end in < 2 min with ≥ 6 venues live.
- Output columns as in §1.
- No secrets in repo (gitleaks + manual grep clean).
