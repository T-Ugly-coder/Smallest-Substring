# Test on past prices

Written by `python -m bots backtest` on 25 Dec 2026. Past prices only. Not a forecast and not advice.

## In short

- **Indian shares:** the team made +19.9% a year after costs against +11.3% for holding, but luck could explain it (lead +8.7 points a year, 95% range -2.4 to +20.6). Its worst fall was 44% against 36%.
- **Bitcoin:** the team made +43.2% a year after costs against +24.6% for holding, but luck could explain it (lead +3.4 points a year, 95% range -24.1 to +34.6). Its worst fall was 42% against 77%.
- **Did learning help with shares?** It made no difference we can be sure of: +2.0 points a year against never learning (95% range -5.4 to +9.3).
- **Did learning help with Bitcoin?** It made no difference we can be sure of: +6.2 points a year against never learning (95% range -4.2 to +16.9).
- **The Indian news bot is not in this test.** There is no free archive of old headlines per share, so it starts on trial with a 10% vote.
- **Not a reason to use real money yet.** The bots follow patterns that are famous because they worked in the past, so any test on the past flatters them.

## What was changed after seeing results

The first full run used an easier exam: a new model took over if it scored better on the last 60 days (90 for Bitcoin).
That made the share team **worse**:

| First run, shares, 2018 to 2026 | Per year | Worst fall |
|---|---|---|
| The team, learning | +8.6% | 52% |
| Same bots, equal votes, never learning | +18.3% | 45% |
| Only the models learn | +9.9% | 53% |
| Only the votes move | +23.9% | 44% |
| Holding a Nifty 50 fund | +11.5% | 36% |

Models that kept retraining chased noise and cost about 9 points a year. So one rule was changed: a new model must now win a
**one-year** exam by two standard errors. That is the only change to the rules made after seeing share results. It was chosen with hindsight,
so the figures below flatter the team a little, and only new days on paper can settle it.

## Indian shares, Jan 2018 to Dec 2026

The 200 most traded NSE shares at each date, including those that later collapsed. 10 slots in a paper account of ₹2,00,000. A buy and a sale together cost about 0.56% of the trade (0.78% at ₹20,000 a position, less as the account grows). No interest on idle cash, no income tax.

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +19.9% | 44% | 0.94 | 420 | +8.7 (-2.4 to +20.6) |
| Same bots, equal votes, never learning | +17.5% | 46% | 0.84 | 555 | +6.7 (-3.8 to +17.4) |
| Only the models learn | +16.0% | 46% | 0.79 | 570 | +5.4 (-5.2 to +16.1) |
| Only the votes move | +22.8% | 44% | 1.04 | 402 | +11.2 (-0.2 to +23.3) |
| Chart bot alone | +20.3% | 41% | 0.98 | 321 | +8.8 (-2.5 to +20.3) |
| Volume bot alone | +0.6% | 57% | 0.14 | 1051 | -8.6 (-19.4 to +2.9) |
| Holding a Nifty 50 fund | +11.3% | 36% | 0.79 |  |  |
| An equal slice of all 200 shares, no costs | +10.5% | 55% | 0.60 |  | +0.1 (-7.2 to +7.3) |

**Since 2022 only:**

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +13.6% | 26% | 0.73 | 269 | +5.7 (-7.9 to +19.8) |
| Same bots, equal votes, never learning | +15.2% | 28% | 0.78 | 322 | +7.3 (-5.0 to +19.8) |
| Only the models learn | +12.6% | 27% | 0.68 | 337 | +4.8 (-7.1 to +17.2) |
| Only the votes move | +18.6% | 26% | 0.92 | 251 | +10.1 (-3.4 to +24.5) |
| Chart bot alone | +13.1% | 41% | 0.70 | 200 | +5.3 (-9.7 to +19.8) |
| Volume bot alone | +4.4% | 35% | 0.31 | 579 | -2.6 (-15.9 to +11.6) |
| Holding a Nifty 50 fund | +8.7% | 16% | 0.73 |  |  |
| An equal slice of all 200 shares, no costs | +13.6% | 23% | 0.80 |  | +5.2 (-2.4 to +13.0) |

**Year by year** (* = part of a year):

| Year | Team, learning | Never learning | Nifty 50 fund | Equal slice |
|---|---|---|---|---|
| 2018* | -22% | -20% | +2% | -16% |
| 2019 | +11% | -2% | +14% | -9% |
| 2020 | +29% | +29% | +15% | +19% |
| 2021 | +134% | +102% | +26% | +40% |
| 2022 | +2% | +5% | +5% | +0% |
| 2023 | +24% | +39% | +21% | +42% |
| 2024 | +43% | +29% | +10% | +20% |
| 2025 | -4% | -9% | +12% | +6% |
| 2026* | +9% | +19% | -2% | +5% |

The team closed 420 trades, 45% with a profit. The average winner made +21.8%, the average loser -8.2%, and half were held under 57 days.

- **Chart bot:** the new model won 2 of 83 contests. It now leans on: last week's move -24%, near yearly high +23%, 12-month trend +18%, jumpiness -17%, last month's move +13%, above 200-day average +5%, 6-month trend -0%. It learned the opposite of the common-sense direction for: 6-month trend.
- **Volume bot:** the new model won 0 of 83 contests. It now leans on: volume this week against normal +20%, volume on up days, 1 month +20%, volume on up days, 3 months +20%, delivery share against normal +20%, delivery on up days +20%, volume this month against normal -0%.
- **Votes:** chart 35% now (between 30% and 70% over the test), volume 65% now (between 30% and 70% over the test).

## Bitcoin, Jul 2018 to Dec 2026

Holds Bitcoin or cash, never short, no borrowing. A buy and a sale together cost 0.51%, near what Indian exchanges charge.

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +43.2% | 42% | 1.06 | 54 | +3.4 (-24.1 to +34.6) |
| Same bots, equal votes, never learning | +35.6% | 48% | 0.96 | 66 | -2.8 (-30.7 to +27.7) |
| Only the models learn | +40.2% | 47% | 1.04 | 63 | +0.5 (-27.7 to +31.4) |
| Only the votes move | +46.7% | 42% | 1.12 | 50 | +5.8 (-21.4 to +36.6) |
| Chart bot alone | +47.8% | 40% | 1.13 | 49 | +6.9 (-19.3 to +37.0) |
| Volume bot alone | +20.6% | 60% | 0.67 | 107 | -14.9 (-44.9 to +18.2) |
| News bot alone | -5.6% | 72% | 0.01 | 113 | -41.0 (-77.5 to -2.4) |
| Holding Bitcoin | +24.6% | 77% | 0.67 |  |  |

**Since 2022 only:**

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +17.7% | 36% | 0.68 | 33 | +7.2 (-24.8 to +43.2) |
| Same bots, equal votes, never learning | +10.3% | 41% | 0.48 | 39 | +0.4 (-30.7 to +34.3) |
| Only the models learn | +16.7% | 33% | 0.67 | 36 | +6.0 (-26.0 to +41.9) |
| Only the votes move | +22.5% | 37% | 0.82 | 29 | +11.2 (-18.6 to +45.8) |
| Chart bot alone | +22.6% | 33% | 0.80 | 30 | +11.6 (-18.7 to +45.0) |
| Volume bot alone | -8.0% | 56% | -0.15 | 69 | -18.1 (-52.2 to +17.9) |
| News bot alone | -14.5% | 62% | -0.40 | 68 | -25.3 (-62.3 to +14.5) |
| Holding Bitcoin | +0.6% | 67% | 0.27 |  |  |

**Year by year** (* = part of a year):

| Year | Team, learning | Never learning | Bitcoin |
|---|---|---|---|
| 2018* | -23% | -23% | -52% |
| 2019 | +105% | +111% | +94% |
| 2020 | +202% | +179% | +302% |
| 2021 | +91% | +75% | +60% |
| 2022 | -14% | -33% | -64% |
| 2023 | +69% | +84% | +156% |
| 2024 | +65% | +76% | +121% |
| 2025 | -1% | -12% | -6% |
| 2026* | -5% | -14% | -44% |

The team closed 54 trades, 31% with a profit. The average winner made +45.3%, the average loser -4.6%.

- **Chart bot:** the new model won 1 of 89 contests. It now leans on: 30-day trend +24%, 120-day trend +22%, above 200-day average +19%, 10-day trend +19%, 60-day trend +15%.
- **Volume bot:** the new model won 0 of 89 contests. It now leans on: volume on up days, 10 days +33%, volume on up days, 20 days +33%, volume on up days, 50 days +33%.
- **News bot:** the new model won 7 of 85 contests. It now leans on: news tone, this week against this month +78%, news tone, this month against 4 months +22%.
- **Votes:** chart 32% now (between 17% and 70% over the test), volume 44% now (between 10% and 57% over the test), news 24% now (between 10% and 57% over the test).
- **Without the news bot** the team would have made +47.0% a year with a worst fall of 46%.
- **Tax in India changes the picture.** Every Bitcoin gain is taxed at 30% plus 4% cess and losses can't be set against it. After that, ₹1 traded by the team became ₹6.2, against ₹4.7 for holding and selling once at the end.

## Why past trades lost, and whether that teaches anything

The reason is worked out by code from prices alone here, by rules fixed beforehand. Causes only show afterwards, so the bots can learn only from signs that were visible before buying.

### Indian shares: 232 losing trades of 420

| Likely reason | Trades | Share of losses | Average result |
|---|---|---|---|
| Ordinary ups and downs | 82 | 35% | -5.6% |
| The whole market fell | 79 | 34% | -8.4% |
| One bad day, with no news on record | 33 | 14% | -10.6% |
| The pick was wrong: it slid more than is normal | 27 | 12% | -15.3% |
| The price held, but charges ate the result | 10 | 4% | -0.3% |
| It was well up first, then gave it back | 1 | 0% | -9.8% |

| Warning sign seen before buying | Trades with it | Average result | Trades without it | Average result | Gap in standard errors |
|---|---|---|---|---|---|
| The market was below its 200-day average | 120 | +4.4% | 300 | +5.6% | -0.5 |
| The price had just jumped | 18 | +0.6% | 402 | +5.5% | -1.4 |
| The price was jumpier than most | 60 | +6.9% | 360 | +5.0% | +0.4 |

- Avoiding a sign once it is **clearly** worse (two standard errors, at least 20 trades): no sign ever got that far, so nothing changed.
- Avoiding a sign as soon as it **looks** worse (one standard error): -1.1 points a year against the team as it is (95% range -3.1 to +0.5), 403 trades.

### Bitcoin: 37 losing trades of 54

| Likely reason | Trades | Share of losses | Average result |
|---|---|---|---|
| Ordinary ups and downs | 21 | 57% | -2.4% |
| The pick was wrong: it slid more than is normal | 11 | 30% | -7.5% |
| One bad day, with no news on record | 4 | 11% | -9.8% |
| The price held, but charges ate the result | 1 | 3% | -0.4% |

| Warning sign seen before buying | Trades with it | Average result | Trades without it | Average result | Gap in standard errors |
|---|---|---|---|---|---|
| The market was below its 200-day average | 23 | +5.5% | 31 | +15.2% | -0.7 |
| The price had just jumped | 7 | -2.6% | 47 | +13.1% | -1.8 |
| The price was jumpier than usual | 8 | +0.7% | 46 | +12.9% | -1.3 |
| The chart and volume bots disagreed | 3 | -1.8% | 51 | +11.8% | -1.3 |
| News was already bad | 1 | +5.6% | 53 | +11.2% | +0.0 |

- Avoiding a sign once it is **clearly** worse (two standard errors, at least 20 trades): no sign ever got that far, so nothing changed.
- Avoiding a sign as soon as it **looks** worse (one standard error): no sign ever got that far, so nothing changed.

The daily run writes down every reason and uses the strict rule. The easy rule is not used.

## Limits of this test

- Orders fill at the official opening price plus 0.10% for shares and 0.05% for Bitcoin. A share locked at its daily limit can't be bought, or sold if it is falling.
- Dividends are missing for shares the team held, while the index fund's price includes them. That counts against the team by about 1 point a year.
- Profit tax on shares (20% on gains within a year) is not counted. Active trading pays it far more often than holding does.
- Shares count from the day they have a year of history, so new listings are missing at first.
- Bitcoin news tone comes from GDELT (3,595 days). On some days it rests on few articles, so the bot uses medians.
- 11 price gaps had no announcement behind them. Each was treated as a split only if it had the size of one.

<details><summary>Those gaps</summary>

- JSWSTEEL 2017-01-04: opened at 0.10 of the last close with nothing announced, treated as a split
- ABCAPITAL 2017-09-01: opened at 0.19 of the last close with nothing announced, treated as a split
- TIINDIA 2017-11-02: opened at 0.35 of the last close with nothing announced, treated as a split
- PHILIPCARB 2018-04-19: opened at 0.20 of the last close with nothing announced, treated as a split
- ADANIGREEN 2018-06-18: opened at 0.20 of the last close with nothing announced, treated as a split
- ATGL 2018-11-05: opened at 0.34 of the last close with nothing announced, treated as a split
- KPITTECH 2019-04-22: opened at 0.46 of the last close with nothing announced, kept as a real fall
- POWERINDIA 2020-03-30: opened at 0.46 of the last close with nothing announced, kept as a real fall
- PPLPHARMA 2022-10-19: opened at 0.10 of the last close with nothing announced, treated as a split
- NSLNISP 2023-02-20: opened at 0.23 of the last close with nothing announced, treated as a split
- NIFTYBEES 2019-12-19: opened at 0.10 of the last close with nothing announced, treated as a split

</details>
