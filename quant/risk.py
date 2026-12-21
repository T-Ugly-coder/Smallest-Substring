"""How big to bet, and what leverage does to a result."""
import numpy as np


def max_drawdown(bp):
    """Worst fall from a high point, in percent, for returns that compound."""
    eq = np.cumprod(1 + np.asarray(bp, float) / 1e4)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    return float(100 * (1 - eq / peak).max()) if len(eq) else 0.0


def kelly(bp):
    """The leverage that grows money fastest if the future matched this sample.
    Zero when the edge is not positive: no bet size fixes a losing rule."""
    x = np.asarray(bp, float) / 1e4
    v = x.var(ddof=1) if len(x) > 1 else 0.0
    return max(0.0, x.mean() / v) if v > 0 else 0.0


def safe_size(ts, bp, block_ms, fraction=0.25, cap=2.0, n=2000, seed=1):
    """A cautious size: a quarter of the Kelly bet on the LOW end of the edge (the
    5th percentile of a block bootstrap), never above `cap` times capital."""
    x = np.asarray(bp, float)
    if len(x) < 30:
        return 0.0
    _, b = np.unique(np.asarray(ts) // block_ms, return_inverse=True)
    k = b.max() + 1
    s, c = np.bincount(b, x, k), np.bincount(b, minlength=k)
    pick = np.random.default_rng(seed).integers(0, k, (n, k))
    low = np.quantile(s[pick].sum(1) / c[pick].sum(1), 0.05) / 1e4
    v = (x / 1e4).var(ddof=1)
    return float(np.clip(fraction * low / v, 0.0, cap)) if v > 0 else 0.0


def liquidation_odds(bars, leverage, hours, maintenance=0.005, side=1):
    """Share of start times in which a position opened at `leverage` and left
    alone would have been liquidated within `hours`, on past 1-minute bars."""
    step = int(bars.ts.iloc[1] - bars.ts.iloc[0])
    n = int(hours * 3_600_000 // step)
    room = 1 / leverage - maintenance
    o = bars.open.to_numpy(float)
    x = (bars.low if side > 0 else bars.high).to_numpy(float)
    starts = np.arange(0, len(o) - n, max(1, 900_000 // step))  # every 15 minutes
    w = np.lib.stride_tricks.sliding_window_view(x, n)[starts]
    worst = w.min(1) / o[starts] - 1 if side > 0 else 1 - w.max(1) / o[starts]
    return float((worst <= -room).mean())


def leverage_table(daily_bp, levels=(1, 2, 3, 5, 10)):
    """Growth and worst fall of the same daily returns at each leverage."""
    out = []
    for lev in levels:
        r = np.maximum(-1.0, np.asarray(daily_bp, float) * lev / 1e4)
        out.append({"leverage": lev, "return_pct": 100 * (np.prod(1 + r) - 1), "max_drawdown_pct": max_drawdown(r * 1e4)})
    return out


def simulate_years(daily, leverage, days=365, n=4000, block=20, haircut=0.0, seed=1):
    """Possible years ahead: blocks of real days drawn at random, at `leverage`.
    `haircut` removes that share of the average return first, because live results
    are usually worse than tests. Returns final growth and worst fall per path."""
    x = np.asarray(daily, float)
    x = x - haircut * x.mean()
    rng = np.random.default_rng(seed)
    start = rng.integers(0, len(x), (n, days // block + 1))
    idx = (start[:, :, None] + np.arange(block)).reshape(n, -1)[:, :days] % len(x)
    eq = np.cumprod(np.maximum(0.0, 1 + leverage * x[idx]), axis=1)
    peak = np.maximum(1.0, np.maximum.accumulate(eq, axis=1))
    return eq[:, -1] - 1, (1 - eq / peak).max(1)


def leverage_for_limit(daily, limit=0.3, chance=0.05, haircut=0.5, top=10.0, **k):
    """The most leverage that keeps the chance of falling `limit` from a high
    within a year at or under `chance`, on returns cut by `haircut`."""
    lo, hi = 0.0, top
    for _ in range(12):
        mid = (lo + hi) / 2
        if (simulate_years(daily, mid, haircut=haircut, **k)[1] > limit).mean() > chance:
            hi = mid
        else:
            lo = mid
    return lo
