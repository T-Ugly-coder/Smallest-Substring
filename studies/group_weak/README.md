# Test: a limit per group, and fewer buys in a weak market

Run 25 Dec 2026 on past prices, January 2018 to 24 December 2026, after costs. The rules and the pass marks were written first, in `PLAN.md`.
The live bots were not changed.

## Answer

- **A. At most 2 shares from one group: no.** It ended level with the present bots. Which one came out ahead was close to a coin toss.
- **B. Fill only half the places when the market is weak: no.** It cost about 5 points a year and did not make the worst fall smaller.
- **C. Both together: no.** Worse than the present bots.

| | Per year | Worst fall | Sharpe | Lead over present bots, points a year (95% range) | Lead over the fund (95% range) |
|---|---|---|---|---|---|
| The bots as they are now | +19.9% | 44% | 0.94 | | +8.7 (-2.4 to +20.6) |
| A. Limit of 2 per group | +20.4% | 42% | 0.96 | +0.4 (-4.4 to +5.0) | +9.1 (-1.3 to +19.9) |
| B. Half the places in a weak market | +14.5% | 44% | 0.77 | -4.9 (-9.4 to -0.4) | +3.8 (-6.4 to +14.7) |
| C. Both together | +16.9% | 41% | 0.86 | -2.8 (-8.4 to +2.7) | +5.9 (-3.7 to +16.3) |
| Holding a Nifty 50 fund | +11.3% | 36% | 0.79 | | |

Even the present bots' lead over the fund can still be luck, because its range goes below zero.

## The five pass marks

| | A | B | C |
|---|---|---|---|
| 1. Better over the whole period | pass | fail | fail |
| 2. Better in both halves (Sharpe) | **fail**: 1.06 against 1.17, then 0.87 against 0.74 | fail | fail |
| 3. Two thirds of nearby settings better | pass, 7 of 10 | fail, 3 of 10 | fail, 1 of 8 |
| 4. Better with charges doubled | pass, barely | fail | fail |
| 5. Not luck | **fail** | fail | fail |

Luck, in detail:

| | A | B | C |
|---|---|---|---|
| Chance of no real gain in Sharpe (before correcting for three tries) | 41% | 97% | 72% |
| Beats this share of 300 fake versions (95% needed) | 73% | 10% | 44% |
| Wins this share of 200 shaken runs (80% needed) | 57% | 0.5% | 27% |

In the shaken runs, A changed the return by +0.1 points and the worst fall by +0.45 points (slightly deeper) in the middle case.
So the smaller worst fall in the main table is not something to count on.

## Why they did not help (the figures are measured, the reasons are my reading of them)

- **A:** the bots do crowd: on 26% of days they held 4 or more shares from one group. The limit cut that to 7%, but the shares that
  came in instead were lower in the ranking, and big falls probably hit all groups together.
- **B:** the market was "weak" on 24% of days, in 37 spells. With half the places empty the bots seem to have missed rebounds: 2020 made +13% instead of +30%.

## How groups were made without looking ahead

Every 20 sessions, from the last 250 sessions of prices only, 200 shares are sorted into 20 groups that move together.
No sector label is used, because today's labels applied to 2018 would be looking ahead.
The groups make sense: in the newest set, 48% of pairs in one group share an NSE industry, against 11% of all pairs. The pharma group has 15 names.

## Versions tried

31 with the two rules: 3 main ones and 28 nearby settings. All are in `results-main.txt`. The three main ones were fixed beforehand and are the answer.

One extra check used NSE's present industry names in place of price-made groups: +23.5% a year, worst fall 42%, lead over present bots
+2.9 (-1.0 to +6.7). It is the best figure here, but it looks ahead, it was not one of the rules, and luck still explains it. It is a lead at most.

On other scores the group limit did worse: -1.0 points a year on the "never learning" scores and -2.4 on the chart bot alone.

## Monday 28 December

- **A** would swap 3 of the 10 planned buys: BIOCON, TORNTPHARM and LENSKART out; ABB, ACUTAAS and SONACOMS in.
  ACUTAAS is also a healthcare company by NSE's label, though its price moves with industrial shares.
- **B** changes nothing. The market is not weak: the Nifty 50 fund is 5.6% above its 200-session average.
- **C** gives the same list as A.

The 10 buys worked out here are the same as the saved plan, in the same order.

## Limits

- Every year here was already used by earlier tests of these bots, so no part of it is truly unseen.
- An earlier study had already shown that trades bought in a weak market did about as well as the rest, so B was not a blind guess.
- Dividends on shares held and income tax are left out, as in the bots' own test.

## Files

- `PLAN.md`: rules and pass marks, written first
- `rules.py`: the two rules. `study.py`: the test. `test_rules.py`: checks that nothing looks ahead and that with no rule it equals the bots' own code
- `group-weak-study.yml`: how it runs on GitHub, because Indian prices can only be fetched there
- `results-main.txt`, `results-shaken.txt`, `results-fakes.txt`: full output

The same code is on the branch `group-weak-market-test`. It is not merged and nothing runs it on a schedule.
