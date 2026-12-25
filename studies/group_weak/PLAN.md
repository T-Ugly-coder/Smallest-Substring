# Plan: a limit per group, and fewer buys in a weak market

Written 25 Dec 2026, before any result of these rules was seen. Paper test on past prices only.
The live bots, `main` and `bots/paper` are not touched.

## The two rules

**A. Limit per group.** At most **2** of the 10 shares may come from one group of related shares.
- Groups come from prices, not from sector labels. Today's labels applied to 2018 would be looking ahead.
- Every 20 sessions, when the bots refresh their list of 200 shares, take each share's daily moves over the last 250
  sessions, subtract the average move of the list that day, and join shares that move together
  (Ward clustering on the correlations) until **20** groups are left.
- A buy that would be the third from its group is skipped and the next best share takes the place.
  Nothing already held is sold because of the rule.

**B. Weak market.** The market is weak when the Nifty 50 fund (NIFTYBEES) closes below its **200-session** average.
- While it is weak, new buys stop once **5** of the 10 places are filled. The rest stays in cash. Nothing is sold because of the rule.

**C. Both together.**

The rules act on the final picker only. Scores, votes, learning, costs and fills stay exactly as in `bots/`.

## Compared with

The bots as they are now, and holding the Nifty 50 fund. January 2018 to 24 December 2026, after costs.

## What counts as a yes

Compared with the present bots, a rule must pass all of these:
1. **Whole period:** better Sharpe (return for the ups and downs taken), a smaller worst fall, and at most 1 point a year less return.
2. **Both halves:** better Sharpe in 2018-2021 and again in 2022-2026.
3. **Nearby settings:** at least two thirds of them have a better Sharpe than the present bots.
4. **Double costs:** still a better Sharpe when every charge is doubled on both sides.
5. **Not luck:** all three of
   - resampling two-month blocks: chance of no real Sharpe gain under 5%, after correcting for three rules tried (Holm);
   - fakes: beats 95% of 300 fake versions. For A, groups of the same sizes with shares shuffled between them. For B, the weak spells moved to other dates;
   - shaken paths: with each share made unavailable at random 10% of the time, the same way for both sides, it wins at least 80% of 200 runs.

Passing 1 to 4 but not 5 is "looks useful, but may be luck" and means no for now.

## Nearby settings, all reported

- A: groups 12, 20, 30 with limits 1, 2, 3; also 125 and 500 sessions of history.
- B: averages of 100, 200, 300 sessions with 3, 5, 7 places; also 0 places at 200 sessions; also "fewer than half of the 200 shares are above their own 200-session average" in place of the fund.
- C: limits 1, 2, 3 with 3, 5, 7 places.

The main settings above are the answer, whatever the others show. No nearby setting gets picked as a winner.

## Extra checks, not part of the yes or no

- The same rules on the "never learning" and "chart alone" scores.
- Idle cash earning 5% a year on every side, because B holds more cash.
- Rule A with NSE's present industry labels. This looks ahead, so it is only a check that the price-made groups behave like real sectors.
- What each rule would do to the 10 buys planned for Monday 28 December.

## Known beforehand

- Every year here was already used by earlier tests of these bots, so no year is truly unseen. The two halves are a check, not proof.
- An earlier study already showed that trades bought with the market under its 200-day average made +4.4% on average against +5.6% for the rest,
  a gap that luck explains. So B is not a blind guess, and that figure points to a small effect.
