# pm-fair-value

**Prediction-market fair-value scanner for Polymarket and Hyperliquid HIP-4.**
Tagline: *Compare crypto price prediction markets with fair probabilities implied by listed options.*

**Status: SPEC only.** No code yet; nothing is built until the owner approves the SPEC.

→ [docs/SPEC.md](docs/SPEC.md)

## Planned scope

- Live Polymarket "Bitcoin above ___ on <date>" style markets and Hyperliquid HIP-4 `binaryPrice` / `priceTouch` markets
- Fair probability from the Deribit options smile (BTC, ETH) and Derive (other coins), via a tight call-spread digital, with total-variance interpolation to the settlement time
- Model band from bid-IV / ask-IV smiles; gap = fair − ask, before and after taker fee
- Read-only, no keys, no orders

## Referral links

Referral links are listed in the [top-level README](../README.md#referral-links).

## License

Apache-2.0.
