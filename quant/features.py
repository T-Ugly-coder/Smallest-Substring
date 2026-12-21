"""Signals. Every function returns one value per bar that uses only data up to
that bar's close; thresholds come from trailing windows, never the whole sample.
`tests/test_quant.py` checks this by changing the future and re-computing.
"""
import numpy as np
import pandas as pd


def resample(bars, k):
    """k small bars into one, labelled by open time. Incomplete groups dropped."""
    step = int(bars.ts.iloc[1] - bars.ts.iloc[0])
    g = bars.ts // (step * k)
    a = bars.groupby(g).agg(ts=("ts", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"),
                            close=("close", "last"), btc=("btc", "sum"), n=("ts", "size"))
    a = a[a.n == k].drop(columns="n").reset_index(drop=True)
    return a


def move_z(close, m, vol_window):
    """The last m bars' return, in units of its own trailing volatility. The
    volatility window ends before the move starts, so a jump can't hide itself."""
    c = pd.Series(np.log(np.asarray(close, float)))
    one = c.diff()
    sd = one.rolling(vol_window, min_periods=vol_window // 2).std().shift(m) * np.sqrt(m)
    return ((c - c.shift(m)) / sd).to_numpy()


def fade(z, threshold):
    """Bet against a sharp move."""
    z = np.nan_to_num(z)
    return np.where(np.abs(z) > threshold, -np.sign(z), 0).astype(int)


def trailing_z(x, window, min_periods=None):
    """How unusual x is against the window BEFORE it."""
    s = pd.Series(np.asarray(x, float))
    r = s.shift(1).rolling(window, min_periods=min_periods or window // 2)
    return ((s - r.mean()) / r.std()).to_numpy()


def trailing_rank_signal(x, window, tail=0.1, min_periods=None):
    """+1 in the top tail of the trailing window, -1 in the bottom tail."""
    s = pd.Series(np.asarray(x, float))
    r = s.shift(1).rolling(window, min_periods=min_periods or window // 2)
    return np.where(s > r.quantile(1 - tail), 1, np.where(s < r.quantile(tail), -1, 0))


def trend(close, lookback, long_only=False):
    """Hold the direction of the last `lookback` bars."""
    c = pd.Series(np.asarray(close, float))
    p = np.sign(c - c.shift(lookback)).fillna(0).to_numpy()
    return np.maximum(p, 0) if long_only else p


def breakout(high, low, close, n):
    """Long above the previous n-bar high, short below the previous n-bar low,
    out when the opposite n/2-bar extreme breaks (a Donchian channel)."""
    h, l = pd.Series(high), pd.Series(low)
    up, dn = h.shift(1).rolling(n).max().to_numpy(), l.shift(1).rolling(n).min().to_numpy()
    xu, xd = h.shift(1).rolling(n // 2).max().to_numpy(), l.shift(1).rolling(n // 2).min().to_numpy()
    pos, out = 0, np.zeros(len(close))
    for i, c in enumerate(np.asarray(close, float)):
        if (pos > 0 and c < xd[i]) or (pos < 0 and c > xu[i]):
            pos = 0
        if c > up[i]:
            pos = 1
        elif c < dn[i]:
            pos = -1
        out[i] = pos
    return out


def vol_target(position, close, window, target_ann=0.3, bars_per_year=8760, cap=1.0):
    """Scale a position down when the market is wild, so risk stays even."""
    vol = pd.Series(np.log(np.asarray(close, float))).diff().rolling(window, min_periods=window // 2).std() * np.sqrt(bars_per_year)
    return np.asarray(position) * np.minimum(cap, (target_ann / vol).fillna(0).to_numpy())


def onto_bars(ts_open, step, avail, values, max_age_ms):
    """Latest value whose `avail` is at or before each bar's close; NaN when the
    newest one is older than max_age_ms."""
    close = np.asarray(ts_open) + step
    avail, values = np.asarray(avail), np.asarray(values, float)
    order = np.argsort(avail, kind="stable")
    avail, values = avail[order], values[order]
    i = np.searchsorted(avail, close, side="right") - 1
    ok = i >= 0
    out = np.full(len(close), np.nan)
    out[ok] = np.where(close[ok] - avail[i[ok]] <= max_age_ms, values[i[ok]], np.nan)
    return out


def tape(trades, start_ms, end_ms, step=1000, max_wait_ms=30_000):
    """Price bars from recorded trades. A second with no trades opens at the next
    trade's price (that is what an order would have got), up to max_wait_ms;
    beyond that it is NaN, so holes in the recording are never traded across."""
    grid = np.arange(start_ms // step * step, end_ms, step)
    t = trades[(trades.ts >= grid[0]) & (trades.ts < end_ms)]
    g = t.groupby(t.ts // step * step)
    d = pd.DataFrame({"ts": grid}).merge(
        g.agg(open=("px", "first"), high=("px", "max"), low=("px", "min"), close=("px", "last")).rename_axis("ts").reset_index(),
        on="ts", how="left")
    n = max_wait_ms // step
    d["open"] = d.open.bfill(limit=n)
    d["close"] = d.close.ffill(limit=n)
    for c in ("high", "low"):
        d[c] = d[c].fillna(d.open)
    return d
