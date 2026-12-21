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
FUNDED = ("BTC ETH SOL XRP DOGE LTC BCH ADA LINK AVAX DOT ETC TRX FIL UNI AAVE NEAR ATOM SUSHI CRV XLM ALGO COMP YFI").split()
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
