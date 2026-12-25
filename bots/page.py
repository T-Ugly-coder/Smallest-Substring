"""Writes TODAY.md, the page to read each morning."""
import os

import numpy as np
import pandas as pd

from quant.stats import block_ci

from . import paper
from .sources import IST
from .team import RULES

NAMES = {"team": "**The team**", "fixed": "Same bots, equal votes, never learning", "chart": "Chart bot alone", "volume": "Volume bot alone",
         "news": "News bot alone", "holding": "Just holding"}


def clean(text):
    """Headlines come from outside: keep them as plain words that can't form links, tags or table cells."""
    return "".join(c for c in str(text) if c.isprintable() and c not in "|<>[]()`*_#!\\@").replace("http", "").replace("www.", "")[:140]


def money(v):
    s, n = f"{abs(v):.0f}", ""
    if len(s) > 3:
        head, n = s[:-3], "," + s[-3:]
        while len(head) > 2:
            head, n = head[:-2], "," + head[-2:] + n
        s = head + n
    return ("-" if v < 0 else "") + "₹" + s


def verdict(market, daily, trades):
    """The rule from PLAN.md, fixed before the first trade."""
    d = daily[daily.market == market].pivot(index="date", columns="book", values="value") if daily is not None else pd.DataFrame()
    n = 0 if trades is None else int(((trades.market == market) & (trades.book == "team")).sum())
    days, need = len(d.dropna(subset=["holding"])) if "holding" in d else 0, (126, 100) if market == "shares" else (365, 0)
    if days < need[0] or n < need[1]:
        return (f"**Too early to tell.** {days} of {need[0]} days" + (f" and {n} of {need[1]} closed trades" if need[1] else "") + " so far. Not a reason to use real money.")
    d = d.dropna(subset=["holding", "team"])
    lead = (d.team.pct_change() - d.holding.pct_change()).dropna()
    ts = (pd.to_datetime(lead.index) - pd.Timestamp("1970-01-01")) // pd.Timedelta(milliseconds=1)
    m, lo, hi, _ = block_ci(np.asarray(ts), lead.to_numpy(), 30 * 86_400_000)
    k = 100 * (248 if market == "shares" else 365)
    if lo > 0:
        return f"**Ahead of holding by more than luck explains:** {m * k:+.1f} points a year (95% range {lo * k:+.1f} to {hi * k:+.1f})."
    return f"**Not shown to work.** Lead over holding {m * k:+.1f} points a year, but the 95% range is {lo * k:+.1f} to {hi * k:+.1f}, which includes zero."


def standings(market, state, daily, trades):
    cap, s = RULES[market].capital, state[market]
    out = [f"| Paper account of {money(cap)} | Worth now | Since start | Closed trades | Won |", "|---|---|---|---|---|"]
    d = None if daily is None else daily[daily.market == market]
    for b in ["team", "holding", "fixed", *[k for k in s["books"] if k not in ("team", "fixed")]]:
        v = cap if d is None or not (d.book == b).any() else float(d[d.book == b].value.iloc[-1])
        t = None if trades is None else trades[(trades.market == market) & (trades.book == b)]
        n = 0 if t is None else len(t)
        won = f"{100 * (t.profit > 0).mean():.0f}%" if n else ""
        name = NAMES.get(b, b)
        if b == "holding":
            name, n = "Just holding " + ("a Nifty 50 fund" if market == "shares" else "Bitcoin"), ""
        out.append(f"| {name} | {money(v)} | {100 * (v / cap - 1):+.1f}% | {n} | {won} |")
    return "\n".join(out)


def make(now, markets, results, books, state, news, tone_now, heads, problems, home=paper.HOME):
    trades, daily, learned = paper.read("trades.csv", home), paper.read("daily.csv", home), paper.read("learning.csv", home)
    ist = pd.Timestamp(now).tz_convert(IST)
    L = [f"# Paper trades, {ist:%A %d %B %Y}", "",
         f"Written {ist:%H:%M} India time by code on GitHub. Paper only: nothing was bought or sold. A test, not advice.", ""]
    if problems:
        L += ["**Problems today:**", *[f"- {clean(p)}" for p in problems], ""]

    if "shares" in markets:
        m, r, b = markets["shares"], results["shares"], books["shares"]["team"]
        day = str(m.dates[-1].date())
        L += [f"## Indian shares, for the next market open (prices up to {m.dates[-1]:%d %b})", ""]
        if b.buys:
            L += ["**Buy** (paper), at the opening price:", "", "| Share | Last price | Team score | Chart | Volume | News | Why |", "|---|---|---|---|---|---|---|"]
            for k in b.buys:
                j = m.col[k]
                sc = {x: 200 * r.score[x][-1, j] for x in r.score}
                L.append(f"| {k} | ₹{m.close[-1, j]:,.2f} | {sc['team']:+.0f} | {sc['chart']:+.0f} | {sc['volume']:+.0f} | " + (f"{sc['news']:+.0f}" if "news" in sc else "") + f" | {paper.reasons(m, r, k)} |")
            L += ["", "Scores run from -100 to +100.", ""]
        if b.sells:
            L += ["**Sell** (paper), at the opening price:", "", *[f"- {k}: {why}" for k, why in b.sells.items()], ""]
        if not b.buys and not b.sells:
            L += ["Nothing to buy or sell. The team keeps what it holds.", ""]
        if b.pos:
            L += ["**Holding now:**", "", "| Share | Bought | At | Now | Result so far, before selling costs |", "|---|---|---|---|---|"]
            for p in sorted(b.pos.values(), key=lambda p: p.entry / p.last):
                L.append(f"| {p.symbol} | {p.entry_day} | ₹{p.entry:,.2f} | ₹{p.last:,.2f} | {100 * (p.last / p.entry - 1 - p.paid / (p.qty * p.entry)):+.1f}% |")
            L.append("")
        L += [standings("shares", state, daily, trades), "", verdict("shares", daily, trades), ""]
        today = [n for n in news if n["date"] == day and n["title"]]
        if today:
            mine = set(b.buys) | set(b.pos)
            today.sort(key=lambda n: (n["symbol"] not in mine, -abs(n["score"])))
            L += ["**News the bot counted** (the shares above first):", "", *[f"- {n['symbol']} {n['score']:+.2f}: {clean(n['title'])}" for n in today[:8]], ""]

    if "bitcoin" in markets:
        m, r, b = markets["bitcoin"], results["bitcoin"], books["bitcoin"]["team"]
        sc = r.score["team"][-1, 0]
        act = "**Buy** (paper) at 8:30 AM" if b.buys else "**Sell** (paper) at 8:30 AM, then stay in cash" if b.sells else "**Keep holding**" if b.pos else "**Stay in cash**"
        L += [f"## Bitcoin (${m.close[-1, 0]:,.0f} at the last daily close)", "",
              f"{act}. Team score {100 * sc:+.0f} of 100: " + ", ".join(f"{x} {100 * r.score[x][-1, 0]:+.0f}" for x in r.bots) + ". It buys above +10 and sells below 0.", "",
              standings("bitcoin", state, daily, trades), "", verdict("bitcoin", daily, trades), ""]
        if tone_now is not None:
            L += [f"World news about Bitcoin has a tone of {tone_now[0]:+.2f} this week against {tone_now[1]:+.2f} this month (higher is better).", ""]
        if heads:
            L += ["Latest headlines, shown for you and not used in the score:", "", *[f"- {clean(h['title'])}, {h['source']}" for h in heads[:3]], ""]

    L += ["## Why losing trades lost", ""]
    rev = paper.read("reviews.csv", home)
    lost = None if rev is None else rev[rev.cause != "won"]
    if lost is None or not len(lost):
        L += ["No losing trade has closed yet. Each one will get its likely reason here.", ""]
    else:
        L += ["Worked out by code from prices, votes and headlines, so it's the likely reason and not proof.", "",
              "| Share | Result | Likely reason | What happened | Lesson |", "|---|---|---|---|---|",
              *[f"| {x.symbol}, {x.sold} | {float(x.result_pct):+.1f}% | {x.cause} | {x.what_happened} | {x.lesson} |" for x in lost.iloc[::-1].head(8).itertuples()], "",
              f"**All {len(lost)} losses so far:** " + "; ".join(f"{k[0].lower() + k[1:]}: {n}" for k, n in lost.cause.value_counts().items()) + ".", ""]
    if learned is not None:
        L += ["## What the bots learned lately", "", "| Date | Market | What | Detail |", "|---|---|---|---|",
              *[f"| {x.date} | {x.market} | {x.what} | {x.detail} |" for x in learned.iloc[::-1].head(8).itertuples()], ""]
    if trades is not None and (trades.book == "team").any():
        L += ["## Last closed trades", "", "| Share | Bought | Sold | Result after costs | Index over the same days | Why sold |", "|---|---|---|---|---|---|",
              *[f"| {x.symbol} | {x.bought} at {float(x.buy_price):,.2f} | {x.sold} at {float(x.sell_price):,.2f} | {float(x.result_pct):+.1f}% | {float(x.index_pct):+.1f}% | {x.why} |"
                for x in trades[trades.book == "team"].iloc[::-1].head(10).itertuples()], ""]
    L += ["[How it works](README.md) · [Plan](PLAN.md) · [Test on past prices](RESULTS.md) · [All paper trades](paper/trades.csv) · [Why each trade won or lost](paper/reviews.csv) · [Everything learned](paper/learning.csv)", ""]
    text = "\n".join(L)
    with open(os.path.join(os.path.dirname(home), "TODAY.md"), "w") as f:
        f.write(text)
    return text
