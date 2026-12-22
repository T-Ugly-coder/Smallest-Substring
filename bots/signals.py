"""What each bot looks at. Every number for day t uses only prices up to the close of day t.

Each signal has a common-sense direction, its `prior`: +1 if more of it should be good, -1 if bad,
0 if the bot has no opinion until it has learned one."""
import numpy as np
import pandas as pd


def _roll(x, n, how, least=None):
    return getattr(pd.DataFrame(x).rolling(n, min_periods=least or max(2, int(n * 0.8))), how)().to_numpy()


def _lag(x, n):
    return np.vstack([np.full((n, x.shape[1]), np.nan), x[:-n]])


def rank(x, member):
    """Each day, places the pickable shares from -0.5 (lowest) to +0.5 (highest). No data = 0, the middle."""
    v = pd.DataFrame(np.where(member, x, np.nan)).replace([np.inf, -np.inf], np.nan)
    r = v.rank(axis=1)
    n = r.count(axis=1).to_numpy()[:, None]
    with np.errstate(all="ignore"):
        return np.nan_to_num((r.to_numpy() - 0.5) / n - 0.5)


def india_chart(p):
    c = pd.DataFrame(p.close).ffill(limit=5).to_numpy()
    with np.errstate(all="ignore"):
        ret = c / _lag(c, 1) - 1
        f = {
            "12-month trend": (_lag(c, 20) / _lag(c, 250) - 1, 1),
            "6-month trend": (_lag(c, 20) / _lag(c, 125) - 1, 1),
            "near yearly high": (c / _roll(p.high, 250, "max"), 1),
            "above 200-day average": (c / _roll(c, 200, "mean") - 1, 1),
            "last month's move": (c / _lag(c, 20) - 1, 0),
            "last week's move": (c / _lag(c, 5) - 1, -1),
            "jumpiness": (_roll(ret, 60, "std"), -1),
        }
    return f


def india_volume(p):
    c = pd.DataFrame(p.close).ffill(limit=5).to_numpy()
    v = np.nan_to_num(p.turnover)
    with np.errstate(all="ignore"):
        up = np.sign(c / _lag(c, 1) - 1)
        up = np.nan_to_num(up)
        f = {
            "volume this week against normal": (np.log(_roll(v, 5, "mean") / _roll(v, 60, "mean")), 1),
            "volume this month against normal": (np.log(_roll(v, 20, "mean") / _roll(v, 120, "mean")), 0),
            "volume on up days, 1 month": (_roll(v * up, 20, "sum") / _roll(v, 20, "sum"), 1),
            "volume on up days, 3 months": (_roll(v * up, 60, "sum") / _roll(v, 60, "sum"), 1),
            "delivery share against normal": (_roll(p.delivery, 20, "mean", 10) / _roll(p.delivery, 120, "mean", 60), 1),
            "delivery on up days": (_roll(p.delivery * up, 20, "mean", 10), 1),
        }
    return f


def stack_ranked(features, member):
    names = list(features)
    x = np.stack([rank(features[k][0], member) for k in names], axis=2)
    return names, x, np.array([features[k][1] for k in names], float)


def btc_chart(close):
    c = close[:, None]
    with np.errstate(all="ignore"):
        ret = c / _lag(c, 1) - 1
        sd = _roll(ret, 60, "std", 30)
        f = {f"{n}-day trend": (np.tanh((c / _lag(c, n) - 1) / (sd * np.sqrt(n))), 1) for n in (10, 30, 60, 120)}
        f["above 200-day average"] = (np.tanh((c / _roll(c, 200, "mean") - 1) / (sd * np.sqrt(100))), 1)
    return f


def btc_volume(close, turnover):
    c, v = close[:, None], turnover[:, None]
    with np.errstate(all="ignore"):
        up = np.sign(c / _lag(c, 1) - 1)
        return {f"volume on up days, {n} days": (np.tanh(_roll(v * up, n, "sum", n) / _roll(v, n, "sum", n) * np.sqrt(n) / 2), 1)
                for n in (10, 20, 50)}


def btc_news(tone):
    """`tone` is one number per day, NaN where GDELT had nothing."""
    x = pd.Series(tone).ffill(limit=5)
    # Medians, because on days with few articles the tone can jump to extreme values.
    m = {n: x.rolling(n, min_periods=max(2, n // 2)).median() for n in (5, 20, 30, 120)}
    sd = 1.4826 * (x - m[120]).abs().rolling(120, min_periods=60).median()
    return {"news tone, this week against this month": (np.tanh((m[5] - m[30]) / sd).to_numpy()[:, None], 1),
            "news tone, this month against 4 months": (np.tanh((m[20] - m[120]) / sd).to_numpy()[:, None], 1)}


def stack_signed(features):
    names = list(features)
    x = np.stack([np.nan_to_num(features[k][0]) for k in names], axis=2)
    return names, x, np.array([features[k][1] for k in names], float)


def future_move(open_, close, member, days):
    """What the models learn to predict: the move from the next open to the open `days` later.
    For shares it is the place among the day's shares. Known only `days` + 1 days later."""
    fwd = np.full_like(open_, np.nan)
    with np.errstate(all="ignore"):
        fwd[:-days - 1] = open_[days + 1:] / open_[1:-days] - 1
    if open_.shape[1] > 1:
        ok = np.isfinite(fwd) & member
        return rank(np.where(ok, fwd, np.nan), ok), ok
    with np.errstate(all="ignore"):
        sd = _roll(close / _lag(close, 1) - 1, 60, "std", 30)
        y = np.clip(fwd / (sd * np.sqrt(days)), -2, 2)
    return np.nan_to_num(y), np.isfinite(y)
