# Plan: a team of paper-trading bots

Written before the build. Paper trades only: no broker is connected and no order is ever placed.
Everything runs on GitHub. Nothing runs on a laptop, and no paid AI is used.

## 1. Where the data comes from

Checked from GitHub's own servers on 22 Dec 2026.

| What | Source | Works from GitHub? |
|---|---|---|
| Indian share prices, volume, delivery % | NSE's official end-of-day file | Yes, 2017 to yesterday (delivery % from Oct 2019) |
| Nifty 50 | NIFTYBEES, the oldest Nifty 50 fund, in the same NSE file | Yes |
| Bitcoin price and volume | OKX | Yes |
| Indian market news | Economic Times, Mint, BusinessLine, Business Standard feeds | Yes |
| Bitcoin news | Cointelegraph, Decrypt, Bitcoin Magazine feeds | Yes |
| Tone of world news about Bitcoin, day by day since 2017 | GDELT | Yes, slow |
| Yahoo Finance | | **No**, refuses GitHub |
| Moneycontrol | | **No**, refuses GitHub |
| CoinDesk | | **No**, refuses GitHub |

What free data can't give: live intraday NSE prices, and an archive of old headlines per Indian share.

## 2. What each bot does

| Bot | Indian shares | Bitcoin |
|---|---|---|
| **Chart** | trend over 1 to 12 months, distance from the yearly high, recent dips, how jumpy the price is | trend over 10 to 200 days |
| **Volume** | unusual turnover, whether volume comes on up days or down days, share of volume taken for delivery | whether volume comes on up days or down days |
| **News** | good or bad words in today's headlines about the company | whether world news about Bitcoin is turning better or worse |
| **Final picker** | adds up the votes, holds up to 10 shares | adds up the votes, holds Bitcoin or cash |

It looks at the 200 most traded NSE shares, chosen again every month from what was traded *at that time*, so
past tests can't cheat by knowing which companies did well later.

A pick made at about 6:50 AM India time is filled at that day's 9:15 AM opening price. A Bitcoin pick is filled
at 8:30 AM India time. The bots never use a price that wasn't known when the pick was made.

## 3. How it learns

It changes its own numbers. It never rewrites its own code.

1. **Votes move weekly.** Each bot runs a small paper book of its own. Bots whose book did better lately, after costs, get more say.
2. **Models retrain every four weeks** on the last three years.
3. **A new model must win its place.** It is trained without the latest year, then both old and new are
   graded on that year. The new one takes over only if it is better by two standard errors.
   *(Changed after the first test. The plan first said three months and any better score, and that made results worse. See RESULTS.md.)*
4. **Limits, so it doesn't chase noise.** No bot goes under 10% or over 70% of the vote, and a vote moves at most
   5 points a week. Models start from a common-sense setting and need evidence to move away from it.
5. **The Indian news bot starts with a small 10% vote**, because old headlines aren't available to test it on. It keeps that
   vote until it has 40 trading days of its own calls, then earns or loses it like the others.

6. **Losses get a reason** *(added 25 Dec 2026)*. Each losing trade is written up with its likely cause. A warning sign seen before buying is avoided only once
   trades with it did clearly worse.

Every change of vote or model goes in a log with the reason.

## 4. How we judge it

**Past prices first.** The whole thing, learning included, is replayed day by day on past data with all costs, and compared with:
- the same bots with fixed, equal votes that never learn (does learning help at all?)
- each bot alone
- simply holding the Nifty 50, an equal slice of the same 200 shares, or Bitcoin

These rules are fixed before that test. Anything changed after seeing results is listed in the results file.

**Then live on paper.** The same comparisons run every day. The page says "too early to tell" until there are at least
6 months *and* 100 closed trades in shares. For Bitcoin, which trades rarely, it is 12 months. After that it counts as working only if it beats simply holding, after costs,
by more than luck would explain (95% range above zero). Until then no result is a reason to use real money.

**Costs counted:** for shares, brokerage, STT, stamp duty, exchange fees, GST, the depository fee and slippage.
For Bitcoin, exchange fee and slippage. Income tax is left out and noted.

## 5. How it runs

- One GitHub job a day, a few minutes long, beside the recorder. It never touches the recorder's files.
- It writes a page, `bots/TODAY.md`, with today's picks, open trades, results so far and what the bots learned.
- Nothing runs on a schedule until the pull request is merged. To stop it: Actions tab, "paper-bots", Disable workflow.
