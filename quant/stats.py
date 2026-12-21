"""Is a result real, or the luckiest of many tries?"""
from statistics import NormalDist

import numpy as np

N = NormalDist()
EULER = 0.5772156649


def block_ci(ts, x, block_ms, n=4000, seed=1, level=0.95):
    """Mean of x with a bootstrap interval that resamples whole time blocks,
    because trades close together share the same market and are not independent.
    Returns (mean, low, high, two-sided p-value for mean = 0)."""
    x = np.asarray(x, float)
    if len(x) < 5:
        return (x.mean() if len(x) else np.nan), np.nan, np.nan, np.nan
    _, b = np.unique(np.asarray(ts) // block_ms, return_inverse=True)
    k = b.max() + 1
    s, c = np.bincount(b, x, k), np.bincount(b, minlength=k)
    if k < 5:
        return x.mean(), np.nan, np.nan, np.nan
    pick = np.random.default_rng(seed).integers(0, k, (n, k))
    m = s[pick].sum(1) / c[pick].sum(1)
    lo, hi = np.quantile(m, [(1 - level) / 2, (1 + level) / 2])
    p = (1 + np.sum(np.abs(m - x.mean()) >= abs(x.mean()))) / (n + 1)
    return x.mean(), lo, hi, p


def sharpe(daily_bp):
    """Annualised, 365 trading days."""
    x = np.asarray(daily_bp, float)
    s = x.std(ddof=1)
    return 0.0 if s == 0 else x.mean() / s * np.sqrt(365)


def deflated_sharpe(daily_bp, tried):
    """Probability that the true Sharpe is above zero after allowing for having
    picked the best of `tried` variants (Bailey & Lopez de Prado). About 0.95 is
    the usual bar. With no edge anywhere, a daily Sharpe measured over t days
    scatters by 1/sqrt(t), and that sets how good the luckiest one looks."""
    x = np.asarray(daily_bp, float)
    t = len(x)
    if x.std() == 0:
        return 0.0
    sr = sharpe(x) / np.sqrt(365)
    z = (x - x.mean()) / x.std()
    skew, kurt = (z ** 3).mean(), (z ** 4).mean()
    lucky = 0.0 if tried < 2 else ((1 - EULER) * N.inv_cdf(1 - 1 / tried)
                                   + EULER * N.inv_cdf(1 - 1 / (tried * np.e))) / np.sqrt(t)
    return N.cdf((sr - lucky) * np.sqrt(t - 1) / np.sqrt(max(1e-9, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2)))


def luck_p(daily_matrix, n=2000, block=5, seed=1):
    """Hansen's test for superior predictive ability. Rows are days, columns are
    every variant tried. Returns the chance that the best one looks this good
    when none has an edge. Hopeless variants don't dilute it, which they would in
    White's plain reality check. Whole blocks of days are resampled. On random data
    it cries wolf in 7 to 10% of cases at p < 0.05, so read borderline values as no."""
    x = np.asarray(daily_matrix, float)
    x = x[:, x.std(0) > 0]
    t = len(x)
    rng = np.random.default_rng(seed)
    idx = [((rng.integers(0, t, t // block + 1)[:, None] + np.arange(block)).ravel()[:t] % t) for _ in range(n)]
    mean = x.mean(0)
    boot = np.array([x[i].mean(0) for i in idx])
    se = boot.std(0)
    best = max(0.0, (mean / se).max())
    centre = np.where(mean / se < -np.sqrt(2 * np.log(np.log(t))), 0.0, mean)
    top = ((boot - centre) / se).max(1)
    # a hopeless variant keeps its own bad mean, so it can never be the lucky one
    return (np.sum(np.maximum(top, 0) >= best) + 1) / (n + 1)


def holm(p):
    """p-values adjusted for the number of tests."""
    p = np.asarray(p, float)
    out, run = np.full(len(p), np.nan), 0.0
    ok = np.flatnonzero(np.isfinite(p))
    for r, i in enumerate(ok[np.argsort(p[ok])]):
        run = max(run, min(1.0, p[i] * (len(ok) - r)))
        out[i] = run
    return out


def trades_needed(mean_bp, sd_bp, power=0.8, alpha=0.05):
    """How many independent trades it takes to tell this mean from zero."""
    if not mean_bp:
        return np.inf
    return (sd_bp / abs(mean_bp)) ** 2 * (N.inv_cdf(1 - alpha / 2) + N.inv_cdf(power)) ** 2
