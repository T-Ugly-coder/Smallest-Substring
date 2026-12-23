"""python -m bots            the daily paper run
python -m bots backtest   the test on past prices, rewrites RESULTS.md"""
import datetime as dt
import os
import sys
import traceback

import pandas as pd

from . import backtest, news, page, panel, paper, sources, team

HERE = os.path.dirname(os.path.abspath(__file__))


def saved_tone():
    f = os.path.join(paper.HOME, "tone.csv")
    return pd.read_csv(f, index_col=0, parse_dates=True).iloc[:, 0] if os.path.exists(f) else None


def get_shares(now):
    today = pd.Timestamp(now).tz_convert(sources.IST).date()
    raw, failed = sources.nse_days(today)
    names = sources.nse_names()
    p = panel.build(raw, sources.corporate_actions(today), names)
    if (pd.Timestamp(today) - p.dates[-1]).days > 6:
        raise RuntimeError(f"newest NSE prices are from {p.dates[-1]:%d %b}")
    return p, names, [f"NSE {x}" for x in failed]


def get_bitcoin(now):
    ms = int(now.timestamp() * 1000)
    day, hour = sources.btc_candles("1Dutc", ms), sources.btc_candles("1H", ms)
    tone, notes = sources.news_tone(now.date(), saved_tone())
    if (now.timestamp() * 1000 - day.ts.iloc[-1]) > 3 * 86_400_000:
        raise RuntimeError("newest Bitcoin prices are over a day old")
    return day, hour, tone, notes


def score_news(now, p, names, old):
    """Today's headline scores. A second run on the same day keeps the first one's."""
    run, last = str(pd.Timestamp(now).tz_convert(sources.IST).date()), str(p.dates[-1].date())
    if old is not None and (old.run == run).any():
        return [], []
    heads, notes = sources.headlines(sources.INDIA_FEEDS, now)
    try:
        filings = sources.nse_filings(now)
    except Exception as e:
        filings, notes = [], notes + [f"NSE filings: {e!r}"[:120]]
    pick = p.symbols[p.member[-1]]
    s = news.score_shares(heads, filings, names["names"], pick)
    rows = [{"date": last, "run": run, "symbol": k, "score": round(v, 3), "items": n, "title": page.clean(t)} for k, (v, n, t) in sorted(s.items())]
    return rows, notes


def daily(now, again=False):
    os.makedirs(paper.HOME, exist_ok=True)
    state, today = paper.read("state.json"), str(now.date())
    done = state.setdefault("done", {})
    if not again and all(done.get(k) == today for k in ("shares", "bitcoin")):
        print("Both markets are done for today.")
        return
    problems, markets, results, books, all_news, tone_now, heads = [], {}, {}, {}, [], None, []

    try:
        p, names, notes = get_shares(now)
        old = paper.read("news_india.csv")
        rows, more = score_news(now, p, names, old)
        paper.append("news_india.csv", rows)
        log = paper.read("news_india.csv")
        all_news = [] if log is None else log.to_dict("records")
        m = team.shares_market(p, log)
        r = team.run(m)
        books["shares"], _ = paper.step(m, r, state, now, changes=names["changes"])
        paper.learned(m, r, state)
        markets["shares"], results["shares"] = m, r
        problems += notes + more
        if not notes:           # a day's file was missing: a holiday, or worth the second try
            done["shares"] = today
    except Exception as e:
        traceback.print_exc()
        problems.append(f"Indian shares were skipped: {e}"[:200])

    try:
        day, hour, tone, notes = get_bitcoin(now)
        if len(tone):
            tone.round(4).to_csv(os.path.join(paper.HOME, "tone.csv"), header=["tone"], index_label="date", lineterminator="\n")
            tone_now = (tone.iloc[-5:].mean(), tone.iloc[-30:].mean())
        m = team.btc_market(day, hour, tone)
        r = team.run(m)
        books["bitcoin"], _ = paper.step(m, r, state, now)
        paper.learned(m, r, state)
        markets["bitcoin"], results["bitcoin"] = m, r
        heads, more = sources.headlines(sources.BTC_FEEDS, now)
        problems += notes + more
        done["bitcoin"] = today
    except Exception as e:
        traceback.print_exc()
        problems.append(f"Bitcoin was skipped: {e}"[:200])

    paper.write_state(state)
    text = page.make(now, markets, results, books, state, all_news, tone_now, heads, problems)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)
    if not markets:
        sys.exit("Neither market could be read.")


def main():
    now = dt.datetime.now(dt.timezone.utc)
    if "backtest" in sys.argv[1:]:
        p, _, notes = get_shares(now)
        day, hour, tone, more = get_bitcoin(now)
        text = backtest.report(team.shares_market(p), team.btc_market(day, hour, tone), p.notes, tone, now)
        with open(os.path.join(HERE, "RESULTS.md"), "w") as f:
            f.write(text)
        print(text, *notes, *more, sep="\n")
    else:
        daily(now, again="again" in sys.argv[1:])


if __name__ == "__main__":
    main()
