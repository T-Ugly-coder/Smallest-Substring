"""The two extra rules of PLAN.md, on top of the bots' own paper book. Nothing in bots/ is changed."""
import numpy as np
import pandas as pd

from bots.book import Book
from bots.panel import REFRESH


def ward(corr, k):
    """Joins the two closest groups until k are left (Ward's method on 2 * (1 - correlation)). Returns a label per row."""
    n = len(corr)
    d = 2 * (1 - corr)
    d = (d + d.T) / 2
    np.fill_diagonal(d, np.inf)
    size, label = np.ones(n), np.arange(n)
    for _ in range(n - k):
        i, j = divmod(int(d.argmin()), n)
        i, j = min(i, j), max(i, j)
        new = ((size + size[i]) * d[i] + (size + size[j]) * d[j] - size * d[i, j]) / (size + size[i] + size[j])
        new[~np.isfinite(d[i]) | ~np.isfinite(d[j])] = np.inf
        new[i] = np.inf
        d[i], d[:, i] = new, new
        d[j], d[:, j] = np.inf, np.inf
        size[i] += size[j]
        label[label == j] = i
    return np.unique(label, return_inverse=True)[1]


def groups(m, k=20, look=250):
    """Group of each listed share on each day, -1 when not listed. Uses closes up to that day only."""
    c = pd.DataFrame(m.close).ffill(limit=5)
    r = c.pct_change(fill_method=None).clip(-0.25, 0.25).to_numpy()
    out, now = np.full(m.close.shape, -1), np.full(m.close.shape[1], -1)
    for t in range(len(r)):
        if t % REFRESH == 0 and m.member[t].any():
            who = np.flatnonzero(m.member[t])
            x = r[max(1, t - look + 1): t + 1, who]
            with np.errstate(all="ignore"):
                x = np.nan_to_num(x - np.nanmean(x, 1, keepdims=True))
                z = np.nan_to_num(x / np.sqrt((x * x).sum(0)))
            now = np.full_like(now, -1)
            now[who] = ward(z.T @ z, min(k, len(who)))
        out[t] = now
    return np.where(m.member, out, -1)


def shuffled(g, rng):
    """Fake groups: the same sizes on every day, with other shares in them. A share tends to stay with its fake group."""
    key, out, last, row = rng.random(g.shape[1]), np.full_like(g, -1), None, None
    for t in range(len(g)):
        if last is None or not np.array_equal(g[t], last):
            last, row = g[t], np.full(g.shape[1], -1)
            who = np.flatnonzero(last >= 0)
            row[who[np.argsort(key[who])]] = np.sort(last[who])
        out[t] = row
    return out


def weak_fund(m, n=200):
    b = pd.Series(m.bench_close)
    return (b < b.rolling(n, min_periods=int(0.75 * n)).mean()).to_numpy()


def weak_breadth(m, n=200):
    c = pd.DataFrame(m.close).ffill(limit=5)
    avg = c.rolling(n, min_periods=int(0.75 * n)).mean().to_numpy()
    ok = m.member & np.isfinite(avg)
    with np.errstate(all="ignore"):
        return ((c.to_numpy() > avg) & ok).sum(1) < 0.5 * ok.sum(1)


class RuleBook(Book):
    """Sells exactly as the bots do. Only the list of new buys can be shorter or different."""

    def orders(self, day, score, avoid, group, limit, places):
        """`group`: share -> group number. `limit`: most shares from one group. `places`: most shares held while buying."""
        self.decide(day, score, avoid)
        if limit is None and places >= self.r.slots:
            return
        score = {k: round(float(v), 9) for k, v in score.items()}
        staying = [k for k in self.pos if k not in self.sells]
        free, used = min(places, self.r.slots) - len(staying), {}
        for k in staying:
            used[group.get(k, k)] = used.get(group.get(k, k), 0) + 1
        self.buys = []
        for k in sorted(score, key=lambda k: (-score[k], k)):
            if len(self.buys) >= free or score[k] <= 0:
                break
            if k in self.pos or k in avoid:
                continue
            g = group.get(k, k)
            if limit is not None and used.get(g, 0) >= limit:
                continue
            used[g] = used.get(g, 0) + 1
            self.buys.append(k)


def run(m, score, rules, start, group=None, limit=None, weak=None, places=5, out=None, interest=0.0):
    """Like bots.book.replay, with the two rules. `out`: day x share, True = can't be bought that day."""
    T, sym = len(m.dates), m.symbols
    b, value, trades, held = RuleBook(rules), np.full(T, rules.capital), [], np.full(m.close.shape, False)
    cash = np.ones(T)
    for t in range(start, T):
        day = str(m.dates[t].date())
        if t > start:
            b.cash *= 1 + interest / 248
            want = set(b.buys) | set(b.sells)
            j = [m.col[k] for k in want]
            trades += b.fill(day, dict(zip(want, m.open[t, j])), dict(zip(want, m.high[t, j])), dict(zip(want, m.low[t, j])), m.bench_open[t])
        b.mark({k: m.close[t, m.col[k]] for k in b.pos})
        w = np.flatnonzero(m.member[t] & np.isfinite(score[t]))
        names = sym[w]
        b.orders(day, dict(zip(names, score[t, w])), () if out is None else set(names[out[t, w]]),
                 {} if limit is None else dict(zip(names, group[t, w])), limit, places if weak is not None and weak[t] else rules.slots)
        value[t] = b.value()
        cash[t] = b.cash / value[t]
        held[t, [m.col[k] for k in b.pos]] = True
    return value, trades, held, cash
