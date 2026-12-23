"""Puts the bots together for each market: scores, votes and the final picker."""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import signals as S
from .book import BITCOIN, SHARES, replay
from .learn import Settings, votes, walk

LEARN = {"shares": Settings(days=20), "bitcoin": Settings(days=10, window=1095, least=365, exam=365, pull=5.0, strength=0.2, every=28)}
RULES = {"shares": SHARES, "bitcoin": BITCOIN}
NEWS_HALF_LIFE = 3   # sessions until a headline counts half


@dataclass
class Market:
    name: str
    dates: pd.DatetimeIndex
    symbols: np.ndarray
    open: np.ndarray        # the price an order gets that morning
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    member: np.ndarray
    bench_open: np.ndarray
    bench_close: np.ndarray
    features: dict          # bot -> (signal names, values, common-sense directions)
    late: dict = field(default_factory=dict)   # bot -> (first day, ready-made score)

    def __post_init__(self):
        self.col = {s: j for j, s in enumerate(self.symbols)}


def shares_market(p, news=None):
    """`news` is the saved log of headline scores: date (session it was used after), symbol, score."""
    m = Market("shares", p.dates, p.symbols, p.open, p.high, p.low, p.close, p.member, p.fund_open, p.fund_close,
               {"chart": S.stack_ranked(S.india_chart(p), p.member), "volume": S.stack_ranked(S.india_volume(p), p.member)})
    if news is not None and len(news):
        d = pd.to_datetime(news.date)
        x = np.zeros(p.close.shape)
        for day, sym, v in zip(d, news.symbol, news.score):
            t = p.dates.searchsorted(day)
            if t < len(p.dates) and p.dates[t] == day and sym in m.col:
                x[t, m.col[sym]] += v
        keep = 0.5 ** (1 / NEWS_HALF_LIFE)
        for t in range(1, len(x)):
            x[t] += keep * x[t - 1]
        first = int(p.dates.searchsorted(d.min()))
        if first < len(p.dates):
            m.late["news"] = (first, 0.5 * np.tanh(x))   # -0.5 to 0.5 like the others, 0 = no news
    return m


def btc_market(daily, hourly, tone):
    """A decision made at the UTC day's close (5:30 AM in India) fills at 03:00 UTC (8:30 AM in India)."""
    d = daily.assign(date=pd.to_datetime(daily.ts, unit="ms")).set_index("date")
    d = d.reindex(pd.date_range(d.index[0], d.index[-1]))
    h = hourly.assign(date=pd.to_datetime(hourly.ts, unit="ms"))
    h = h[h.date.dt.hour == 3]
    fill = h.set_index(h.date.dt.normalize()).open.reindex(d.index)
    fill = fill.fillna(d.open).to_numpy(float)
    c = d.close.ffill().to_numpy(float)
    one = lambda x: np.asarray(x, float)[:, None]  # noqa: E731
    t = tone.reindex(d.index).to_numpy(float) if tone is not None and len(tone) else np.full(len(d), np.nan)
    f = {"chart": S.stack_signed(S.btc_chart(c)), "volume": S.stack_signed(S.btc_volume(c, d.turnover.fillna(0).to_numpy(float)))}
    if np.isfinite(t).any():
        f["news"] = S.stack_signed(S.btc_news(t))
    # high and low differ, so no limit-lock is ever assumed for Bitcoin
    return Market("bitcoin", d.index, np.array(["BTC"]), one(fill), one(d.high), one(d.low), one(c), np.isfinite(one(c)), fill, c, f)


@dataclass
class Result:
    bots: list
    score: dict        # bot, "team", "fixed" -> score per day and share
    value: dict        # the same -> daily value of its paper book
    trades: dict
    held: dict
    votes: np.ndarray
    models: dict       # bot -> (signal names, setting per day, retraining log)
    start: int


def day_returns(value):
    return np.concatenate([[0.0], value[1:] / value[:-1] - 1])


def run(m, learn_models=True, learn_votes=True, extras=True):
    """Replays everything up to the last day in `m`. The live run uses the last row."""
    s, rules = LEARN[m.name], RULES[m.name]
    T, N = m.close.shape
    y, ok = S.future_move(m.open, m.close, m.member, s.days)
    first = [np.flatnonzero(np.abs(x).sum((1, 2)) > 0) for _, x, _ in m.features.values()]
    start = int(first[0][0]) if len(first[0]) else 0
    if m.name == "bitcoin":
        start = max(start, 200)     # the longest average needs 200 days
    score, models = {}, {}

    def tidy(raw, direction):
        if N > 1:
            return S.rank(raw, m.member)
        return np.clip(raw / s.strength, -1, 1)

    fixed = {}
    for b, (names, x, direction) in m.features.items():
        raw, betas, log = walk(x, y, ok, direction, s, learn_models)
        score[b] = tidy(raw, direction)
        models[b] = (names, betas, log)
        fixed[b] = tidy(walk(x, y, ok, direction, s, False)[0], direction)
    joined = np.zeros(len(score), int).tolist()
    for b, (day, sc) in m.late.items():
        score[b] = sc
        joined.append(day)
    bots = list(score)
    value, trades, held = {}, {}, {}
    for b in bots:
        value[b], trades[b], _, held[b] = replay(m, score[b], rules, start)
    ret = np.stack([day_returns(value[b]) for b in bots], 1)[start:]
    v = np.zeros((T, len(bots)))
    v[start:] = votes(ret, np.maximum(0, np.array(joined) - start), learn=learn_votes)
    v[:start] = v[start]
    # The fixed team gives every tested bot the same say, for ever.
    score["fixed"] = np.mean([fixed[b] for b in fixed], 0)
    score["team"] = sum(v[:, i][:, None] * score[b] for i, b in enumerate(bots))
    for b in ("team", "fixed") if extras else ("team",):
        value[b], trades[b], _, held[b] = replay(m, score[b], rules, start)
    return Result(bots, score, value, trades, held, v, models, start)
