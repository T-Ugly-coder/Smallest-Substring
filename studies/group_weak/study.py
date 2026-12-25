"""python -m studies.group_weak.study      runs every test in PLAN.md and prints the tables. Saves nothing to the repository."""
import datetime as dt
import io
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd

from bots import paper, sources, team
from bots.__main__ import get_shares
from bots.backtest import YEAR, edge, summary
from bots.book import SHARES, replay
from quant.stats import holm

from . import rules as R

K, SPLIT = YEAR["shares"], "2022-01-01"
MAIN = {"A": dict(k=20, look=250, limit=2), "B": dict(avg=200, places=5), "C": dict(k=20, look=250, limit=2, avg=200, places=5)}
NAME = {"now": "The bots as they are now", "A": "A. Limit of 2 per group", "B": "B. Half the places in a weak market", "C": "C. Both together", "fund": "Holding a Nifty 50 fund"}
FAKES, SHAKES, DRAWS = 300, 200, 5000
PART = os.environ.get("PART", "all")      # "main", "shake" or "fake" runs one third, so three machines can share the work
G = {}      # what the worker processes share


def double(value, buy):
    return 2 * SHARES.charges(value, buy)


def nearby():
    a = [dict(k=k, look=250, limit=n) for k in (12, 20, 30) for n in (1, 2, 3)] + [dict(k=20, look=x, limit=2) for x in (125, 500)]
    b = [dict(avg=n, places=p) for n in (100, 200, 300) for p in (3, 5, 7)] + [dict(avg=200, places=0), dict(avg="breadth", places=5)]
    c = [dict(k=20, look=250, limit=n, avg=200, places=p) for n in (1, 2, 3) for p in (3, 5, 7)]
    return {r: [v for v in vs if v != MAIN[r]] for r, vs in (("A", a), ("B", b), ("C", c))}


def job(x):
    """One replay. x: (label, settings, extras) -> value, trades, places held, cash share."""
    label, v, e = x
    m, start = G["m"], G["start"]
    g = G["groups"][v["k"], v["look"]] if "k" in v else None
    w = G["weak"][v["avg"]] if "avg" in v else None
    if "sector" in v:
        g = G["sector"]
    if "fake" in e:
        rng = np.random.default_rng(e["fake"])
        if g is not None:
            g = R.shuffled(g, rng)
        if w is not None:
            w = w.copy()
            w[start:] = np.roll(w[start:], int(rng.integers(60, len(w) - start - 60)))
    out = np.random.default_rng(10_000 + e["shake"]).random(m.close.shape) < 0.10 if "shake" in e else None
    book = replace(SHARES, charges=double) if e.get("double") else SHARES
    val, tr, held, cash = R.run(m, G["score"][e.get("score", "team")], book, start, g, v.get("limit"), w, v.get("places", 10), out, e.get("interest", 0.0))
    full = "full" in e
    return label, val[start + 1:], len(tr), (tr, held, cash) if full else None


def sharpe(v):
    r = np.diff(v) / v[:-1]
    return r.mean() / r.std() * np.sqrt(K)


def chance(v, base, seed=1, block=60):
    """Chance that the true Sharpe gain is zero or less, and a 95% range for the gain. Two-month blocks, both sides resampled together."""
    a, b = np.diff(v) / v[:-1], np.diff(base) / base[:-1]
    rng, n = np.random.default_rng(seed), len(a)
    i = (rng.integers(0, n, (DRAWS, n // block + 1))[:, :, None] + np.arange(block)).reshape(DRAWS, -1)[:, :n] % n
    s = lambda x: x[i].mean(1) / x[i].std(1) * np.sqrt(K)  # noqa: E731
    d = s(a) - s(b)
    return float((d <= 0).mean()), *np.percentile(d, [2.5, 97.5])


def row(name, v, dates, base, fund, n):
    s = summary(v, K)
    f = lambda e: f"{e[0]:+.1f} ({e[1]:+.1f} to {e[2]:+.1f})"  # noqa: E731
    return (f"| {name} | {s['yearly']:+.1f}% | {s['worst']:.1f}% | {s['sharpe']:.2f} | {'' if n is None else n} | "
            f"{'' if v is base else f(edge(v, base, dates, K))} | {'' if v is fund else f(edge(v, fund, dates, K))} |")


HEAD = "| | Per year | Worst fall | Sharpe | Trades | Lead over present bots, points a year (95%) | Lead over fund (95%) |\n|---|---|---|---|---|---|---|"


def sector_table(symbols):
    for u in ("https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv", "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"):
        try:
            d = pd.read_csv(io.BytesIO(sources.get(u, tries=2)))
            d.columns = d.columns.str.strip()
            return dict(zip(d["Symbol"].str.strip(), d["Industry"].str.strip())), u.rsplit("/", 1)[1]
        except Exception as e:
            print("no industry list:", repr(e)[:120], file=sys.stderr)
    return {}, None


def same_sector(g, who, ind):
    """Of pairs in one price-made group, how many share NSE's present industry label, against all pairs."""
    lab = np.array([ind.get(s, "") for s in who])
    ok = lab != ""
    lab, g = lab[ok], g[ok]
    up = np.triu(np.ones((len(g), len(g)), bool), 1)
    same, one = lab[:, None] == lab, g[:, None] == g
    return 100 * same[up & one].mean(), 100 * same[up].mean(), ok.sum()


def fakes(say, V):
    say("## Fake rules\n")
    for n in MAIN:
        real, s = summary(V(n, "main"), K), [summary(V(n, "fake", i), K) for i in range(FAKES)]
        x = {k: np.array([q[k] for q in s]) for k in ("sharpe", "yearly", "worst")}
        say(f"{n}: real Sharpe {real['sharpe']:.3f} beats {100 * (real['sharpe'] > x['sharpe']).mean():.1f}% of fakes; fakes middle {np.median(x['sharpe']):.3f}, "
            f"5-95% {np.percentile(x['sharpe'], 5):.3f} to {np.percentile(x['sharpe'], 95):.3f}, middle return {np.median(x['yearly']):+.1f}%, middle worst fall {np.median(x['worst']):.1f}%; "
            f"real worst fall smaller than {100 * (real['worst'] < x['worst']).mean():.0f}% of fakes")
    say("")


def shaken(say, V):
    say("## Shaken paths\n")
    get = lambda q: np.array([[(s := summary(V(q, "shake", i), K))["sharpe"], s["yearly"], s["worst"]] for i in range(SHAKES)])  # noqa: E731
    now = get("now")
    say(f"Present bots: middle {np.median(now, 0).round(2)} (Sharpe, % a year, worst fall), 5-95%: return {np.percentile(now[:, 1], [5, 95]).round(1)}, worst fall {np.percentile(now[:, 2], [5, 95]).round(1)}")
    for n in MAIN:
        a = get(n)
        d = a - now
        say(f"{n}: better Sharpe in {100 * (d[:, 0] > 0).mean():.1f}%, higher return in {100 * (d[:, 1] > 0).mean():.0f}%, smaller worst fall in {100 * (d[:, 2] < 0).mean():.0f}%. "
            f"Middle {np.median(a, 0).round(2)}, change {np.median(d, 0).round(2)}, 5-95% of the change in return {np.percentile(d[:, 1], [5, 95]).round(1)}")
    say("")


def main():
    t0 = time.time()
    say = lambda *a: print(*a, flush=True)  # noqa: E731
    now = dt.datetime.now(dt.timezone.utc)
    p, _, notes = get_shares(now)
    m = team.shares_market(p)
    r = team.run(m)
    start, dates = r.start, m.dates[r.start + 1:]
    G.update(m=m, start=start, score={k: r.score[k] for k in ("team", "fixed", "chart")})
    keys = {(v["k"], v["look"]) for vs in [*nearby().values(), MAIN.values()] for v in vs if "k" in v}
    G["groups"] = {k: R.groups(m, *k) for k in keys}
    G["weak"] = {n: R.weak_fund(m, n) for n in (100, 200, 300)} | {"breadth": R.weak_breadth(m)}
    ind, src = sector_table(m.symbols)
    if ind:
        num = {s: i for i, s in enumerate(sorted(set(ind.values())))}
        lab = np.array([num[ind[s]] if s in ind else 1000 + j for j, s in enumerate(m.symbols)])
        G["sector"] = np.where(m.member, lab, -1)
    say(f"Prices {m.dates[0].date()} to {m.dates[-1].date()}, test from {dates[0].date()}, {len(m.symbols)} shares, notes {notes}, {time.time() - t0:.0f}s")

    fund = m.bench_close[start + 1:]
    versions = {"now": {}, **MAIN}
    jobs = [((n, "main"), v, {"full": 1}) for n, v in versions.items()]
    side = jobs
    jobs = []
    jobs += [((n, "double"), v, {"double": 1}) for n, v in versions.items()]
    jobs += [((n, s), v, {"score": s}) for n, v in versions.items() for s in ("fixed", "chart")]
    jobs += [((n, "interest"), v, {"interest": 0.05}) for n, v in versions.items()]
    jobs += [((n, "near", i), v, {}) for n, vs in nearby().items() for i, v in enumerate(vs)]
    if ind:
        jobs.append((("A", "sector"), {"sector": 1, "limit": 2}, {}))
    jobs = side + (jobs if PART in ("all", "main") else [])
    jobs += [((n, "shake", i), v, {"shake": i}) for n, v in versions.items() for i in range(SHAKES) if PART in ("all", "shake")]
    jobs += [((n, "fake", i), v, {"fake": i}) for n, v in MAIN.items() for i in range(FAKES) if PART in ("all", "fake")]
    with ProcessPoolExecutor(os.cpu_count()) as ex:     # forked, so the workers see G
        got = {x[0]: x[1:] for x in ex.map(job, jobs, chunksize=8)}
    say(f"{len(jobs)} replays, {time.time() - t0:.0f}s")
    V = lambda *k: got[k][0]  # noqa: E731
    base = V("now", "main")
    same = np.allclose(base, r.value["team"][start + 1:]) and np.allclose(base, replay(m, r.score["team"], SHARES, start)[0][start + 1:])
    say("Present bots replayed here equal the bots' own code:", same, "\n")
    assert same

    if PART in ("all", "shake"):
        shaken(say, V)
    if PART in ("all", "fake"):
        fakes(say, V)
    if PART in ("shake", "fake"):
        return say(f"Done in {time.time() - t0:.0f}s")
    cut = int(dates.searchsorted(pd.Timestamp(SPLIT)))
    parts = {"Whole period": slice(None), "2018 to 2021": slice(0, cut), "2022 to 2026": slice(cut - 1, None)}
    for title, s in parts.items():
        say(f"## {title}, {dates[s][0].date()} to {dates[s][-1].date()}\n\n{HEAD}")
        b, f = base[s], fund[s]
        for n in versions:
            tr = [t for t in got[n, "main"][2][0] if str(dates[s][0].date()) <= t["sold"] <= str(dates[s][-1].date())]
            say(row(NAME[n], b if n == "now" else V(n, "main")[s], dates[s], b, f, len(tr)))
        say(row(NAME["fund"], f, dates[s], b, f, None), "\n")

    say("## Year by year\n")
    d = pd.DataFrame({**{n: V(n, "main") for n in versions}, "fund": fund}, index=dates)
    e = d.groupby(d.index.year).last()
    say((100 * (e / e.shift().fillna(d.iloc[0]) - 1)).round(1).to_string(), "\n")

    for key, title in (("double", "Charges doubled"), ("fixed", "Never learning scores"), ("chart", "Chart bot alone"), ("interest", "Idle cash earns 5% a year")):
        say(f"## {title}\n\n{HEAD}")
        for n in versions:
            say(row(NAME[n], V(n, key), dates, V("now", key), fund, got[n, key][1]))
        say("")
    if ind:
        say(f"## Limit of 2 per NSE industry, present labels ({src}; looks ahead)\n\n{HEAD}\n" + row("Present labels", V("A", "sector"), dates, base, fund, got["A", "sector"][1]), "\n")

    say("## Nearby settings\n\n| Rule | Setting | Per year | Worst fall | Sharpe | Sharpe better | Sharpe 2018-21 / 2022-26 |\n|---|---|---|---|---|---|---|")
    near = {}
    for n, vs in nearby().items():
        for i, v in enumerate(vs):
            x = V(n, "near", i)
            s = summary(x, K)
            near.setdefault(n, []).append(s["sharpe"] > sharpe(base))
            say(f"| {n} | {', '.join(f'{a} {b}' for a, b in v.items())} | {s['yearly']:+.1f}% | {s['worst']:.1f}% | {s['sharpe']:.3f} | {'yes' if near[n][-1] else 'no'} | {sharpe(x[:cut]):.2f} / {sharpe(x[cut - 1:]):.2f} |")
    say(f"\nPresent bots: Sharpe {sharpe(base):.3f}, halves {sharpe(base[:cut]):.2f} / {sharpe(base[cut - 1:]):.2f}\n")

    say("## Luck\n")
    boot = {n: chance(V(n, "main"), base) for n in MAIN}
    adj = dict(zip(boot, holm([boot[n][0] for n in boot])))
    for n in MAIN:
        say(f"{n}: Sharpe gain {sharpe(V(n, 'main')) - sharpe(base):+.3f}, 95% {boot[n][1]:+.3f} to {boot[n][2]:+.3f}, chance of no gain {boot[n][0]:.3f}, corrected {adj[n]:.3f}")

    say("\n## The five tests (for test 5, only the first of its three parts)\n")
    for n in MAIN:
        v, s, b = V(n, "main"), summary(V(n, "main"), K), summary(base, K)
        t = [s["sharpe"] > b["sharpe"] and s["worst"] < b["worst"] and s["yearly"] >= b["yearly"] - 1,
             sharpe(v[:cut]) > sharpe(base[:cut]) and sharpe(v[cut - 1:]) > sharpe(base[cut - 1:]),
             np.mean(near[n]) >= 2 / 3, sharpe(V(n, "double")) > sharpe(V("now", "double")),
             adj[n] < 0.05]
        say(f"{n}: " + ", ".join(f"{i + 1} {'pass' if x else 'FAIL'}" for i, x in enumerate(t)) + f" ({sum(near[n])} of {len(near[n])} nearby settings better)")

    say("\n## How crowded and how weak\n")
    g, w = G["groups"][20, 250], G["weak"][200]
    for n in versions:
        tr, held, cash = got[n, "main"][2]
        top = np.array([np.bincount(g[t][held[t] & (g[t] >= 0)]).max() if (held[t] & (g[t] >= 0)).any() else 0 for t in range(start + 1, len(m.dates))])
        say(f"{n}: most from one group, average {top.mean():.2f}; days with 3 or more {100 * (top >= 3).mean():.0f}%, 4 or more {100 * (top >= 4).mean():.0f}%; "
            f"shares held {held[start + 1:].sum(1).mean():.1f}, in weak spells {held[start + 1:][w[start + 1:]].sum(1).mean():.1f}; cash {100 * cash[start + 1:].mean():.0f}% of the account")
    ws = w[start + 1:]
    say(f"Weak on {100 * ws.mean():.0f}% of days, {int((np.diff(ws.astype(int)) == 1).sum())} spells")
    size = [np.sort(np.bincount(g[t][g[t] >= 0]))[::-1] for t in range(start, len(m.dates), 20) if g[t].max() >= 0]
    say(f"Group sizes: largest {np.mean([s[0] for s in size]):.0f} on average, middle {np.mean([np.median(s) for s in size]):.0f}, smallest {np.mean([s[-1] for s in size]):.0f}")
    if ind:
        a, b, n = same_sector(g[-1][m.member[-1]], m.symbols[m.member[-1]], ind)
        say(f"Newest groups: {a:.0f}% of pairs in one group share an NSE industry, against {b:.0f}% of all pairs ({n} shares with a label)")

    say("\n## Monday 28 December\n")
    live = team.shares_market(p, paper.read("news_india.csv"))
    lr = team.run(live, extras=False)
    who = np.flatnonzero(live.member[-1])
    score = dict(zip(live.symbols[who], lr.score["team"][-1, who]))
    group = dict(zip(live.symbols[who], g[-1, who]))
    plan = paper.read("state.json")["shares"]["books"]["team"]["buys"]
    avg = pd.Series(m.bench_close).rolling(200).mean().iloc[-1]
    say(f"Fund {m.bench_close[-1]:.2f} against its 200-session average {avg:.2f}: weak = {bool(w[-1])}. By breadth: weak = {bool(G['weak']['breadth'][-1])}. Newest prices {m.dates[-1].date()}")
    lists = {}
    for n, lim, pl in (("now", None, 10), ("A", 2, 10), ("B", None, 5 if w[-1] else 10), ("C", 2, 5 if w[-1] else 10)):
        bk = R.RuleBook(SHARES)
        bk.orders(str(m.dates[-1].date()), score, (), group, lim, pl)
        lists[n] = bk.buys
        say(f"{n}: {', '.join(bk.buys)}")
    say("Same as the saved plan:", lists["now"] == plan)
    for k in dict.fromkeys(sum(lists.values(), [])):
        mates = [s for s in group if group[s] == group[k] and s != k]
        say(f"  {k}: group {group[k]}, industry {ind.get(k, '?')}, score {200 * score[k]:+.0f}, group of {len(mates) + 1}: {', '.join(mates[:14])}")
    say(f"\nDone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
