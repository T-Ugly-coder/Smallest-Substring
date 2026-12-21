# Results

Made by `python -m quant`. Research on past data, not trading advice, and nothing here places orders.
bp = basis point = 0.01%. "After costs" means exchange fees at the entry tier, half the spread and book impact for a $100k order.

## In short

- **Recorded data:** none of the 10 rules tested on 75 hours of order flow, books, liquidations and wallets makes money after costs.
- **The bounce after a sharp 1-minute move was noise.** It looked like 4 to 7 bp on the first 17 hours. Over a year and 12,845 trades it is +0.1 bp before costs (-0.3 to +0.6), against 10.3 bp of costs.
- **Fast rules can't pay taker fees.** Of 99 rules that trade on moves of 1 to 15 minutes, the best averages +2.4 bp a trade before costs of 7 to 10.
- **One lead, not proven:** following the 30-day trend, long or short. Since 2020 it has a Sharpe of 1.07 after costs, against 0.74 for just holding Bitcoin. It fell 44% at its worst and lost 31% in its worst 12 months.
- **Leverage makes even that rule dangerous.** At 5x its worst fall is 99%, and at 10x it loses everything.

## The recording

- 839 runs from 2026-12-18T19:54 to 2026-12-21T22:38 UTC, 74.8 hours.
- **Missing time:** 8.4 hours (11%). A hole of about 19 seconds between runs, plus 6 longer ones.
- **OKX swap trades:** 5,688,563 rows. Trade ids show 11.6% of fills were never recorded, nearly all in those holes (472 fills missing inside runs).
- **Late OKX trades:** 94,276 arrived over 3 seconds late, all in 7 busy runs. Prices here use the exchange's clock, so they don't distort results.
- **Liquidations:** 1,856 for BTC. OKX sent 28% of them over a minute late, some by hours; those are left out.

Checked against OKX's own 1-second candles, the recorded trades give the same price in 99.9% of seconds.
Average cost beyond fees for $100k: 0.14 bp on OKX, 0.35 bp on Hyperliquid.

## Rules on the recorded data

2026-12-18 19:54 to 2026-12-21 22:00 UTC; Bitcoin moved -1.4%. Orders fill 2 seconds after the signal.
"New hours" are those after the first 50 tests were done (19 Dec 14:45 UTC), so the rules had not seen them.
Ranges are 95% intervals from resampling whole hours. "Limit entry" enters with a limit order that waits a minute and often misses.

| Rule | Hold | Trades | Before costs, bp | Range | After costs | With limit entry | New hours only, before costs | p, adjusted |
|---|---|---|---|---|---|---|---|---|
| Fade a sharp 1-minute move (OKX) | 15m | 100 | +0.5 | -4.1 to +4.9 | -9.8 | -7.9 (94) | +1.6 (75) | 1.00 |
| Fade a sharp 1-minute move (Hyperliquid) | 15m | 88 | +2.3 | -1.6 to +6.1 | -7.4 | -4.4 (77) | +2.1 (70) | 1.00 |
| Hyperliquid price back to its oracle | 15m | 89 | +2.7 | -2.4 to +7.2 | -7.0 | -4.6 (81) | +2.7 (72) | 1.00 |
| Bounce after BTC liquidations | 15m | 31 | +9.6 | +0.6 to +18.9 | -0.7 | +1.0 (29) | +5.3 (26) | 0.36 |
| Fade a move into a thin book | 5m | 72 | +0.4 | -3.2 to +4.3 | -9.9 | -7.7 (62) | -0.4 (59) | 1.00 |
| Follow OKX book imbalance | 5m | 464 | +0.9 | -0.4 to +2.4 | -9.4 | -7.4 (411) | +1.1 (363) | 1.00 |
| Follow Hyperliquid book imbalance | 15m | 208 | +4.2 | +0.8 to +7.8 | -5.5 | -6.0 (192) | +4.1 (161) | 0.18 |
| Follow one-sided buying or selling | 5m | 89 | +1.0 | -1.1 to +3.1 | -9.3 | -6.6 (81) | +0.7 (68) | 1.00 |
| Fade one-sided buying or selling | 15m | 71 | -0.7 | -5.8 to +4.5 | -11.0 | -8.5 (62) | -1.6 (53) | 1.00 |
| Follow the tracked wallets | 15m | 40 | +5.2 | -4.3 to +14.2 | -5.1 | +0.7 (37) | +1.2 (28) | 1.00 |

"p, adjusted" says how often a rule with no edge would look this good, corrected for testing 10 rules; under 0.05 is the usual bar and none gets there.
Three days is short: most of these need hundreds to thousands of trades to settle.

## One year of prices, 121 variants

OKX 1-minute candles, 2025-12-21 to 2026-12-21 (525,600 bars, 0 missing). Bitcoin moved -49%.
For each family, the best variant on the first 60% is graded on the rest, from 2026-07-28. 11 of the 121 variants end the year above zero.

| Family | Tried | Best on the first 60% | Sharpe there | Sharpe after | Result after, % of capital |
|---|---|---|---|---|---|
| fade | 27 | 15m move > 4 sd, hold 60m | -3.7 | -4.1 | -32% |
| chase | 27 | 15m move > 4 sd, hold 60m | -3.1 | -2.3 | -18% |
| fade, limit entry | 27 | 15m move > 4 sd, hold 60m | -2.9 | -3.3 | -25% |
| fade on volume | 9 | 15m move > 2 sd on heavy volume, hold 60m | -6.7 | -7.6 | -88% |
| chase on volume | 9 | 15m move > 2 sd on heavy volume, hold 60m | -7.4 | -5.9 | -70% |
| trend, long or short | 7 | 336h | 1.7 | 2.6 | +36% |
| trend, long only | 7 | 336h | 0.1 | 1.3 | +12% |
| breakout | 4 | 336h channel | 1.4 | 2.5 | +32% |
| against extreme funding | 2 | hold 24h | 0.7 | -3.4 | -43% |
| with extreme funding | 2 | hold 24h | -1.8 | 2.3 | +28% |

- **Is the best one luck?** The year's best is trend, long or short, 336h, Sharpe 2.1. If none of the 121 had an edge, the best would still look this good 18% of the time. Its deflated Sharpe probability is 0.29, and 0.95 is the usual bar.
- **Picking as you go:** choosing the best variant of the last 90 days each month made +21% over 276 days, Sharpe 1.1, worst fall 16%. Shorting a year that halved explains much of it.
- **Following extreme funding**, hold 24h, is the only trade-by-trade rule above zero: +3.3 bp a trade after costs on 144 trades. It lost money on the first 60% of the year, so it is not evidence of an edge.
- **Collecting funding** (hold spot, short the perp on Hyperliquid): funding paid 5.8% a year on the position. After costs that is 2.7% a year on the money tied up, with 1 of 13 months negative. That is a low return for the exchange risk.

## The slow trend rules since 2020

OKX hourly candles, 2020-01-01 to 2026-12-21 (0 missing). Size shrinks when the market is wild and never goes above 1x. Yearly figures are % of capital after costs.

| Rule | Sharpe | Before the last year | Last year | Worst fall | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trend, long or short, 4h | -4.15 | -4.19 | -3.95 | -100% | -98 | -109 | -143 | -154 | -155 | -141 | -130 |
| trend, long only, 4h | -2.61 | -2.41 | -3.84 | -99% | -15 | -45 | -100 | -45 | -57 | -74 | -84 |
| trend, long or short, 12h | -1.81 | -1.67 | -2.57 | -99% | -53 | -33 | -46 | -73 | -78 | -60 | -83 |
| trend, long only, 12h | -1.00 | -0.70 | -2.86 | -88% | +8 | -8 | -51 | -3 | -18 | -34 | -61 |
| trend, long or short, 24h | -1.27 | -1.43 | -0.30 | -98% | +17 | -32 | -34 | -86 | -57 | -102 | -2 |
| trend, long only, 24h | -0.63 | -0.56 | -1.11 | -83% | +43 | -7 | -45 | -10 | -8 | -55 | -20 |
| trend, long or short, 72h | 0.13 | 0.38 | -1.29 | -68% | +56 | +9 | +3 | +29 | +22 | -53 | -37 |
| trend, long only, 72h | 0.36 | 0.72 | -1.85 | -55% | +62 | +14 | -27 | +47 | +32 | -30 | -38 |
| trend, long or short, 168h | 0.28 | 0.15 | 1.08 | -58% | +54 | -7 | +4 | +21 | -22 | -28 | +44 |
| trend, long only, 168h | 0.48 | 0.56 | -0.10 | -38% | +61 | +5 | -27 | +43 | +9 | -18 | +3 |
| trend, long or short, 336h | 0.61 | 0.36 | 2.18 | -48% | +82 | +10 | -13 | +14 | +10 | -32 | +71 |
| trend, long only, 336h | 0.69 | 0.68 | 0.78 | -38% | +74 | +14 | -35 | +39 | +25 | -20 | +17 |
| trend, long or short, 720h | 1.07 | 1.07 | 1.06 | -44% | +90 | +37 | +3 | +73 | +2 | -4 | +44 |
| trend, long only, 720h | 0.97 | 1.14 | -0.06 | -32% | +75 | +28 | -27 | +69 | +21 | -6 | +3 |
| breakout, 24h channel | -0.10 | -0.23 | 0.67 | -72% | +47 | -34 | -16 | -10 | -8 | -30 | +29 |
| breakout, 72h channel | 0.69 | 0.73 | 0.44 | -34% | +80 | -15 | +6 | +30 | +39 | -14 | +17 |
| breakout, 168h channel | 0.92 | 0.88 | 1.16 | -32% | +66 | +11 | +14 | +48 | +23 | -12 | +36 |
| breakout, 336h channel | 0.45 | 0.21 | 1.81 | -52% | +69 | -9 | -2 | +7 | -5 | -23 | +54 |
| *Just holding Bitcoin* | 0.74 |  |  | -77% | +302 | +60 | -64 | +156 | +121 | -6 | -49 |

- **For:** trend, long or short, 720h earns 9.6 bp a day (3.1 to 16.4). If none of these 18 rules had an edge, the best would look this good about 2% of the time.
- **Against:** its deflated Sharpe probability is 0.84, below 0.95. Going only by the years before the last one, you would have picked trend, long only, 720h, and the last year then made -1%. Much of the profit is from 2020 and 2023.

What leverage does to that rule, 2020 to now:

| Leverage | Result | Worst fall | Result if the true edge is at the low end | Worst fall then |
|---|---|---|---|---|
| 1x | +694% | -44% | +52% | -65% |
| 2x | +2,937% | -74% | +11% | -90% |
| 3x | +5,545% | -90% | -61% | -98% |
| 5x | +2,117% | -99% | -99% | -100% |
| 10x | -100% | -100% | -100% | -100% |

This table compounds whole days, so it leaves out being liquidated within a day, which makes the higher rows look better than they would be.
"Low end" is the bottom of the 95% range above, which the data can't rule out.

A cautious size, a quarter of the Kelly bet on the low end of the edge, is 0.3x: less than the money you have, not more.

## How often leverage gets wiped out

Share of start times in the last year when a position left alone would have been liquidated (0.5% maintenance margin):

| Leverage | Long, 1 day | Short, 1 day | Long, 1 week | Short, 1 week |
|---|---|---|---|---|
| 3x | 0.0% | 0.0% | 0.1% | 0.0% |
| 5x | 0.1% | 0.0% | 4.4% | 1.6% |
| 10x | 1.2% | 0.5% | 15.1% | 8.0% |
| 20x | 7.8% | 7.0% | 41.0% | 35.6% |
| 50x | 46.0% | 39.6% | 79.9% | 73.7% |

## Limits

- Funding for OKX is approximated with Hyperliquid's hourly rate, and before May 2023 with the usual 0.01% per 8 hours.
- Limit orders count as filled only when price trades through them. The real queue is unknown.
- The 30-day trend rule was noticed on the same years that the table shows. Only results from here on are a clean test of it.
- Order book, liquidation and wallet rules rest on three days in one market mood.
