"""The big search and its final exam.

Everything up to EXAM may be searched, tuned and argued about. The two years
after it are touched once, by the candidates listed in CANDIDATES, which were
written down and committed before the exam was run. MAIN is the one that counts;
the others show what each part adds.

Machine learning models keep retraining during the exam, on days already past at
each point, as they would live. Their settings do not change.
"""
import time

import numpy as np
import pandas as pd

from . import features as F, history as H, portfolio as P, risk, search as Q, stats as S
from .study_year import minute_funding

DAY = 86_400_000
START = 1_577_836_800_000                                       # 2020-01-01
EXAM = 1_734_739_200_000                                        # 2024-12-21
LISTED_BEFORE = 1_625_097_600_000                               # 2021-07-01
HL_START = 1_684_108_800_000
FUNDED = ("BTC ETH SOL XRP DOGE LTC BCH ADA LINK AVAX DOT ETC TRX FIL UNI AAVE NEAR ATOM SUSHI CRV XLM ALGO COMP").split()
MIXES = 2_000_000
ENSEMBLE = 200

CANDIDATES = {
    "best rule": "The best of 18,615 single Bitcoin rules",
    "best mix": "The best of 2,000,000 random mixes of three good rules",
    "top 200 rules": "The average of the 200 best Bitcoin rules",
    "Bitcoin trend": "The average of five trend speeds on Bitcoin, nothing picked",
    "relative strength": "Long the strongest coins of the last weeks, short the weakest",
    "calm coins": "Long the calmest coins, short the wildest",
    "linear model": "Ridge regression on 36 inputs, retrained every 60 days",
    "tree model": "Boosted trees on the same inputs",
    "tree model, relative": "Boosted trees that only pick coins against each other",
}
BLEND = ["top 200 rules", "Bitcoin trend", "calm coins", "linear model", "tree model", "tree model, relative"]
MAIN = "blend of six"     # relative strength is left out: it made nothing after 2020


def load(end_ms):
    """Hourly candles for every OKX coin listed before mid-2021 that still trades,
    and Hyperliquid funding for the larger ones. Coins that died since are gone
    from OKX's history, which flatters any rule that buys coins."""
    info = H._get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")["data"]
    coins = {x["instId"][:-10]: int(x["listTime"]) for x in info
             if x["instId"].endswith("-USDT-SWAP") and int(x["listTime"]) < LISTED_BEFORE}
    px = {c: H.okx_candles(max(START, t // 3_600_000 * 3_600_000), end_ms, "1H", f"{c}-USDT-SWAP") for c, t in sorted(coins.items())}
    fund = {c: H.hl_funding(HL_START, end_ms, c) for c in FUNDED if c in coins}
    return px, fund


def before(data, ms):
    px, fund = data
    cut = {c: d[d.ts < ms].reset_index(drop=True) for c, d in px.items()}
    return {c: d for c, d in cut.items() if len(d) > 24 * 120}, {c: d[d.ts < ms].reset_index(drop=True) for c, d in fund.items()}


def btc_bars(data):
    px, fund = data
    b, e = F.resample(px["BTC"], 4), F.resample(px["ETH"], 4)
    if not np.array_equal(b.ts, e.ts):
        raise RuntimeError("BTC and ETH bars don't line up")
    f = np.where(b.ts < HL_START, 0.0001 / 2, minute_funding(b.ts.to_numpy(), fund["BTC"]))
    return b, f, e.close.to_numpy()


def to_vol(r, target=0.2, cap=2.0):
    """Scale a daily return series to `target` volatility with past days only."""
    vol = pd.Series(r).shift(2).ewm(span=60, min_periods=30).std().to_numpy() * P.ANN
    k = np.divide(target, vol, out=np.zeros(len(vol)), where=vol > 0)
    return r * np.minimum(k, cap)


def search_btc(data):
    """The two-million-rule search. Call it only with data from before EXAM."""
    b, f, eth = btc_bars(data)
    if b.ts.iloc[-1] >= EXAM:
        raise RuntimeError("the search must not see the exam years")
    t = time.time()
    r = Q.run(b, f, eth, n_mixes=MIXES)
    r["seconds"] = time.time() - t
    G = len(r["gates"])
    name = lambda k: (r["names"][k // G], r["gates"][k % G])
    best = int(np.argmax(r["mix"]))
    r["chosen"] = {"best rule": [name(r["single_top"][0])],
                   "best mix": [name(r["single_top"][j]) for j in r["mix_idx"][best]],
                   "top 200 rules": [name(k) for k in r["single_top"][:ENSEMBLE]]}
    return r


def play_rules(data, chosen, cost_mult=1.0):
    """Daily returns of rules picked earlier, on any stretch of data."""
    b, f, eth = btc_bars(data)
    names, sig = Q.library(b, eth)
    gname, gate = Q.gates(b)
    ret, size = Q.prepare(b, f)
    row = {n: i for i, n in enumerate(names)}
    out = {}
    for k, rules in chosen.items():
        pos = np.mean([sig[row[n]] * gate[gname.index(g)] for n, g in rules], axis=0)
        r = Q.returns(pos, ret, size, Q.COST * cost_mult)
        out[k] = pd.Series(r).groupby((b.ts.to_numpy() + 14_400_000) // DAY).sum()      # on the day it was earned
    return out


def play_portfolio(data, cost_mult=1.0, hour=0):
    p = P.Panel(*data, hour=hour)
    w = {"Bitcoin trend": P.trend(p, ["BTC"]), "relative strength": P.relative_strength(p), "calm coins": P.quiet_coins(p),
         "linear model": P.learned_weights(p, P.learned(p, "ridge")),
         "tree model": P.learned_weights(p, P.learned(p, "trees")),
         "tree model, relative": P.learned_weights(p, P.learned(p, "trees", relative=True), relative=True)}
    w = {k: P.scale_to(p, x) for k, x in w.items()}
    return {k: pd.Series(P.pnl(p, x, cost_mult), index=p.days + 1) for k, x in w.items()}, w, p


def play(data, chosen, cost_mult=1.0, hour=0):
    """Daily returns of every candidate, each at about 20% yearly volatility."""
    rules = play_rules(data, chosen, cost_mult)
    port, w, p = play_portfolio(data, cost_mult, hour)
    d = pd.DataFrame({**{k: pd.Series(to_vol(x.to_numpy()), index=x.index) for k, x in rules.items()}, **port}).fillna(0.0)
    d = d.loc[p.days[0] + 1:p.days[-1] - 1]                      # the last two days have no full outcome yet
    started = d[BLEND].ne(0).cummax()
    d[MAIN] = to_vol((d[BLEND].sum(axis=1) / started.sum(axis=1).clip(lower=1)).to_numpy())
    btc = pd.Series(np.nan_to_num(p.fwd[:, p.coins.index("BTC")]), index=p.days + 1).reindex(d.index)
    d["just holding Bitcoin"] = to_vol(btc.to_numpy())
    return d[list(CANDIDATES) + [MAIN, "just holding Bitcoin"]], w, p


def grade(r):
    """r is one daily return series."""
    x = np.asarray(r, float)
    m, lo, hi, p = S.block_ci(np.arange(len(x)) * DAY, x * 1e4, 20 * DAY)
    return {"sharpe": S.sharpe(x), "yearly_pct": 100 * x.mean() * 365, "vol_pct": 100 * x.std() * P.ANN,
            "max_drawdown_pct": risk.max_drawdown(x * 1e4), "lo": lo * 365 / 100, "hi": hi * 365 / 100, "p": p,
            "days_up_pct": 100 * (x > 0).mean(), "worst_day_pct": 100 * x.min()}


def luck_benchmark(data, runs=19):
    """The same search on shuffled history, where timing can't work. Returns the
    best rule, best mix and average of the top 1% of rules for each run."""
    b, f, _ = btc_bars(data)
    e = F.resample(data[0]["ETH"], 4)
    out = []
    for s in range(100, 100 + runs):
        x, y = Q.shuffled(b, s, keep_drift=True), Q.shuffled(e, s, keep_drift=True)     # same order, so the coins stay linked
        r = Q.run(x, f[:len(x)], y.close.to_numpy(), n_mixes=MIXES, seed=s)
        out.append((r["single"].max(), r["mix"].max(), np.sort(r["single"])[-len(r["single"]) // 100:].mean()))
    return np.array(out)


def leverage_rows(r, levels=(1, 2, 3, 5, 10)):
    rows = []
    for k in levels:
        g, d = risk.simulate_years(r, k, haircut=0.5)
        x = np.maximum(-1.0, k * r)
        rows.append({"leverage": k, "exam_pct": 100 * (np.prod(1 + x) - 1), "exam_fall_pct": risk.max_drawdown(x * 1e4),
                     "median_pct": 100 * np.median(g), "lose_year": (g < 0).mean(), "fall30": (d > 0.3).mean(), "fall50": (d > 0.5).mean()})
    return rows


def run(end_ms):
    data = load(end_ms)
    past = before(data, EXAM)
    found = search_btc(past)
    D, w, p = play(data, found["chosen"])
    first = p.days[0] + 500                                       # when the models have enough history
    dev, exam = D[(D.index >= first) & (D.index < EXAM // DAY)], D[D.index >= EXAM // DAY]
    checks = {"as planned": exam}
    for name, k in {"costs doubled": {"cost_mult": 2.0}, "decided at 06:00 UTC": {"hour": 6}, "decided at 12:00 UTC": {"hour": 12},
                    "decided at 18:00 UTC": {"hour": 18}}.items():
        x = play(data, found["chosen"], **k)[0]
        checks[name] = x[x.index >= EXAM // DAY]
    x = exam[MAIN].to_numpy()
    b = data[0]["BTC"]
    b = b[b.ts >= EXAM]
    luck = luck_benchmark(past)
    top1 = np.sort(found["single"])[-len(found["single"]) // 100:].mean()
    return {"tried": found["tried"], "rules": len(found["single"]), "seconds": found["seconds"], "chosen": found["chosen"],
            "real": (found["single"].max(), found["mix"].max(), top1), "luck": luck, "coins": len(data[0]),
            "dev": {k: grade(dev[k]) for k in D}, "exam": {k: grade(exam[k]) for k in D},
            "adjusted_p": dict(zip(list(CANDIDATES) + [MAIN], S.holm([grade(exam[k])["p"] for k in list(CANDIDATES) + [MAIN]]))),
            "checks": {n: {k: S.sharpe(c[k]) for k in BLEND + [MAIN]} for n, c in checks.items()},
            "days": len(exam), "to": str(pd.to_datetime(exam.index[-1] * DAY, unit="ms"))[:10], "from": str(pd.to_datetime(dev.index[0] * DAY, unit="ms"))[:10],
            "btc_pct": 100 * (b.close.iloc[-1] / b.open.iloc[0] - 1), "link_to_btc": float(exam[MAIN].corr(exam["just holding Bitcoin"])),
            "total_pct": 100 * (np.prod(1 + x) - 1), "leverage": leverage_rows(x),
            "limits": {lim: risk.leverage_for_limit(x, lim) for lim in (0.2, 0.3, 0.5)},
            "years_for_proof": (1.96 / S.sharpe(x)) ** 2 if S.sharpe(x) > 0 else np.inf}


def render(r):
    from .report import _table
    e, d, m = r["exam"], r["dev"], r["exam"][MAIN]
    pc = lambda v: f"{100 * v:.0f}%"
    out = f"""# The strategy search

Made by `python -m quant --search`. Research on past data, not trading advice, and nothing here places orders.
Sharpe is yearly return divided by yearly swings: 0 is nothing, 1 is good, and above 2 on a backtest is usually luck. All figures are after fees, slippage and funding.

## In short

- **The best of {r['tried']:,} Bitcoin rules failed.** It had a Sharpe of {d['best mix']['sharpe']:.1f} on the years it was picked on and {e['best mix']['sharpe']:.1f} on the two years after.
- **A blend of six methods did better.** With nothing re-picked, it made {r['total_pct']:+.0f}% over the {r['days']} exam days while Bitcoin moved {r['btc_pct']:+.0f}%. Sharpe {m['sharpe']:.2f}, worst fall {m['max_drawdown_pct']:.0f}%.
- **It is not proven.** The range for its yearly return is {m['lo']:+.0f}% to {m['hi']:+.0f}%. At this Sharpe it takes about {r['years_for_proof']:.0f} years of results to rule out luck.
- **Leverage has to stay low.** To keep the chance of a 30% fall in a year near 5%, the most it can carry is about {r['limits'][0.3]:.1f}x. At 5x it fell {next(x for x in r['leverage'] if x['leverage'] == 5)['exam_fall_pct']:.0f}% in the exam.

## How it was tested

- **Data:** hourly prices of {r['coins']} coins on OKX since 2020 and Hyperliquid funding. Each day only the ten most traded coins at that time are used.
- **Search years:** everything up to 20 December 2024. Rules, settings and models were picked here only.
- **Exam:** 21 December 2024 to {r['to']}. The entries were committed to git before it was run, and none was changed after.
- **Speed:** {r['tried']:,} rules in {r['seconds']:.0f} seconds. The fast scores match a plain, slow backtester in the tests.

## Exam results

Every entry is scaled to about 20% yearly swings, so they can be compared.

"""
    rows = []
    for k in [MAIN] + list(CANDIDATES) + ["just holding Bitcoin"]:
        x = e[k]
        rows.append([f"**{k}**" if k == MAIN else k, CANDIDATES.get(k, "The six methods marked * in equal parts" if k == MAIN else "Scaled to the same swings") + (" *" if k in BLEND else ""),
                     f"{d[k]['sharpe']:.1f}", f"{x['sharpe']:.1f}", f"{x['yearly_pct']:+.0f}%", f"{x['lo']:+.0f}% to {x['hi']:+.0f}%", f"-{x['max_drawdown_pct']:.0f}%",
                     f"{r['adjusted_p'][k]:.2f}" if k in r["adjusted_p"] else ""])
    out += _table(["Entry", "What it does", "Sharpe, search years", "Sharpe, exam", "Yearly return", "95% range", "Worst fall", "p, adjusted"], rows)
    out += f"""

"p, adjusted" says how often an entry with no edge would do this well, corrected for the {len(r['adjusted_p'])} entries. Under 0.05 is the usual bar and none gets there.
The search years start {r['from']}, when the models had enough history. The first three entries were picked on those years, so their search-year Sharpe is flattering by design.

## Is the blend fragile?

Sharpe in the exam when one thing changes:

"""
    out += _table(["Change"] + [MAIN] + BLEND, [[n] + [f"{c[k]:.2f}" for k in [MAIN] + BLEND] for n, c in r["checks"].items()])
    lk = r["luck"]
    beat = [(lk[:, i] >= r["real"][i]).sum() for i in range(3)]
    out += f"""

The blend stays above zero each time, and doubled costs take away about half. The relative tree model's good exam depends on the hour it trades, so it should not be singled out.
The blend still moves with Bitcoin in part (correlation {r['link_to_btc']:.2f}).

## How lucky can {r['tried']:,} tries get?

The same search was run {len(lk)} times on shuffled prices, where timing can't work:

"""
    out += _table(["Best Sharpe found", "Real prices", "Shuffled, typical", "Shuffled, luckiest", "Shuffled runs that beat the real one"],
                  [[n, f"{r['real'][i]:.2f}", f"{np.median(lk[:, i]):.2f}", f"{lk[:, i].max():.2f}", f"{beat[i]} of {len(lk)}"]
                   for i, n in enumerate(("Best rule", "Best mix", "Average of the top 1% of rules"))])
    out += f"""

So a Sharpe above 2 is what pure luck produces here. The real prices did hold some pattern up to 2024, mostly following strong moves, but not enough to trust the single best rule.

## How much leverage?

The exam columns are what happened. The others draw {4000:,} possible years from the exam days, with the average return cut in half, because live results are usually worse than tests.

"""
    out += _table(["Leverage", "Exam result", "Exam worst fall", "Typical year", "Chance of a losing year", "Chance of a 30% fall", "Chance of a 50% fall"],
                  [[f"{x['leverage']}x", f"{x['exam_pct']:+.0f}%", f"-{x['exam_fall_pct']:.0f}%", f"{x['median_pct']:+.0f}%", pc(x["lose_year"]), pc(x["fall30"]), pc(x["fall50"])]
                   for x in r["leverage"]])
    lim = r["limits"]
    return out + f"""

Most leverage for a 5% chance of falling that far within a year: {lim[0.2]:.1f}x for a 20% fall, {lim[0.3]:.1f}x for 30%, {lim[0.5]:.1f}x for 50%. More leverage than about 2x adds risk and no typical gain.

## Limits

- Coins that have died since are missing from OKX's history. That flatters rules that buy coins.
- Slippage uses today's order books for $25k orders. Older books were thinner.
- Funding before mid-2023 is assumed at 0.01% per 8 hours. The smaller coins, about half of the list, use that throughout.
- The Bitcoin trend had already been looked at on part of the exam years in `RESULTS.md`, so that entry is not fully blind.
- The exam is now used up. The next fair test is new days, on paper.
"""
