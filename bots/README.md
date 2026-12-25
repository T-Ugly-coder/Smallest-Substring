# Paper-trading bots

A small team of bots for Indian shares and Bitcoin. One reads charts, one reads volume, one reads news, and a final picker adds up
their votes. **Paper trades only:** no broker is connected and the code has no way to place an order. A test, not advice.

- **[Today's picks and results](TODAY.md)** (written during the night, normally before the market opens at 9:15 AM in India)
- [How they did on past prices](RESULTS.md)
- [The plan](PLAN.md)

## Reading the daily page

1. **Buy / Sell:** what the team does on paper at the next open: 9:15 AM for shares, 8:30 AM for Bitcoin.
2. **Team score:** from -100 to +100. Shares are compared with each other, so +90 means "near the top of the 200", not "will go up 90%".
3. **The table:** the team against just holding a Nifty 50 fund or Bitcoin, against the same bots without learning, and each bot alone.
   All start with ₹2,00,000 on paper and pay the same charges.
4. **Too early to tell / Ahead / Not shown to work:** the rule for this was fixed before the first trade. For shares it needs
   126 market days and 100 closed trades, for Bitcoin 365 days, and a lead that luck wouldn't explain.
   In the past test the team closed about 47 trades a year, so expect a verdict on shares after about two years, not weeks.

## How it learns

- **Votes** move every week towards the bots that did better lately after costs. At most 5 points a week, never under 10% or over 70%.
- **Models** retrain every four weeks, on three years of prices that end where the exam begins. A new model takes over only if it beats the old one on a year of
  days neither was trained on, by two standard errors.
- **The Indian news bot** is on trial with a 10% vote until it has 40 market days of its own.
- Every change is logged in [paper/learning.csv](paper/learning.csv).

It changes its own numbers, never its own code.

## Why a trade lost

Every closed trade of the team gets a row in [paper/reviews.csv](paper/reviews.csv), and the daily page shows the losses. A row says why it was bought, what each bot
thought, what the price did, the likely reason and what can be learned. Code works the reason out, by fixed rules tested in this order:

| Reason | When |
|---|---|
| Charges ate the result | the price itself didn't fall |
| The whole market fell | the average share on the list fell at least half as much |
| One bad day | a single day made at least half the fall and was three times a normal day. It says whether the news bot had bad news then |
| Ordinary ups and downs | the fall is within what is normal for that share over that time |
| Gave it back | it was well up first |
| The pick was wrong | none of the above |
| Unknown | the records don't show enough |

It is the likely reason, not proof. Learning uses only **warning signs that were visible before buying** (market below its 200-day average, price just jumped,
jumpier than most, news already bad), because causes only show afterwards. The team stops buying under a sign once trades with it did clearly worse: two standard errors, with
at least 20 trades on each side. On past prices no sign got that far, and acting on weaker evidence made shares slightly worse ([test](RESULTS.md)).

## On and off

- It runs by itself every night: `.github/workflows/paper-bots.yml`. GitHub starts scheduled jobs hours late and skips many, so the job is asked for
  every half hour from 12:47 AM to 8:47 AM India time, and the extra starts stop at once. If it still comes after 9:15 AM, the orders wait for the next open.
- To run it now: Actions, paper-bots, Run workflow. Choose `backtest` there to redo the test on past prices.
- To stop it: Actions, paper-bots, the "..." menu, Disable workflow.

## Files

| File | What it does |
|---|---|
| `sources.py` | downloads prices and news, all free and without keys |
| `panel.py` | lines up share prices, corrects splits and bonuses, picks the 200 most traded |
| `signals.py`, `news.py` | what each bot looks at |
| `learn.py` | retraining, contests and votes |
| `book.py` | the paper account, with every charge; the past-price test and the live run share it |
| `team.py` | puts the bots together |
| `review.py` | why a trade lost, and what that teaches |
| `due.py` | says if there is anything to do |
| `paper.py`, `page.py` | the daily run and its page |
| `backtest.py` | the test on past prices |
| `paper/` | the log: `trades.csv` closed trades, `reviews.csv` why each won or lost, `daily.csv` account values, `learning.csv` what changed, `state.json` open positions, `news_india.csv` and `tone.csv` news scores |

Prices: NSE end-of-day files and OKX. Bitcoin news tone: [GDELT](https://www.gdeltproject.org/). Headlines: Economic Times, Mint, BusinessLine,
Business Standard, Cointelegraph, Decrypt, Bitcoin Magazine. Raw prices are not stored in this repository.

`python -m pytest tests/test_bots.py` runs the checks.
