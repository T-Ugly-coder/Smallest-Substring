"""The test on past prices: replays the whole team day by day, learning included, and writes RESULTS.md."""
import numpy as np
import pandas as pd

from quant.stats import block_ci

from . import team
from .book import SHARES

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
