# BTC order book recorder

Records public Bitcoin market data from **OKX** and **Hyperliquid**, plus a
**Hyperliquid big-wallet tracker**, so trading ideas can be tested on real
minute-by-minute data that the exchanges don't keep as history.

- Runs on GitHub Actions (`.github/workflows/record.yml`) every 5 minutes. Each
  run stays up about 5 minutes, takes a snapshot at the top of every minute and
  streams every trade in between. GitHub sometimes starts scheduled runs late,
  so expect occasional gaps.
- Stops by itself on **2027-01-01 18:00 UTC** (14 days) and disables the workflow.
- Uses only public, keyless endpoints. No secrets, nothing paid.

## Layout

```
data/<exchange>/<dataset>/<YYYY-MM-DD>/<HHMM>.<jsonl|csv>.gz
```

One gzip file per dataset per run; `<HHMM>` is the run's start time in UTC.
Every timestamp is in milliseconds since 1970 (UTC). Prices and sizes are kept
as the exchange sends them (strings), so nothing is rounded.

Read everything for a dataset with pandas:

```python
import glob, pandas as pd
files = sorted(glob.glob("data/okx/trades/*/*.csv.gz"))
df = pd.concat(pd.read_csv(f) for f in files)
book = pd.concat(pd.read_json(f, lines=True) for f in sorted(glob.glob("data/okx/orderbook/*/*.jsonl.gz")))
```

`data/_meta/runs/` holds one line per run: start time, snapshot count, rows
written per dataset and any API errors. Check it for gaps.

## OKX (instrument `BTC-USDT-SWAP` perpetual, plus `BTC-USDT` spot)

| dataset | cadence | contents |
|---|---|---|
| `orderbook` | every minute | `t` receive time, `minute`, `inst`, `ts` exchange time, `bids`/`asks` = `[price, size, order_count]`, 400 levels per side, for the swap and for spot |
| `orderbook_full` | once per run | same shape, up to 5000 levels per side (swap) |
| `market` | every minute | one line per source (`src`): `ticker_swap`, `ticker_spot`, `mark_price`, `index_ticker`, `funding_rate` (current and next funding, premium), `open_interest`, `price_limit`, `candles_1m`, `mark_candles_1m`, `index_candles_1m`; `data` is OKX's raw response |
| `trades` | streamed | CSV `recv_ms, ts, inst, px, sz, side, count, trade_id` for swap and spot; `side` is the taker side, `count` the fills aggregated into one taker order |
| `liquidations` | streamed | every liquidation on **all** OKX perpetuals (filter `instId` for BTC): `instId`, `details[]` with `side`, `posSide`, `bkPx` bankruptcy price, `sz`, `ts` |
| `stats` | once per run | `src` = `long_short_account_ratio`, `taker_volume_all_contracts`, `taker_volume_spot`, `oi_volume_all_contracts`, `top_trader_account_ratio`, `top_trader_position_ratio`, `contract_account_ratio`, `contract_taker_volume`, `contract_oi_history`, `margin_loan_ratio`, `options_oi_volume`, `options_put_call_ratio`, `options_taker_flow`, `candles_5m/15m/1h/4h/1d`, `funding_rate_history`, `liquidations_rest`, `insurance_fund` |
| `options_summary` | hourly | greeks, implied vols and forward price for every BTC-USD option |

## Hyperliquid (BTC perpetual)

| dataset | cadence | contents |
|---|---|---|
| `orderbook` | every minute | `agg` = `exact` (20 levels/side at full precision), `sig4`, `sig3`, `sig2` (the same book bucketed to 4, 3 and 2 significant figures, roughly $10, $100 and $1000 buckets, so it reaches much further from the price); `bids`/`asks` = `[price, size, order_count]` |
| `market` | every minute | `btc_asset_ctx` (funding, open interest, mark, oracle and mid price, premium, impact prices, 24h volume) and `candles_1m` |
| `trades` | streamed | CSV `recv_ms, time, px, sz, side, tid, buyer, seller, hash`. `side` is the taker side (`B` buy, `A` sell). **`buyer` and `seller` are the wallet addresses** on each trade |
| `all_assets` | once per run | the context above for every perp on Hyperliquid's main exchange (whole-market view) |
| `stats` | once per run | `predicted_fundings` (Hyperliquid, Binance and Bybit funding for every coin), `funding_history`, `perps_at_oi_cap`, `candles_5m/15m/1h/4h/1d` |

## Wallet tracker (`data/hyperliquid/wallet_*`)

Goal: find wallets that are big and making money, watch what they trade, and
follow money they send to other wallets so those get watched too.

**Which wallets are tracked** (list and reasons in `state/wallets.json`):

1. `leaderboard` (hop 0): from Hyperliquid's public leaderboard, refreshed hourly.
   A wallet counts as "big and making money" if its account value is at least
   $100k and its **30-day PnL is positive**; the top 150 by 30-day PnL are
   tracked. Wallets that drop out of the top 150 are paused, not forgotten.
2. `transfer` (hop 1 and 2): when a tracked wallet sends at least $10k to
   another Hyperliquid address (`send`, `internalTransfer`, `spotTransfer`,
   `subAccountTransfer`), the receiving address is tracked too, with `parent`
   pointing to the sender. Followed two hops deep, at most 100 wallets.
3. `big_trade`: wallets on either side of a single BTC trade worth $500k+ seen
   in the trade stream, at most 40.
4. `vault`: the HLP vault.

**What is recorded for them**

| dataset | cadence | contents |
|---|---|---|
| `leaderboard` | hourly | leaderboard rows (address, account value, PnL, ROI and volume for day/week/month/all-time) for the top 1000 by 30-day PnL and top 1000 by account value |
| `wallet_positions` | every run, every tracked wallet | full margin state: account value, every open position (coin, size, entry price, leverage, liquidation price, unrealized PnL, funding paid) |
| `wallet_fills` | rotating, about 25 wallets per run | every trade the wallet made since the last check (first check reaches back 7 days): coin, price, size, side, direction (open/close long/short), **closed PnL**, fee |
| `wallet_funding` | same rotation | funding payments per position |
| `wallet_ledger` | same rotation | deposits, withdrawals and transfers (first check reaches back 30 days) |
| `wallet_flows` | when found | one line per transfer of $10k+ out of a tracked wallet: `from`, `to`, `usd`, `type`, `hash`, `newly_tracked` |
| `wallet_spot` | same rotation | spot token balances |

Limits worth knowing: withdrawals to Arbitrum can't be followed (they leave
Hyperliquid); the API returns at most 2000 fills or ledger entries per call, so
an extremely active wallet can have gaps; addresses are pseudonymous and this
project makes no attempt to link them to people.

## Size

Roughly 0.3 to 0.6 MB per run, about 100 to 170 MB per day, so 1.5 to 2.5 GB
over the 14 days. The biggest parts are trades, the deep order book and wallet
fills. If space gets tight, old days can be deleted from `data/` without
affecting the recorder.
