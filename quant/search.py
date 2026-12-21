"""A fast search over millions of rules, and an honest estimate of how good the
luckiest one would look if no rule worked at all.

Speed comes from two things: every rule's position is stored as one byte per bar,
and mixes are scored in compiled code on all cores in a single pass with no
temporary arrays. `tests/test_search.py` checks the fast scores against the plain
backtester in `backtest.py`.
"""
import numba as nb
import numpy as np
import pandas as pd

BARS_PER_DAY = 6            # 4-hour bars
ANN = np.sqrt(365 * BARS_PER_DAY)
COST = 5.15e-4              # OKX taker fee plus slippage, per side


# ------------------------------------------------------------------ inputs

def prepare(bars, funding, target=0.3, vol_bars=84):
    """What a position decided at the close of bar i earns: the move from the open
    of i + 1 to the open of i + 2, less funding, and the size it is allowed."""
    o, c = bars.open.to_numpy(float), pd.Series(np.log(bars.close.to_numpy(float)))
    n = len(o)
    ret, fund = np.zeros(n), np.zeros(n)
    ret[:-2] = o[2:] / o[1:-1] - 1
    fund[:-2] = np.asarray(funding, float)[1:-1]
    vol = c.diff().rolling(vol_bars, min_periods=vol_bars // 2).std() * ANN
    size = np.minimum(1.0, (target / vol).fillna(0.0).to_numpy())
    return (ret - fund).astype(np.float32), size.astype(np.float32)


def _sma(x, n):
    return pd.Series(x).rolling(n, min_periods=n).mean().to_numpy()


def _ema(x, n):
    return pd.Series(x).ewm(span=n, min_periods=n, adjust=False).mean().to_numpy()


@nb.njit(cache=True)
def _hold(x, enter, leave):
    """+1 from x > enter until x < leave, mirrored below. A state, not a flicker."""
    p, out = 0, np.zeros(len(x), np.int8)
    for i in range(len(x)):
        v = x[i]
        if np.isnan(v):
            p = 0
        elif v > enter:
            p = 1
        elif v < -enter:
            p = -1
        elif (p > 0 and v < leave) or (p < 0 and v > -leave):
            p = 0
        out[i] = p
    return out


@nb.njit(cache=True)
def _timed(sig, hold):
    """Keep each signal for `hold` bars; a newer signal takes over."""
    p, left, out = 0, 0, np.zeros(len(sig), np.int8)
    for i in range(len(sig)):
        if sig[i] != 0:
            p, left = sig[i], hold
        elif left > 0:
            left -= 1
        if left == 0:
            p = 0
        out[i] = p
    return out


def _sgn(x):
    return np.sign(np.nan_to_num(x)).astype(np.int8)


def library(b, other=None):
    """Every base rule: momentum, averages, breakouts, mean reversion, volume and
    calendar. Returns names and an int8 matrix, one row per rule."""
    c, h, l, v = (b[k].to_numpy(float) for k in ("close", "high", "low", "btc"))
    lc = np.log(c)
    r = np.diff(lc, prepend=lc[0])
    sd = pd.Series(r).rolling(180, min_periods=90).std().to_numpy()
    out = {}
    for n in (3, 6, 12, 18, 24, 30, 42, 60, 84, 120, 180, 240, 360, 540, 720, 1080):
        m = pd.Series(lc).diff(n).to_numpy()
        out[f"momentum {n}"] = _sgn(m)
        out[f"strong momentum {n}"] = _hold(m / (sd * np.sqrt(n)), 1.0, 0.0)
        sv = pd.Series(np.sign(r) * v).rolling(n).sum().to_numpy()
        out[f"volume flow {n}"] = _sgn(sv)
        w = pd.Series(c * v).rolling(n).sum().to_numpy() / pd.Series(v).rolling(n).sum().to_numpy()
        out[f"above vwap {n}"] = _sgn(c - w)
    for f in (3, 6, 12, 24, 42, 60, 120):
        for s in (24, 42, 84, 120, 180, 300, 600, 1200):
            if s >= 2 * f:
                out[f"sma {f}/{s}"] = _sgn(_sma(c, f) - _sma(c, s))
                out[f"ema {f}/{s}"] = _sgn(_ema(c, f) - _ema(c, s))
    H, L = pd.Series(h).shift(1), pd.Series(l).shift(1)
    for n in (12, 24, 42, 60, 90, 120, 180, 300, 540):
        up, dn = H.rolling(n).max().to_numpy(), L.rolling(n).min().to_numpy()
        pos = 2 * (c - dn) / (up - dn) - 1                      # where price sits in the channel
        out[f"breakout {n}"] = _hold(pos, 1.0, 0.0)
        out[f"breakout, tight exit {n}"] = _hold(pos, 1.0, 0.5)
        out[f"channel fade {n}"] = -_hold(pos, 0.9, 0.0)
    for n in (6, 14, 24, 42, 84):
        g = pd.Series(np.maximum(r, 0)).ewm(alpha=1 / n, min_periods=n).mean().to_numpy()
        d = pd.Series(np.maximum(-r, 0)).ewm(alpha=1 / n, min_periods=n).mean().to_numpy()
        rsi = 2 * g / (g + d) - 1                               # -1..1 instead of 0..100
        for th in (0.2, 0.4, 0.6):
            out[f"rsi fade {n} > {th}"] = -_hold(rsi, th, 0.0)
            out[f"rsi follow {n} > {th}"] = _hold(rsi, th, 0.0)
    for n in (12, 30, 60, 120, 240):
        z = (lc - _sma(lc, n)) / pd.Series(lc).rolling(n).std().to_numpy()
        for th in (1.0, 1.5, 2.0, 2.5):
            out[f"band fade {n} > {th}"] = -_hold(z, th, 0.0)
            out[f"band follow {n} > {th}"] = _hold(z, th, 0.0)
    vz = np.nan_to_num((pd.Series(v) / pd.Series(v).shift(1).rolling(180, min_periods=60).median()).to_numpy())
    for m in (1, 3, 6):
        z = np.nan_to_num(pd.Series(lc).diff(m).to_numpy() / (pd.Series(sd).shift(m).to_numpy() * np.sqrt(m)))
        for th in (1.5, 2.5):
            for hold in (3, 6, 18, 42):
                s = np.where(np.abs(z) > th, np.sign(z), 0).astype(np.int8)
                out[f"chase a {m}-bar move > {th}, {hold} bars"] = _timed(s, hold)
                out[f"fade a {m}-bar move > {th}, {hold} bars"] = _timed(-s, hold)
                s = np.where(vz > 2, s, 0).astype(np.int8)
                out[f"chase a {m}-bar move > {th} on volume, {hold} bars"] = _timed(s, hold)
                out[f"fade a {m}-bar move > {th} on volume, {hold} bars"] = _timed(-s, hold)
    t = b.ts.to_numpy() + 2 * 14_400_000                        # the bar the position is first held in ends here
    day, slot = (t // 86_400_000 + 3) % 7, (t // 14_400_000) % 6
    for k in range(7):
        out[f"weekday {k}"] = (day == k).astype(np.int8)
    for k in range(6):
        out[f"4-hour slot {k}"] = (slot == k).astype(np.int8)
    if other is not None:                                       # another coin's trend, and strength against it
        e = np.log(other)
        for n in (6, 18, 42, 84, 180, 360, 720):
            out[f"eth momentum {n}"] = _sgn(pd.Series(e).diff(n).to_numpy())
            out[f"btc against eth {n}"] = _sgn(pd.Series(lc - e).diff(n).to_numpy())
    names, rows = [], []
    for k, x in out.items():
        for mode, y in (("both ways", x), ("long only", np.maximum(x, 0)), ("short only", np.minimum(x, 0))):
            if np.abs(y).mean() > 0.01:
                names.append(f"{k}, {mode}"), rows.append(y.astype(np.int8))
    return names, np.array(rows, dtype=np.int8)


def gates(b):
    """Conditions that can switch a rule on or off."""
    c, v = b.close.to_numpy(float), b.btc.to_numpy(float)
    r = np.diff(np.log(c), prepend=np.log(c[0]))
    out = {"always": np.ones(len(c), bool)}
    for n in (18, 84):
        vol = pd.Series(r).rolling(n).std()
        rank = vol.rolling(1080, min_periods=360).rank(pct=True).to_numpy()
        out[f"calm market {n}"], out[f"wild market {n}"] = rank < 0.4, rank > 0.6
        vr = pd.Series(v).rolling(n).mean().rolling(1080, min_periods=360).rank(pct=True).to_numpy()
        out[f"low volume {n}"], out[f"high volume {n}"] = vr < 0.4, vr > 0.6
    for n in (300, 1200):
        s = _sma(c, n)
        out[f"above its {n}-bar average"], out[f"below its {n}-bar average"] = c > s, c < s
    for n in (42, 180):                                         # net move over total path
        e = (pd.Series(np.log(c)).diff(n).abs() / pd.Series(np.abs(r)).rolling(n).sum()).to_numpy()
        m = pd.Series(e).rolling(1080, min_periods=360).median().to_numpy()
        out[f"trending {n}"], out[f"choppy {n}"] = e > m, e < m
    return list(out), np.array(list(out.values()))


# ------------------------------------------------------------------ scoring

@nb.njit(parallel=True, fastmath=True, cache=True)
def score_gated(sig, gate, ret, size, cost, year, n_year):
    """Every rule under every gate. Returns yearly sums of return and squared
    return, and turnover, for each (rule, gate)."""
    S, G, T = sig.shape[0], gate.shape[0], sig.shape[1]
    out = np.zeros((S * G, n_year, 2))
    turn = np.zeros(S * G)
    for k in nb.prange(S * G):
        s, g = sig[k // G], gate[k % G]
        last = np.float32(0)
        for t in range(T):
            p = s[t] * g[t] * size[t]
            d = abs(p - last)
            x = p * ret[t] - cost * d
            last = p
            turn[k] += d
            y = year[t]
            out[k, y, 0] += x
            out[k, y, 1] += x * x
    return out, turn


@nb.njit(parallel=True, fastmath=True, cache=True)
def score_mixes(sig, idx, ret, size, cost, year, n_year):
    """Equal-weight mixes: idx is (mixes, members). Trades of members that cancel
    out are netted, as they would be in one account."""
    K, M, T = idx.shape[0], idx.shape[1], sig.shape[1]
    out = np.zeros((K, n_year, 2))
    for k in nb.prange(K):
        acc = np.zeros(T, np.int16)
        for m in range(M):
            s = sig[idx[k, m]]
            for t in range(T):
                acc[t] += s[t]
        last = np.float32(0)
        for t in range(T):
            p = acc[t] * size[t] / np.float32(M)
            x = p * ret[t] - cost * abs(p - last)
            last = p
            out[k, year[t], 0] += x
            out[k, year[t], 1] += x * x
    return out


def sharpe(score, bars):
    """Annualised Sharpe from yearly sums; `bars` is the bar count per year."""
    n = bars.sum()
    m = score[:, :, 0].sum(1) / n
    v = score[:, :, 1].sum(1) / n - m ** 2
    return np.where(v > 1e-16, m / np.sqrt(np.maximum(v, 1e-16)) * ANN, 0.0)


def yearly_sharpe(score, bars):
    m = score[:, :, 0] / bars
    v = score[:, :, 1] / bars - m ** 2
    return np.where(v > 1e-16, m / np.sqrt(np.maximum(v, 1e-16)) * ANN, 0.0)


def returns(pos, ret, size, cost=COST):
    """Net return per bar of one position series (any numbers in -1..1)."""
    p = np.asarray(pos, float) * size
    return p * ret - cost * np.abs(np.diff(p, prepend=0.0))


# ------------------------------------------------------------------ the search

def run(bars, funding, other=None, n_mixes=1_000_000, pool=3000, members=3, seed=1):
    """1. Score every base rule under every gate. 2. Take the `pool` best and score
    `n_mixes` random mixes of them. Nothing here may see the exam years."""
    names, sig = library(bars, other)
    gname, gate = gates(bars)
    ret, size = prepare(bars, funding)
    yr = pd.to_datetime(bars.ts, unit="ms").dt.year.to_numpy()
    year, cal = yr - yr.min(), np.unique(yr)
    count = np.bincount(year).astype(float)
    one, turn = score_gated(sig, gate, ret, size, np.float32(COST), year, len(count))
    sr = sharpe(one, count)
    top = np.argsort(-sr)[:pool]
    G = len(gname)
    member = np.array([sig[k // G] * gate[k % G] for k in top], dtype=np.int8)
    label = [names[k // G] + ("" if k % G == 0 else f", when {gname[k % G]}") for k in top]
    idx = np.random.default_rng(seed).integers(0, len(top), (n_mixes, members))
    mix = score_mixes(member, idx, ret, size, np.float32(COST), year, len(count))
    ms = sharpe(mix, count)
    return {"tried": len(sr) + n_mixes, "single": sr, "single_label": label, "single_top": top, "years": cal,
            "single_yearly": yearly_sharpe(one[top], count), "turnover": turn[top], "members": member, "mix_idx": idx,
            "mix": ms, "mix_yearly": yearly_sharpe(mix[np.argsort(-ms)[:1000]], count), "ret": ret, "size": size,
            "names": names, "gates": gname, "sig": sig, "gate": gate}


def shuffled(bars, seed, block=2, keep_drift=False):
    """Fake history with no pattern to find: real bars' own shapes and volume, in
    random order of short blocks. With keep_drift the price still ends where it
    really did, so holding pays the same and only timing is worthless."""
    c, o = bars.close.to_numpy(float), bars.open.to_numpy(float)
    prev = np.concatenate([[o[0]], c[:-1]])
    shape = np.log(np.column_stack([o, bars.high, bars.low, c]) / prev[:, None])
    if not keep_drift:
        shape -= shape[:, 3].mean()
    n = len(c)
    start = np.random.default_rng(seed).permutation(np.arange(0, n - n % block, block))
    i = (start[:, None] + np.arange(block)).ravel()
    s = shape[i]
    base = np.exp(np.log(o[0]) + np.concatenate([[0.0], np.cumsum(s[:, 3])[:-1]]))
    x = np.exp(s) * base[:, None]
    return pd.DataFrame({"ts": bars.ts.to_numpy()[:len(i)], "open": x[:, 0], "high": x[:, 1], "low": x[:, 2], "close": x[:, 3],
                         "btc": bars.btc.to_numpy()[i]})


def overfit_odds(daily, parts=12):
    """Probability of backtest overfitting (Bailey et al.). Split time into parts,
    pick the best rule on every half of them, and see how often it lands in the
    worse half on the parts left out. 0.5 means picking is no better than chance."""
    from itertools import combinations
    x = np.asarray(daily, float)
    p = np.array_split(np.arange(len(x)), parts)
    s = np.array([x[i].sum(0) for i in p])
    q = np.array([(x[i] ** 2).sum(0) for i in p])
    n = np.array([len(i) for i in p], float)
    bad = tot = 0
    for a in combinations(range(parts), parts // 2):
        a = list(a)
        b = [i for i in range(parts) if i not in a]
        sh = []
        for g in (a, b):
            m = s[g].sum(0) / n[g].sum()
            sh.append(m / np.sqrt(np.maximum(q[g].sum(0) / n[g].sum() - m ** 2, 1e-18)))
        best = int(np.argmax(sh[0]))
        bad += (sh[1] < sh[1][best]).mean() < 0.5
        tot += 1
    return bad / tot
