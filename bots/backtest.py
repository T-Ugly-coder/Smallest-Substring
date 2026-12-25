"""The test on past prices: replays the whole team day by day, learning included, and writes RESULTS.md."""
import numpy as np
import pandas as pd

from quant.stats import block_ci

from . import review, team
from .book import SHARES, replay

YEAR = {"shares": 248, "bitcoin": 365}
DAY = 86_400_000
LABEL = {"team": "**The team, learning**", "fixed": "Same bots, equal votes, never learning", "models": "Only the models learn", "votes": "Only the votes move",
         "chart": "Chart bot alone", "volume": "Volume bot alone", "news": "News bot alone"}


def summary(v, per_year):
    r = np.diff(v) / v[:-1]
    peak = np.maximum.accumulate(v)
    return {"yearly": 100 * ((v[-1] / v[0]) ** (per_year / len(r)) - 1), "total": 100 * (v[-1] / v[0] - 1), "worst": 100 * (1 - v / peak).max(),
            "sharpe": r.mean() / r.std() * np.sqrt(per_year) if r.std() else 0.0}


def edge(v, bench, dates, per_year, block_days=60):
    """Average yearly lead over the benchmark, in points, with a 95% range from resampling two-month blocks."""
    d = np.diff(v) / v[:-1] - np.diff(bench) / bench[:-1]
    ts = (dates[1:] - pd.Timestamp("1970-01-01")) // pd.Timedelta(milliseconds=1)
    m, lo, hi, p = block_ci(np.asarray(ts), d, block_days * DAY)
    k = 100 * per_year
    return m * k, lo * k, hi * k, p


def equal_slice(m):
    """The average share on the list that day, before any costs."""
    with np.errstate(all="ignore"):
        r = pd.DataFrame(m.close).ffill(limit=10).pct_change(fill_method=None).to_numpy()
    r = np.where(np.vstack([m.member[:1], m.member[:-1]]), r, np.nan)
    some = np.isfinite(r).any(1)
    out = np.zeros(len(r))
    out[some] = np.nanmean(r[some], 1)
    return np.cumprod(1 + out)


def after_crypto_tax(trades, capital, rate=0.312):
    """India taxes every Bitcoin gain at 30% plus 4% cess and lets no loss reduce it."""
    v = capital
    for t in trades:
        r = t["result_pct"] / 100
        v *= 1 + r - rate * max(0.0, r)
    return v / capital


def study(m):
    r = team.run(m)
    r.value["models"], r.trades["models"] = (lambda x: (x.value["team"], x.trades["team"]))(team.run(m, learn_votes=False, extras=False))
    r.value["votes"], r.trades["votes"] = (lambda x: (x.value["team"], x.trades["team"]))(team.run(m, learn_models=False, extras=False))
    return r


def table(m, r, since=None):
    """One line per version of the team, and per thing you could simply have held."""
    s, k = r.start + 1, YEAR[m.name]
    if since is not None:
        s = max(s, int(m.dates.searchsorted(pd.Timestamp(since))))
    dates = m.dates[s:]
    hold = m.bench_close[s:]
    name = "Holding a Nifty 50 fund" if m.name == "shares" else "Holding Bitcoin"
    rows = [(LABEL[b], r.value[b][s:], len([t for t in r.trades[b] if t["sold"] >= str(dates[0].date())])) for b in ("team", "fixed", "models", "votes", *r.bots)]
    rows.append((name, hold, None))
    if m.name == "shares":
        rows.append(("An equal slice of all 200 shares, no costs", equal_slice(m)[s:], None))
    out = ["| | Per year | Worst fall | Sharpe | Trades closed | Lead over holding, points a year (95% range) |", "|---|---|---|---|---|---|"]
    for label, v, n in rows:
        x = summary(v, k)
        lead = "" if v is hold else "{:+.1f} ({:+.1f} to {:+.1f})".format(*edge(v, hold, dates, k)[:3])
        out.append(f"| {label} | {x['yearly']:+.1f}% | {x['worst']:.0f}% | {x['sharpe']:.2f} | {'' if n is None else n} | {lead} |")
    return "\n".join(out)


def by_year(m, r):
    s = r.start + 1
    d = pd.DataFrame({"team": r.value["team"][s:], "fixed": r.value["fixed"][s:], "hold": m.bench_close[s:]}, index=m.dates[s:])
    if m.name == "shares":
        d["slice"] = equal_slice(m)[s:]
    e = d.groupby(d.index.year).last()
    c = 100 * (e / e.shift().fillna(d.iloc[0]) - 1)
    head = ["Year", "Team, learning", "Never learning", "Nifty 50 fund" if m.name == "shares" else "Bitcoin"] + (["Equal slice"] if m.name == "shares" else [])
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for y, row in c.iterrows():
        out.append(f"| {y}{'*' if y in (d.index[0].year, d.index[-1].year) else ''} | " + " | ".join(f"{v:+.0f}%" for v in row) + " |")
    return "\n".join(out)


def learning(m, r):
    out = []
    for b, (names, betas, log) in r.models.items():
        won = sum(x[3] for x in log)
        a, z = betas[0], betas[-1]
        k = np.argsort(-np.abs(z))
        now = ", ".join(f"{names[i]} {'+' if z[i] > 0 else '-'}{abs(z[i]) / np.abs(z).sum() * 100:.0f}%" for i in k)
        flipped = [names[i] for i in range(len(names)) if a[i] * z[i] < 0]
        out.append(f"- **{b.capitalize()} bot:** the new model won {won} of {len(log)} contests. It now leans on: {now}."
                   + (f" It learned the opposite of the common-sense direction for: {', '.join(flipped)}." if flipped else ""))
    v = r.votes[r.start:]
    out.append("- **Votes:** " + ", ".join(f"{b} {100 * v[-1, i]:.0f}% now (between {100 * v[:, i].min():.0f}% and {100 * v[:, i].max():.0f}% over the test)" for i, b in enumerate(r.bots)) + ".")
    return "\n".join(out)


def numbers(m, r, since=None):
    s, k = r.start + 1, YEAR[m.name]
    e = edge(r.value["team"][s:], m.bench_close[s:], m.dates[s:], k)
    f = edge(r.value["team"][s:], r.value["fixed"][s:], m.dates[s:], k)
    t = r.trades["team"]
    res = np.array([x["result_pct"] for x in t])
    days = np.array([(pd.Timestamp(x["sold"]) - pd.Timestamp(x["bought"])).days for x in t])
    return {"team": summary(r.value["team"][s:], k), "fixed": summary(r.value["fixed"][s:], k), "hold": summary(m.bench_close[s:], k), "edge": e, "learn": f,
            "trades": len(t), "wins": 100 * (res > 0).mean(), "win": res[res > 0].mean(), "loss": res[res <= 0].mean(), "days": np.median(days),
            "charges": sum(x["charges"] for x in t) / max(1e-9, sum(x["amount"] for x in t)) * 100, "from": m.dates[s], "to": m.dates[-1]}


FIRST = """The first full run used an easier exam: a new model took over if it scored better on the last 60 days (90 for Bitcoin).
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
so the figures below flatter the team a little, and only new days on paper can settle it."""


def _short(n, what):
    e, team_, hold = n["edge"], n["team"], n["hold"]
    sure = "more than luck would explain" if e[1] > 0 else "but luck could explain it" if e[0] > 0 else "so it did worse"
    return (f"- **{what}:** the team made {team_['yearly']:+.1f}% a year after costs against {hold['yearly']:+.1f}% for holding, {sure} "
            f"(lead {e[0]:+.1f} points a year, 95% range {e[1]:+.1f} to {e[2]:+.1f}). Its worst fall was {team_['worst']:.0f}% against {hold['worst']:.0f}%.")


def _learn(n, what):
    e = n["learn"]
    word = "helped" if e[1] > 0 else "hurt" if e[2] < 0 else "made no difference we can be sure of"
    return f"- **Did learning help with {what}?** It {word}: {e[0]:+.1f} points a year against never learning (95% range {e[1]:+.1f} to {e[2]:+.1f})."


def losses(m, r, what):
    x = review.study(m, r, team.RULES[m.name], replay)
    n = sum(map(len, x["count"].values()))
    s, k = r.start + 1, YEAR[m.name]
    out = [f"### {what}: {n} losing trades of {len(r.trades['team'])}\n", "| Likely reason | Trades | Share of losses | Average result |", "|---|---|---|---|"]
    out += [f"| {review.CAUSES[c]} | {len(v)} | {100 * len(v) / n:.0f}% | {np.mean(v):+.1f}% |" for c, v in sorted(x["count"].items(), key=lambda i: -len(i[1]))]
    out += ["", "| Warning sign seen before buying | Trades with it | Average result | Trades without it | Average result | Gap in standard errors |", "|---|---|---|---|---|---|"]
    out += [f"| {c[0].upper() + c[1:]} | {a} | {'' if not a else f'{av:+.1f}%'} | {b} | {bv:+.1f}% | {z:+.1f} |" for c, (a, av, b, bv, z) in x["signs"].items()]
    base = r.value["team"][s:]
    for name, words in (("strict", "Avoiding a sign once it is **clearly** worse (two standard errors, at least 20 trades)"), ("easy", "Avoiding a sign as soon as it **looks** worse (one standard error)")):
        v, trades, used = x["runs"][name]
        e = edge(v[s:], base, m.dates[s:], k)
        out.append(("\n" if name == "strict" else "") + f"- {words}: " + ("no sign ever got that far, so nothing changed." if not used else
                   f"{e[0]:+.1f} points a year against the team as it is (95% range {e[1]:+.1f} to {e[2]:+.1f}), {trades} trades."))
    return "\n".join(out) + "\n"


def report(shares, bitcoin, notes, tone, now):
    out, num, res = [], {}, {}
    for m in (shares, bitcoin):
        res[m.name] = study(m)
        num[m.name] = numbers(m, res[m.name])
    s, b = num["shares"], num["bitcoin"]
    no_news = team.run(team.Market(**{**{k: getattr(bitcoin, k) for k in ("name", "dates", "symbols", "open", "high", "low", "close", "member", "bench_open", "bench_close")},
                                      "features": {k: v for k, v in bitcoin.features.items() if k != "news"}}), extras=False) if "news" in bitcoin.features else None
    taxed, i = after_crypto_tax(res["bitcoin"].trades["team"], 1.0), res["bitcoin"].start + 1
    held = bitcoin.bench_close[-1] / bitcoin.bench_close[i]
    out += [f"# Test on past prices\n\nWritten by `python -m bots backtest` on {now:%d %b %Y}. Past prices only. Not a forecast and not advice.\n", "## In short\n",
            _short(s, "Indian shares"), _short(b, "Bitcoin"), _learn(s, "shares"), _learn(b, "Bitcoin"),
            "- **The Indian news bot is not in this test.** There is no free archive of old headlines per share, so it starts on trial with a 10% vote.",
            "- **Not a reason to use real money yet.** The bots follow patterns that are famous because they worked in the past, so any test on the past flatters them.\n",
            "## What was changed after seeing results\n", FIRST, "",
            f"## Indian shares, {s['from']:%b %Y} to {s['to']:%b %Y}\n",
            f"The 200 most traded NSE shares at each date, including those that later collapsed. {SHARES.slots} slots in a paper account of ₹2,00,000. "
            f"A buy and a sale together cost about {s['charges']:.2f}% of the trade (0.78% at ₹20,000 a position, less as the account grows). No interest on idle cash, no income tax.\n", table(shares, res["shares"]), "",
            "**Since 2022 only:**\n", table(shares, res["shares"], "2022-01-01"), "", "**Year by year** (* = part of a year):\n", by_year(shares, res["shares"]), "",
            f"The team closed {s['trades']} trades, {s['wins']:.0f}% with a profit. The average winner made {s['win']:+.1f}%, the average loser {s['loss']:+.1f}%, and half were held under {s['days']:.0f} days.\n",
            learning(shares, res["shares"]), "",
            f"## Bitcoin, {b['from']:%b %Y} to {b['to']:%b %Y}\n",
            f"Holds Bitcoin or cash, never short, no borrowing. A buy and a sale together cost {b['charges']:.2f}%, near what Indian exchanges charge.\n", table(bitcoin, res["bitcoin"]), "",
            "**Since 2022 only:**\n", table(bitcoin, res["bitcoin"], "2022-01-01"), "", "**Year by year** (* = part of a year):\n", by_year(bitcoin, res["bitcoin"]), "",
            f"The team closed {b['trades']} trades, {b['wins']:.0f}% with a profit. The average winner made {b['win']:+.1f}%, the average loser {b['loss']:+.1f}%.\n",
            learning(bitcoin, res["bitcoin"])]
    if no_news is not None:
        v = summary(no_news.value["team"][i:], 365)
        out.append(f"- **Without the news bot** the team would have made {v['yearly']:+.1f}% a year with a worst fall of {v['worst']:.0f}%.")
    out += [f"- **Tax in India changes the picture.** Every Bitcoin gain is taxed at 30% plus 4% cess and losses can't be set against it. After that, ₹1 traded by the team became "
            f"₹{taxed:.1f}, against ₹{(held - 0.312 * max(0, held - 1)):.1f} for holding and selling once at the end.\n",
            "## Why past trades lost, and whether that teaches anything\n",
            "The reason is worked out by code from prices alone here, by rules fixed beforehand. Causes only show afterwards, so the bots can learn only from signs that were visible before buying.\n",
            losses(shares, res["shares"], "Indian shares"), losses(bitcoin, res["bitcoin"], "Bitcoin"),
            "The daily run writes down every reason and uses the strict rule. The easy rule is not used.\n",
            "## Limits of this test\n",
            "- Orders fill at the official opening price plus 0.10% for shares and 0.05% for Bitcoin. A share locked at its daily limit can't be bought, or sold if it is falling.",
            "- Dividends are missing for shares the team held, while the index fund's price includes them. That counts against the team by about 1 point a year.",
            "- Profit tax on shares (20% on gains within a year) is not counted. Active trading pays it far more often than holding does.",
            "- Shares count from the day they have a year of history, so new listings are missing at first.",
            f"- Bitcoin news tone comes from GDELT ({len(tone):,} days). On some days it rests on few articles, so the bot uses medians.",
            f"- {len(notes)} price gaps had no announcement behind them. Each was treated as a split only if it had the size of one.\n",
            "<details><summary>Those gaps</summary>\n", *[f"- {n}" for n in notes], "\n</details>\n"]
    return "\n".join(out)
