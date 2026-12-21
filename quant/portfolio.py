"""Many coins at once: trend, relative strength, funding and machine learning,
each as a sleeve, and blends of them.

Decisions are daily. A weight decided on day t's close earns the move from the
next day's open to the open after. All sleeves are scaled to the same risk with
past data only.
"""
import numpy as np
import pandas as pd

DAY = 86_400_000
FEE = 5.0                                           # OKX taker, bp per side
SLIP = {"BTC": 0.15, "ETH": 0.3, "SOL": 1.0, "XRP": 1.5, "DOGE": 1.5}   # measured on live books for $25k
SLIP_OTHER = 5.0
MOST = {"BTC": 1.0, "ETH": 0.7}                    # largest position per coin, as a share of capital
MOST_OTHER = 0.3                                   # small coins can double in a day, which ruins a short
DEFAULT_FUNDING = 0.0003                            # per day: 0.01% every 8 hours, before Hyperliquid's record starts
ANN = np.sqrt(365)


class Panel:
    """Aligned daily arrays, one column per coin. NaN before a coin is listed."""

    def __init__(self, hourly, funding, top=10, min_days=90, hour=0):
        cols = {}
        for coin, h in hourly.items():
            d = h.assign(day=(h.ts - hour * 3_600_000) // DAY)
            g = d.groupby("day")
            x = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), usd=("usd", "sum"), n=("ts", "size"))
            cols[coin] = x[x.n == 24].drop(columns="n")
        self.coins = list(cols)
        days = np.arange(min(x.index[0] for x in cols.values()), max(x.index[-1] for x in cols.values()) + 1)
        self.days = days
        get = lambda k: np.column_stack([cols[c][k].reindex(days).to_numpy(float) for c in self.coins])
        self.open, self.high, self.low, self.close, self.usd = (get(k) for k in ("open", "high", "low", "close", "usd"))
        fund = np.full(self.close.shape, DEFAULT_FUNDING)
        for j, c in enumerate(self.coins):
            if c in funding:
                f = funding[c]
                s = f.rate.groupby((f.ts - hour * 3_600_000) // DAY).sum().reindex(days)
                ok = s.notna().to_numpy() & (days > (f.ts.iloc[0] // DAY))
                fund[ok, j] = s.to_numpy()[ok]
        self.funding = fund
        self.has_funding = np.array([c in funding for c in self.coins])
        self.lc = np.log(self.close)
        self.ret = np.vstack([np.full(len(self.coins), np.nan), np.diff(self.lc, axis=0)])
        # paid on a weight decided at close t: open t+1 to open t+2, less that day's funding
        T = len(days)
        self.fwd = np.full(self.close.shape, np.nan)
        self.fwd[:-2] = self.open[2:] / self.open[1:-1] - 1 - fund[1:-1]
        # the most traded coins at the time, not the ones that did well since
        vol = pd.DataFrame(self.usd).rolling(30, min_periods=30).median().to_numpy()
        age = np.cumsum(np.isfinite(self.close), axis=0)
        vol = np.where((age >= min_days) & np.isfinite(self.close), vol, np.nan)
        rank = pd.DataFrame(-vol).rank(axis=1).to_numpy()
        self.live = rank <= top
        self.sd = pd.DataFrame(self.ret).ewm(span=40, min_periods=30).std().to_numpy()
        self.cost = np.array([(FEE + SLIP.get(c, SLIP_OTHER)) / 1e4 for c in self.coins])

    def mask(self, x):
        return np.where(self.live & np.isfinite(x), x, 0.0)


def momentum(p, n):
    """n-day move in units of its own expected size."""
    return (p.lc - pd.DataFrame(p.lc).shift(n).to_numpy()) / (p.sd * np.sqrt(n))


def risk_weights(p, score):
    """Score to capital weights: equal risk per unit of score."""
    return p.mask(np.nan_to_num(score) / p.sd / ANN)


def scale_to(p, w, target=0.2, cap=1.5, span=60):
    """Scale a whole sleeve to `target` yearly volatility, estimated from what
    these weights would have done on days that are already over, then cap each coin.
    `cap` limits the sum of all positions, long and short, times capital."""
    g = np.nansum(w * np.nan_to_num(p.fwd), axis=1)
    vol = pd.Series(g).shift(2).ewm(span=span, min_periods=30).std().to_numpy() * ANN   # fwd[t] is known after t+2
    k = np.divide(target, vol, out=np.zeros(len(vol)), where=vol > 0)
    gross = np.abs(w).sum(1)
    k = np.minimum(np.nan_to_num(k), np.where(gross > 0, cap / np.maximum(gross, 1e-12), 0.0))
    most = np.array([MOST.get(c, MOST_OTHER) for c in p.coins])
    return np.clip(w * k[:, None], -most, most)


def pnl(p, w, cost_mult=1.0):
    """Daily return on capital after costs, one value per decision day. Turnover
    is measured against the weights after prices have moved them."""
    f = np.nan_to_num(p.fwd)
    drift = np.zeros_like(w)
    drift[1:] = w[:-1] * (1 + f[:-1])
    return (w * f).sum(1) - (np.abs(w - drift) * p.cost).sum(1) * cost_mult


# ------------------------------------------------------------------ sleeves

LOOKBACKS = (10, 20, 40, 80, 160)


def trend(p, only=None):
    """The average of five trend speeds, so no single one has to be picked."""
    s = np.mean([np.tanh(np.nan_to_num(momentum(p, n))) for n in LOOKBACKS], axis=0)
    if only is not None:
        s = s * np.array([c in only for c in p.coins])
    return risk_weights(p, s)


def ranked(p, x):
    """-1 for the lowest coin of the day to +1 for the highest, long and short in
    equal risk. Zero on days with fewer than six coins."""
    r = pd.DataFrame(np.where(p.live, x, np.nan)).rank(axis=1)
    n = r.notna().sum(axis=1)
    z = (r.sub((n + 1) / 2, axis=0)).div((n - 1).clip(lower=1) / 2, axis=0)
    z[n < 6] = np.nan
    return z.to_numpy()


def relative_strength(p):
    """Long the coins that beat the others over 1 to 4 weeks, short the laggards."""
    return risk_weights(p, np.nanmean([np.nan_to_num(ranked(p, momentum(p, n))) for n in (7, 14, 28)], axis=0))


def reversal(p):
    """Long yesterday's losers against yesterday's winners."""
    return risk_weights(p, -np.nan_to_num(ranked(p, p.ret / p.sd)))


def funding_carry(p, span=7):
    """Short the coins whose longs pay the most, long those that pay the least."""
    f = np.where(p.has_funding, p.funding, np.nan)
    f = pd.DataFrame(f).rolling(span, min_periods=span).mean().to_numpy()
    f = np.where(p.days[:, None] < 19_510, np.nan, f)   # Hyperliquid's record starts mid-2023
    return risk_weights(p, -np.nan_to_num(ranked(p, f)))


def quiet_coins(p):
    """Long calm coins, short wild ones, in equal risk."""
    return risk_weights(p, -np.nan_to_num(ranked(p, p.sd)))


# ------------------------------------------------------------------ machine learning

def features(p):
    """About 35 numbers per coin and day, all known at that day's close."""
    df = lambda a: pd.DataFrame(a)
    F = {}
    for n in (1, 3, 7, 14, 28, 56, 112):
        m = momentum(p, n)
        F[f"mom{n}"], F[f"rank_mom{n}"] = m, ranked(p, m)
    b = p.coins.index("BTC")
    for n in (3, 14, 56):
        F[f"btc_mom{n}"] = np.repeat(momentum(p, n)[:, [b]], len(p.coins), 1)
    sd5 = df(p.ret).rolling(5).std().to_numpy()
    sd90 = df(p.ret).rolling(90, min_periods=60).std().to_numpy()
    F["vol_now"], F["vol_ratio"] = p.sd * ANN, sd5 / sd90
    F["btc_vol"] = np.repeat((p.sd * ANN)[:, [b]], len(p.coins), 1)
    lu = np.log(np.where(p.usd > 0, p.usd, np.nan))
    F["volume_jump"] = lu - df(lu).rolling(30, min_periods=20).mean().to_numpy()
    F["volume_trend"] = df(lu).rolling(7).mean().to_numpy() - df(lu).rolling(60, min_periods=30).mean().to_numpy()
    F["signed_volume"] = (df(np.sign(p.ret) * p.usd).rolling(14).sum() / df(p.usd).rolling(14).sum()).to_numpy()
    for n in (20, 90):
        h, l = df(p.high).rolling(n).max().to_numpy(), df(p.low).rolling(n).min().to_numpy()
        F[f"channel{n}"] = (p.close - l) / np.where(h > l, h - l, np.nan)
    F["skew"] = df(p.ret).rolling(30).skew().to_numpy()
    F["range"] = np.log(p.high / p.low) / p.sd
    F["close_in_range"] = (p.close - p.low) / np.where(p.high > p.low, p.high - p.low, np.nan)
    F["funding"] = df(p.funding).rolling(3).mean().to_numpy() * 365
    F["funding_change"] = F["funding"] - df(p.funding).rolling(30, min_periods=10).mean().to_numpy() * 365
    F["breadth"] = np.repeat((np.where(p.live, momentum(p, 28) > 0, 0).sum(1) / np.maximum(p.live.sum(1), 1))[:, None], len(p.coins), 1)
    names = list(F)
    return names, np.stack([F[k] for k in names], axis=2)


def learned(p, kind, horizon=5, retrain=60, start=500, seeds=3, relative=False):
    """Walk-forward predictions. Every `retrain` days a fresh model learns from the
    past only; the last horizon + 2 days before it are left out, because their
    outcomes were not known yet. Returns a score per coin and day."""
    names, X = features(p)
    f = np.nan_to_num(p.fwd)
    cum = np.cumsum(f, axis=0)
    y = np.full(f.shape, np.nan)
    y[:-horizon] = cum[horizon:] - cum[:-horizon] + f[:-horizon] - f[horizon:]     # sum of fwd[t .. t+h-1]
    y = y / (p.sd * np.sqrt(horizon))
    if relative:
        y = y - pd.DataFrame(np.where(p.live, y, np.nan)).mean(axis=1).to_numpy()[:, None]
    y = np.clip(y, -4, 4)
    T, N, K = X.shape
    use = p.live & np.isfinite(p.sd) & np.isfinite(p.lc)
    out = np.zeros((T, N))
    for a in range(start, T, retrain):
        tr = np.zeros((T, N), bool)
        tr[:a - horizon - 2] = True
        tr &= use & np.isfinite(y)
        te = np.zeros((T, N), bool)
        te[a:a + retrain] = True
        te &= use
        if tr.sum() < 1500 or not te.any():
            continue
        pred, base = _fit(kind, X[tr], y[tr], X[te], seeds)
        out[te] = pred / max(base, 1e-9)
    return out


def _fit(kind, X, y, Z, seeds):
    """Predictions for Z and the spread of the model's own predictions on X."""
    if kind == "ridge":
        lo, hi = np.nanpercentile(X, [1, 99], axis=0)
        mu, sd = np.nanmean(np.clip(X, lo, hi), 0), np.nanstd(np.clip(X, lo, hi), 0) + 1e-9
        prep = lambda A: np.nan_to_num((np.clip(A, lo, hi) - mu) / sd)
        A = prep(X)
        w = np.linalg.solve(A.T @ A + 0.1 * len(A) * np.eye(A.shape[1]), A.T @ (y - y.mean()))
        return prep(Z) @ w, np.std(A @ w)
    import lightgbm as lgb
    z, s = np.zeros(len(Z)), np.zeros(len(X))
    for seed in range(seeds):
        m = lgb.LGBMRegressor(n_estimators=150, learning_rate=0.03, num_leaves=15, min_child_samples=300, subsample=0.7,
                              subsample_freq=1, colsample_bytree=0.5, reg_lambda=10, random_state=seed, n_jobs=4, verbose=-1)
        m.fit(X, y)
        z += m.predict(Z) / seeds
        s += m.predict(X) / seeds
    return z, s.std()


def learned_weights(p, score, relative=False):
    s = ranked(p, np.where(p.live, score, np.nan)) if relative else np.clip(score, -2, 2) / 2
    return risk_weights(p, smooth(np.nan_to_num(s), 3))


def smooth(x, span):
    """Averages a score over a few days, which cuts trading costs."""
    return pd.DataFrame(x).ewm(span=span).mean().to_numpy()
