# Test on past prices

Written by `python -m bots backtest` on 22 Dec 2026. Past prices only. Not a forecast and not advice.

## In short

- **Indian shares:** the team made +20.0% a year after costs against +11.5% for holding, but luck could explain it (lead +8.7 points a year, 95% range -2.4 to +20.6). Its worst fall was 44% against 36%.
- **Bitcoin:** the team made +43.2% a year after costs against +23.3% for holding, but luck could explain it (lead +4.5 points a year, 95% range -23.8 to +36.5). Its worst fall was 42% against 77%.
- **Did learning help with shares?** It made no difference we can be sure of: +1.3 points a year against never learning (95% range -6.5 to +8.9).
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
| **The team, learning** | +20.0% | 44% | 0.95 | 418 | +8.7 (-2.4 to +20.6) |
| Same bots, equal votes, never learning | +18.4% | 46% | 0.88 | 554 | +7.4 (-3.2 to +18.0) |
| Only the models learn | +16.1% | 46% | 0.80 | 567 | +5.3 (-5.3 to +16.1) |
| Only the votes move | +23.6% | 44% | 1.07 | 401 | +11.7 (+0.5 to +23.8) |
| Chart bot alone | +20.4% | 41% | 0.99 | 319 | +8.8 (-2.6 to +20.2) |
| Volume bot alone | +0.7% | 57% | 0.15 | 1049 | -8.6 (-19.4 to +2.9) |
| Holding a Nifty 50 fund | +11.5% | 36% | 0.80 |  |  |
| An equal slice of all 200 shares, no costs | +10.7% | 55% | 0.61 |  | +0.2 (-7.2 to +7.3) |

**Since 2022 only:**

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +13.9% | 26% | 0.74 | 267 | +5.7 (-7.9 to +19.8) |
| Same bots, equal votes, never learning | +16.9% | 28% | 0.85 | 321 | +8.4 (-4.2 to +21.3) |
| Only the models learn | +12.8% | 27% | 0.69 | 334 | +4.8 (-7.2 to +17.1) |
| Only the votes move | +20.1% | 26% | 0.98 | 250 | +11.1 (-2.3 to +25.6) |
| Chart bot alone | +13.2% | 41% | 0.71 | 198 | +5.2 (-9.9 to +19.8) |
| Volume bot alone | +4.6% | 35% | 0.32 | 577 | -2.6 (-15.9 to +11.6) |
| Holding a Nifty 50 fund | +9.0% | 16% | 0.75 |  |  |
| An equal slice of all 200 shares, no costs | +13.9% | 23% | 0.82 |  | +5.3 (-2.3 to +13.1) |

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
| 2026* | +11% | +27% | -1% | +7% |

The team closed 418 trades, 44% with a profit. The average winner made +21.9%, the average loser -8.2%, and half were held under 57 days.

- **Chart bot:** the new model won 2 of 82 contests. It now leans on: last week's move -24%, near yearly high +23%, 12-month trend +18%, jumpiness -17%, last month's move +13%, above 200-day average +5%, 6-month trend -0%. It learned the opposite of the common-sense direction for: 6-month trend.
- **Volume bot:** the new model won 0 of 82 contests. It now leans on: volume this week against normal +20%, volume on up days, 1 month +20%, volume on up days, 3 months +20%, delivery share against normal +20%, delivery on up days +20%, volume this month against normal -0%.
- **Votes:** chart 33% now (between 30% and 70% over the test), volume 67% now (between 30% and 70% over the test).

## Bitcoin, Jul 2018 to Dec 2026

Holds Bitcoin or cash, never short, no borrowing. A buy and a sale together cost 0.51%, near what Indian exchanges charge.

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +43.2% | 42% | 1.06 | 54 | +4.5 (-23.8 to +36.5) |
| Same bots, equal votes, never learning | +35.6% | 48% | 0.96 | 66 | -1.7 (-30.5 to +29.7) |
| Only the models learn | +40.3% | 47% | 1.04 | 63 | +1.6 (-27.2 to +33.1) |
| Only the votes move | +46.7% | 42% | 1.12 | 50 | +6.9 (-20.8 to +38.0) |
| Chart bot alone | +47.9% | 40% | 1.13 | 49 | +8.0 (-18.5 to +38.7) |
| Volume bot alone | +20.6% | 60% | 0.67 | 107 | -13.8 (-44.5 to +19.8) |
| News bot alone | -6.0% | 72% | -0.00 | 113 | -40.3 (-77.2 to -1.0) |
| Holding Bitcoin | +23.3% | 77% | 0.65 |  |  |

**Since 2022 only:**

| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |
|---|---|---|---|---|---|
| **The team, learning** | +17.7% | 36% | 0.68 | 33 | +9.1 (-24.4 to +47.8) |
| Same bots, equal votes, never learning | +10.3% | 41% | 0.48 | 39 | +2.3 (-30.2 to +38.7) |
| Only the models learn | +16.7% | 33% | 0.67 | 36 | +7.9 (-25.4 to +46.0) |
| Only the votes move | +22.6% | 37% | 0.82 | 29 | +13.0 (-18.4 to +50.5) |
| Chart bot alone | +22.6% | 33% | 0.80 | 30 | +13.5 (-18.4 to +49.5) |
| Volume bot alone | -8.0% | 56% | -0.15 | 69 | -16.3 (-51.8 to +22.6) |
| News bot alone | -15.1% | 62% | -0.43 | 68 | -24.2 (-62.1 to +17.3) |
| Holding Bitcoin | -1.2% | 67% | 0.23 |  |  |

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
| 2026* | -5% | -14% | -49% |

The team closed 54 trades, 31% with a profit. The average winner made +45.3%, the average loser -4.6%.

- **Chart bot:** the new model won 1 of 89 contests. It now leans on: 30-day trend +24%, 120-day trend +22%, above 200-day average +19%, 10-day trend +19%, 60-day trend +15%.
- **Volume bot:** the new model won 0 of 89 contests. It now leans on: volume on up days, 10 days +33%, volume on up days, 20 days +33%, volume on up days, 50 days +33%.
- **News bot:** the new model won 7 of 85 contests. It now leans on: news tone, this week against this month +78%, news tone, this month against 4 months +22%.
- **Votes:** chart 32% now (between 17% and 70% over the test), volume 44% now (between 10% and 57% over the test), news 24% now (between 10% and 57% over the test).
- **Without the news bot** the team would have made +47.1% a year with a worst fall of 46%.
- **Tax in India changes the picture.** Every Bitcoin gain is taxed at 30% plus 4% cess and losses can't be set against it. After that, ₹1 traded by the team became ₹6.2, against ₹4.3 for holding and selling once at the end.

## Limits of this test

- Orders fill at the official opening price plus 0.10% for shares and 0.05% for Bitcoin. A share locked at its daily limit can't be bought, or sold if it is falling.
- Dividends are missing for shares the team held, while the index fund's price includes them. That counts against the team by about 1 point a year.
- Profit tax on shares (20% on gains within a year) is not counted. Active trading pays it far more often than holding does.
- Shares count from the day they have a year of history, so new listings are missing at first.
- Bitcoin news tone comes from GDELT (3,592 days). On some days it rests on few articles, so the bot uses medians.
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
