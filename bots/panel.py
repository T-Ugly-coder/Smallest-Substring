"""Turns the raw files into aligned tables: one row per trading day, one column per share."""
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

UNIVERSE = 200       # most traded shares the bots may pick from
REFRESH = 20         # sessions between refreshes of that list
FUND = "NIFTYBEES"   # the oldest Nifty 50 index fund: what "just hold the index" means here
FUNDS = re.compile(r"BEES|ETF|LIQUID|^LIQ|GILT|SENSEX|NIFTY|^GOLD(?!IAM)|^SILVER(?!TUC)|^MOM\d|^MON100|^HNGSNG|^MAFANG|GOLD\d?$|SILVER$|^SETF|^ICICIB22|^CPSE|^ABSLNN|^AXISGOLD|^GROWWGOLD|^GROWWSLVR")


@dataclass
class Panel:
    """Prices adjusted for splits and bonuses. `member` says who was in the pickable list on each day."""
    dates: pd.DatetimeIndex
    symbols: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    turnover: np.ndarray
    delivery: np.ndarray   # share of the volume taken for delivery, 0..1
    member: np.ndarray
    fund_open: np.ndarray
    fund_close: np.ndarray
    notes: list


def rename(d, changes):
    """Carries a share's history over to its new symbol."""
    changes = changes[changes.old != changes.new].sort_values("date")
    sym, date = d.symbol.to_numpy(object).copy(), d.date.to_numpy()
    where = {k: np.asarray(v) for k, v in d.groupby("symbol").indices.items()}
    for old, new, when in zip(changes.old, changes.new, changes.date):
        i = where.get(old)
        if i is None:
            continue
        move = i[(date[i] < np.datetime64(when)) & (sym[i] == old)]
        if len(move):
            sym[move] = new
            where[new] = np.concatenate([where.get(new, np.empty(0, int)), move])
            where[old] = np.setdiff1d(i, move)
    d = d.assign(symbol=sym)
    return d.sort_values("turnover").drop_duplicates(["date", "symbol"], keep="last")


def factors(open_, prev, dates, symbols, actions):
    """What to multiply old prices by. A listed action is used only if the price gap on the day
    agrees with it. Big gaps that nobody announced and that look like a plain split are used too."""
    adj, notes = np.ones_like(open_, dtype="float64"), []
    col = {s: j for j, s in enumerate(symbols)}
    done = set()
    for s, when, f in zip(actions.symbol, actions.date, actions.factor):
        j, i = col.get(s), dates.searchsorted(when)
        if j is None or i >= len(dates) or i == 0 or (i, j) in done:
            continue
        # The share may not trade on the ex-date itself.
        while i < len(dates) and not np.isfinite(open_[i, j]):
            i += 1
        if i >= len(dates) or (dates[i] - when).days > 30:
            continue
        gap = open_[i, j] / prev[i, j]
        if np.isnan(f):
            if gap < 0.85:      # holders got something else worth the difference
                adj[i, j] *= gap
        elif 0.7 < gap / f < 1.43:
            adj[i, j] *= f
        else:
            notes.append(f"{s} {dates[i]:%Y-%m-%d}: announced factor {f:.3g}, price says {gap:.3g}, not applied")
            continue
        done.add((i, j))
    simple = np.array([1 / 2, 1 / 5, 1 / 10, 1 / 4, 1 / 3, 2 / 3, 2 / 5, 1 / 20])
    with np.errstate(all="ignore"):
        gap = open_ / prev
    for i, j in zip(*np.where((gap < 0.6) & (adj == 1.0))):
        k = np.argmin(abs(np.log(gap[i, j] / simple)))
        ok = abs(np.log(gap[i, j] / simple[k])) < 0.08
        if ok:
            adj[i, j] = simple[k]
        notes.append(f"{symbols[j]} {dates[i]:%Y-%m-%d}: opened at {gap[i, j]:.2f} of the last close with nothing announced, "
                     + ("treated as a split" if ok else "kept as a real fall"))
    # A factor on day i applies to every day before i.
    after = np.cumprod(adj[::-1], axis=0)[::-1]
    return np.vstack([after[1:], np.ones((1, after.shape[1]))]), notes


def rolling_median(x, n):
    return pd.DataFrame(x).rolling(n, min_periods=n // 2).median().to_numpy()


def members(turnover, eq, close, age, size=UNIVERSE, every=REFRESH):
    """The most traded shares, judged only on the 60 sessions before each refresh."""
    med, m = rolling_median(np.nan_to_num(turnover), 60), np.zeros(turnover.shape, bool)
    now = np.zeros(turnover.shape[1], bool)
    for t in range(turnover.shape[0]):
        if t % every == 0 and t >= 60:
            v = np.where((age[t] >= 250) & eq[t] & (close[t] >= 5), np.nan_to_num(med[t]), 0.0)
            now = np.zeros_like(now)
            top = np.argsort(-v)[:size]
            now[top[v[top] > 0]] = True
        m[t] = now
    return m


def build(raw, actions, names):
    d = rename(raw, names["changes"])
    acts = actions.copy()
    for old, new, when in names["changes"].sort_values("date")[["old", "new", "date"]].itertuples(index=False):
        acts.loc[(acts.symbol == old) & (acts.date < when), "symbol"] = new
    dates = pd.DatetimeIndex(np.sort(d.date.unique()))

    fund = d[d.symbol == FUND].set_index("date").reindex(dates)
    d = d[~(d.symbol.isin(names["funds"]) | d.symbol.str.contains(FUNDS))]
    # Keep only shares that were ever near the top, which cuts the tables to a fifth.
    d = d[d.symbol.isin(d.groupby("symbol").turnover.quantile(0.9).nlargest(1100).index)]
    symbols = np.sort(d.symbol.unique())
    wide = {c: d.pivot(index="date", columns="symbol", values=c).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
            for c in ("open", "high", "low", "close", "prev", "volume", "turnover", "delivered")}
    eq = d.pivot(index="date", columns="symbol", values="eq").reindex(index=dates, columns=symbols).to_numpy(dtype=object) == True  # noqa: E712
    adj, notes = factors(wide["open"], wide["prev"], dates, symbols, acts)
    age = np.cumsum(np.isfinite(wide["close"]), axis=0)
    member = members(wide["turnover"], eq, wide["close"], age)
    fadj, fn = factors(fund.open.to_numpy(float)[:, None], fund.prev.to_numpy(float)[:, None], dates, np.array([FUND]),
                       acts[acts.symbol == FUND])
    ever = member.any(0)
    notes = [n for n in notes if n.split()[0] in set(symbols[ever])] + fn
    with np.errstate(all="ignore"):
        delivery = np.clip(wide["delivered"] / wide["volume"], 0, 1)
    pick = lambda x: x[:, ever]  # noqa: E731
    return Panel(dates, symbols[ever], *(pick(wide[c] * adj) for c in ("open", "high", "low", "close")),
                 pick(wide["turnover"]), pick(delivery), pick(member),
                 pd.Series(fund.open.to_numpy(float) * fadj[:, 0]).ffill().to_numpy(),
                 pd.Series(fund.close.to_numpy(float) * fadj[:, 0]).ffill().to_numpy(), notes)
