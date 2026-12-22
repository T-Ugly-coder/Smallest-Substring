# The strategy search

Made by `python -m quant --search`. Research on past data, not trading advice, and nothing here places orders.
Sharpe is yearly return divided by yearly swings: 0 is nothing, 1 is good, and above 2 on a backtest is usually luck. All figures are after fees, slippage and funding.

## In short

- **The best of 2,018,615 Bitcoin rules failed.** It had a Sharpe of 2.5 on the years it was picked on and -0.2 on the two years after.
- **A blend of six methods did better.** With nothing re-picked, it made +31% over the 729 exam days while Bitcoin moved -54%. Sharpe 0.81, worst fall 18%.
- **It is not proven.** The range for its yearly return is -13% to +45%. At this Sharpe it takes about 6 years of results to rule out luck.
- **Leverage has to stay low.** To keep the chance of a 30% fall in a year near 5%, the most it can carry is about 1.0x. At 5x it fell 68% in the exam.

## How it was tested

- **Data:** hourly prices of 53 coins on OKX since 2020 and Hyperliquid funding. Each day only the ten most traded coins at that time are used.
- **Search years:** everything up to 20 December 2024. Rules, settings and models were picked here only.
- **Exam:** 21 December 2024 to 2026-12-19. The entries were committed to git before it was run, and none was changed after.
- **Speed:** 2,018,615 rules in 36 seconds. The fast scores match a plain, slow backtester in the tests.

## Exam results

Every entry is scaled to about 20% yearly swings, so they can be compared.

| Entry | What it does | Sharpe, search years | Sharpe, exam | Yearly return | 95% range | Worst fall | p, adjusted |
|---|---|---|---|---|---|---|---|
| **blend of six** | The six methods marked * in equal parts | 1.5 | 0.8 | +15% | -13% to +45% | -18% | 1.00 |
| best rule | The best of 18,615 single Bitcoin rules | 2.0 | 0.4 | +10% | -24% to +49% | -25% | 1.00 |
| best mix | The best of 2,000,000 random mixes of three good rules | 2.5 | -0.2 | -4% | -29% to +22% | -18% | 1.00 |
| top 200 rules | The average of the 200 best Bitcoin rules * | 1.4 | 0.4 | +6% | -18% to +38% | -18% | 1.00 |
| Bitcoin trend | The average of five trend speeds on Bitcoin, nothing picked * | 0.4 | 0.8 | +18% | -15% to +55% | -19% | 1.00 |
| relative strength | Long the strongest coins of the last weeks, short the weakest | -0.1 | 0.6 | +12% | -12% to +36% | -26% | 1.00 |
| calm coins | Long the calmest coins, short the wildest * | 0.6 | -0.2 | -4% | -32% to +26% | -26% | 1.00 |
| linear model | Ridge regression on 36 inputs, retrained every 60 days * | 1.1 | 0.1 | +3% | -22% to +30% | -30% | 1.00 |
| tree model | Boosted trees on the same inputs * | 0.7 | -0.3 | -7% | -40% to +26% | -36% | 1.00 |
| tree model, relative | Boosted trees that only pick coins against each other * | 0.6 | 1.6 | +29% | +1% to +57% | -17% | 0.39 |
| just holding Bitcoin | Scaled to the same swings | 0.6 | -0.9 | -20% | -53% to +12% | -43% |  |

"p, adjusted" says how often an entry with no edge would do this well, corrected for the 10 entries. Under 0.05 is the usual bar and none gets there.
The search years start 2021-05-15, when the models had enough history. The first three entries were picked on those years, so their search-year Sharpe is flattering by design.

## Is the blend fragile?

Sharpe in the exam when one thing changes:

| Change | blend of six | top 200 rules | Bitcoin trend | calm coins | linear model | tree model | tree model, relative |
|---|---|---|---|---|---|---|---|
| as planned | 0.81 | 0.37 | 0.79 | -0.19 | 0.15 | -0.31 | 1.61 |
| costs doubled | 0.37 | 0.21 | 0.71 | -0.39 | 0.00 | -0.42 | 0.92 |
| decided at 06:00 UTC | 0.63 | 0.37 | 0.86 | 0.43 | -0.18 | -0.13 | 0.22 |
| decided at 12:00 UTC | 0.69 | 0.37 | 0.77 | -0.27 | -0.34 | -0.06 | 1.45 |
| decided at 18:00 UTC | 0.54 | 0.37 | 0.70 | -0.26 | 0.08 | 0.16 | 0.55 |

The blend stays above zero each time, and doubled costs take away about half. The relative tree model's good exam depends on the hour it trades, so it should not be singled out.
The blend still moves with Bitcoin in part (correlation 0.48).

## How lucky can 2,018,615 tries get?

The same search was run 19 times on shuffled prices, where timing can't work:

| Best Sharpe found | Real prices | Shuffled, typical | Shuffled, luckiest | Shuffled runs that beat the real one |
|---|---|---|---|---|
| Best rule | 1.86 | 1.58 | 2.14 | 1 of 19 |
| Best mix | 2.72 | 2.26 | 2.57 | 0 of 19 |
| Average of the top 1% of rules | 1.51 | 1.13 | 1.31 | 0 of 19 |

So a Sharpe above 2 is what pure luck produces here. The real prices did hold some pattern up to 2024, mostly following strong moves, but not enough to trust the single best rule.

## How much leverage?

The exam columns are what happened. The others draw 4,000 possible years from the exam days, with the average return cut in half, because live results are usually worse than tests.

| Leverage | Exam result | Exam worst fall | Typical year | Chance of a losing year | Chance of a 30% fall | Chance of a 50% fall |
|---|---|---|---|---|---|---|
| 1x | +31% | -18% | +6% | 39% | 6% | 0% |
| 2x | +60% | -33% | +8% | 42% | 54% | 8% |
| 3x | +84% | -47% | +7% | 46% | 85% | 36% |
| 5x | +97% | -68% | -5% | 52% | 99% | 80% |
| 10x | -30% | -93% | -60% | 68% | 100% | 99% |

Most leverage for a 5% chance of falling that far within a year: 0.6x for a 20% fall, 1.0x for 30%, 1.8x for 50%. More leverage than about 2x adds risk and no typical gain.

## Limits

- Coins that have died since are missing from OKX's history. That flatters rules that buy coins.
- Slippage uses today's order books for $25k orders. Older books were thinner.
- Funding before mid-2023 is assumed at 0.01% per 8 hours. The smaller coins, about half of the list, use that throughout.
- The Bitcoin trend had already been looked at on part of the exam years in `RESULTS.md`, so that entry is not fully blind.
- The exam is now used up. The next fair test is new days, on paper.
