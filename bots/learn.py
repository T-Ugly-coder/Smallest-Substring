"""How the team adapts: models that retrain and must win their place, and votes that move with results.

Nothing here can see the future. A model graded or trained on day t only uses moves that had
finished by the close of day t, and a vote on day t only uses results up to that close."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Settings:
    days: int            # how far ahead the models predict
    every: int = 20      # sessions between retrainings
    window: int = 756    # sessions of training data (about three years)
    least: int = 250     # sessions needed before the first retraining
    exam: int = 250      # sessions held back to grade old against new
    sure: float = 2.0    # how many standard errors better the new model has to be
    pull: float = 1.0    # how hard models are pulled back to the common-sense setting
    strength: float = 0.08  # size of the common-sense setting


def fit(xx, xy, n, var, prior, pull):
    """Ridge regression that shrinks towards `prior` instead of towards zero."""
    k = pull * n * var
    return prior + np.linalg.solve(xx + k * np.eye(len(prior)), xy - xx @ prior)


def contest(new, old, x, y, ok, block):
    """Grades two models on days neither was trained on. Returns both scores and how sure we are that
    the new one is better, in standard errors. Days are grouped into blocks as long as the forecast,
    because forecasts on neighbouring days are about nearly the same move."""
    part = []
    for beta in (old, new):
        s = np.where(ok, x @ beta, 0.0)
        part.append((s * y).sum(1) / np.sqrt(max((s * s).sum(), 1e-18) * max((ok * y * y).sum(), 1e-18)))
    d = part[1] - part[0]
    n = len(d) // block
    b = d[len(d) - n * block:].reshape(n, block).sum(1)
    sd = b.std(ddof=1)
    return part[0].sum(), part[1].sum(), float(b.mean() / sd * np.sqrt(n)) if sd > 0 else 0.0


def walk(x, y, ok, direction, s, learn=True):
    """Runs a bot through time. Returns its raw score each day, the model used and a log of retrainings."""
    T, _, K = x.shape
    prior = s.strength * direction / max(1.0, np.abs(direction).sum())
    beta, betas, log = prior, np.empty((T, K)), []
    w = ok[..., None] * x
    cxx = np.concatenate([np.zeros((1, K, K)), np.cumsum(np.einsum("tnk,tnj->tkj", w, x), 0)])
    cxy = np.concatenate([np.zeros((1, K)), np.cumsum(np.einsum("tnk,tn->tk", w, y), 0)])
    cn = np.concatenate([[0.0], np.cumsum(ok.sum(1))])
    live = np.flatnonzero(np.abs(x).sum((1, 2)) > 0)
    first = live[0] if len(live) else T
    for t in range(T):
        if learn and t % s.every == 0:
            g1 = t - s.days            # a move that starts at the open of day i + 1 ends at the open of day i + 1 + days,
            g0 = g1 - s.exam           # so rows i < t - days are finished by the close of day t
            e = g0 - s.days - 1        # gap, so no training row overlaps the exam
            b = max(first, e - s.window)
            if e - b >= s.least:
                n = cn[e] - cn[b]
                xx = cxx[e] - cxx[b]
                new = fit(xx, cxy[e] - cxy[b], n, np.trace(xx) / K / n, prior, s.pull)
                a_old, a_new, z = contest(new, beta, x[g0:g1], y[g0:g1], ok[g0:g1], s.days)
                won = z > s.sure
                if won:
                    beta = new
                log.append((t, a_old, a_new, won))
        betas[t] = beta
    return np.einsum("tnk,tk->tn", x, betas), betas, log


def votes(ret, start=None, every=5, half_life=120, low=0.10, high=0.70, step=0.05, trial=0.10, trial_days=40, learn=True):
    """Each bot's share of the vote, day by day.

    `ret` is the daily result after costs of each bot's own book. Every `every` sessions the bots are
    compared on those results, with recent days counting more, and each vote moves towards its target
    by at most `step`. `start` gives the first day of a bot that joined late: it gets a fixed trial
    vote until it has `trial_days` of results."""
    T, B = ret.shape
    start = np.zeros(B, int) if start is None else np.asarray(start)
    out = np.zeros((T, B))
    decay = 0.5 ** (1 / half_life)
    old = start == 0
    v = np.where(old, 1.0 / max(1, old.sum()), 0.0)
    m, s2, n, n2 = np.zeros(B), np.zeros(B), np.zeros(B), np.zeros(B)
    for t in range(T):
        here = start <= t
        joined = here & (old | (t - start >= trial_days))
        r = np.where(here, ret[t], 0.0)
        r = np.where(here, r - (r[joined].mean() if joined.any() else 0.0), 0.0)
        m, s2 = decay * m + r, decay * s2 + r * r
        n, n2 = decay * n + here, decay ** 2 * n2 + here
        if learn and t and t % every == 0 and joined.sum() > 1 and n[joined].min() >= 40:
            mean = m / np.maximum(n, 1)
            sd = np.sqrt(np.maximum(s2 / np.maximum(n, 1) - mean ** 2, 1e-12))
            z = mean / sd * np.sqrt(n ** 2 / np.maximum(n2, 1e-9))   # how sure we are that it beat the others
            pull = np.where(joined, np.exp(0.5 * np.clip(z, -4, 4)), 0.0)
            want = cap(pull / pull.sum(), joined, low, high)
            v = np.where(joined, v, 0.0)
            v = np.where(joined, np.maximum(v, 1e-9), 0.0) / max(v.sum(), 1e-9)
            v = v + move(want - v, step)
        share = v.copy()
        late = here & ~joined
        if late.any():
            share = share * (1 - trial * late.sum()) + trial * late
        out[t] = share
    return out


def cap(w, joined, low, high):
    """Keeps every vote between `low` and `high` while they still add up to one."""
    w = w.copy()
    for _ in range(50):
        w = np.where(joined, np.clip(w, low, high), 0.0)
        gap = 1 - w.sum()
        room = joined & ((w < high - 1e-12) if gap > 0 else (w > low + 1e-12))
        if abs(gap) < 1e-9 or not room.any():
            break
        w[room] += gap / room.sum()
    return w


def move(change, step):
    """Scales a change of votes down so that no vote moves more than `step`; it still adds up to zero."""
    big = np.abs(change).max()
    return change if big <= step else change * step / big
