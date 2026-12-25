"""Why did a paper trade lose? Works it out from what the bots recorded, without guessing beyond it.

Two things are kept apart. The CAUSE is what happened after the buy (the whole market fell, one bad day...).
A WARNING SIGN was already visible before the buy. Only warning signs can be learned from, because
nobody knows the cause in advance. The rules below were fixed before they were run on past trades."""
import numpy as np
import pandas as pd

CAUSES = {
    "charges": "The price held, but charges ate the result",
    "market": "The whole market fell",
    "news": "One bad day, with bad news that day",
    "shock": "One bad day, with no news on record",
    "swing": "Ordinary ups and downs",
    "timing": "It was well up first, then gave it back",
    "wrong": "The pick was wrong: it slid more than is normal",
    "unknown": "Unknown",
}


def _lag(x, n):
    return np.vstack([np.full((n, x.shape[1]), np.nan), x[:-n]])


def usual_day(close):
    """Size of a normal daily move over the last 60 sessions."""
    c = pd.DataFrame(close).ffill(limit=5)
    return c.pct_change(fill_method=None).rolling(60, min_periods=30).std().to_numpy()


def warnings(m, score):
    """Warning signs per day and share, all known at that day's close: {words: True/False table}."""
    c = pd.DataFrame(m.close).ffill(limit=5).to_numpy()
    sd, bench = usual_day(m.close), pd.Series(m.bench_close)
    low = (bench < bench.rolling(200, min_periods=150).mean()).to_numpy()[:, None] & np.ones_like(c, bool)
    with np.errstate(all="ignore"):
        ran_up = c / _lag(c, 5) - 1 > 2 * sd * np.sqrt(5)
        if c.shape[1] > 1:
            x = np.where(m.member, sd, np.nan)
            jumpy = x > np.nanquantile(np.where(np.isfinite(x).any(1)[:, None], x, 0.0), 0.8, axis=1)[:, None]
        else:
            jumpy = sd > 1.25 * pd.DataFrame(sd).rolling(365, min_periods=180).median().to_numpy()
    out = {"the market was below its 200-day average": low, "the price had just jumped": ran_up,
           "the price was jumpier than most" if c.shape[1] > 1 else "the price was jumpier than usual": jumpy}
    if c.shape[1] == 1:     # among shares the team's top picks always have both bots behind them
        out["the chart and volume bots disagreed"] = np.abs(score["chart"] - score["volume"]) > 0.8
    if "news" in score:
        bad = score["news"] < (-0.1 if c.shape[1] > 1 else -0.5)
        out["news was already bad"] = np.nan_to_num(bad).astype(bool)
    return out


def facts(m, r, trade, news=None):
    """What can be said about a closed trade from the bots' own data. Prices in the trade and in `m` must be in the same units."""
    j = m.col.get(trade["symbol"])
    at = [int(m.dates.searchsorted(pd.Timestamp(trade[k]))) for k in ("picked", "bought", "sold")]
    f = {"days": at[2] - at[1], "move": 100 * (trade["sell_price"] / trade["buy_price"] - 1), "charges": 100 * trade["charges"] / trade["amount"],
         "others": np.nan, "usual": np.nan, "best": np.nan, "worst": np.nan, "bad_day": "", "bad_day_move": np.nan, "bad_news": ""}
    if j is None or at[2] >= len(m.dates) or any(m.dates[t] != pd.Timestamp(trade[k]) for t, k in zip(at, ("picked", "bought", "sold"))):
        return f
    p, b, s = at
    sd = usual_day(m.close[: p + 1, [j]])[-1, 0]
    f["usual"] = 100 * sd * np.sqrt(max(1, s - b))
    path = np.concatenate([[trade["buy_price"]], m.close[b:s, j], [trade["sell_price"]]])
    day = list(m.dates[b:s]) + [m.dates[s]]
    ok = np.isfinite(path)
    path, day = path[ok], [d for d, k in zip(day, ok[1:]) if k]
    f["best"], f["worst"] = 100 * (path.max() / path[0] - 1), 100 * (path.min() / path[0] - 1)
    step = path[1:] / path[:-1] - 1
    k = int(step.argmin())
    f["bad_day"], f["bad_day_move"], f["bad_day_size"] = str(day[k].date()), 100 * step[k], abs(step[k]) / sd if sd > 0 else np.nan
    if m.close.shape[1] > 1:
        who = m.member[p]
        with np.errstate(all="ignore"):
            f["others"] = 100 * float(np.nanmean(m.open[s, who] / m.open[b, who] - 1))
        if news is not None and len(news):
            near = {str(m.dates[t].date()) for t in range(max(0, int(m.dates.searchsorted(day[k])) - 1), int(m.dates.searchsorted(day[k])) + 1)}
            n = news[(news.symbol == trade["symbol"]) & news.date.isin(near) & (news.score.astype(float) < 0)]
            if len(n):
                f["bad_news"] = str(n.sort_values("score").title.iloc[0])
    return f


def cause(f):
    """One label, tested in this order. Thresholds were set by common sense, not fitted."""
    move, usual = f["move"], f["usual"]
    if not np.isfinite(move) or not np.isfinite(usual):
        return "unknown"
    if move >= 0:
        return "charges"
    if np.isfinite(f["others"]) and f["others"] <= 0.5 * move:
        return "market"
    if f["bad_day_move"] <= 0.5 * move and f["bad_day_size"] >= 3:
        return "news" if f["bad_news"] else "shock"
    if -move <= usual:
        return "swing"
    if f["best"] >= usual:
        return "timing"
    return "wrong"


def explain(label, f):
    """The same in a sentence with its numbers."""
    m, d = f["move"], f["days"]
    others = f" The average share on the list moved {f['others']:+.1f}%." if np.isfinite(f["others"]) else ""
    if label == "charges":
        return f"The price moved {m:+.1f}%, less than the {f['charges']:.1f}% in charges."
    if label == "market":
        return f"It fell {-m:.1f}% while the average share on the list fell {-f['others']:.1f}%."
    if label in ("news", "shock"):
        tail = f" News that day: {f['bad_news'][:110]}" if label == "news" else " There is no news on record for that day."
        return f"{-f['bad_day_move']:.1f}% of the fall came on {f['bad_day']}, {f['bad_day_size']:.0f} times a normal day.{tail}"
    if label == "swing":
        return f"It fell {-m:.1f}% in {d} days, and moves of {f['usual']:.1f}% are normal for it over that time. Nothing stands out."
    if label == "timing":
        return f"It was up {f['best']:.1f}% at its best and ended {m:+.1f}%.{others}"
    if label == "wrong":
        return f"It fell {-m:.1f}% in {d} days, more than its normal {f['usual']:.1f}%, with no single bad day.{others}"
    return "The records don't show enough to say."


class Lessons:
    """Learns from its own closed trades which warning signs to heed. A sign is heeded when trades bought
    under it did clearly worse than the rest, and forgotten when that stops being true."""

    def __init__(self, signs, col, dates, sure=2.0, least=20, memory=1250):
        self.signs, self.col, self.dates = signs, col, dates
        self.sure, self.least, self.memory = sure, least, memory
        self.seen, self.heeded = [], []

    def add(self, trade, t):
        p, j = int(self.dates.searchsorted(pd.Timestamp(trade["picked"]))), self.col.get(trade["symbol"])
        if j is None or p >= len(self.dates):
            return
        self.seen.append((t, float(trade["result_pct"]), {k for k, x in self.signs.items() if x[p, j]}))

    def table(self, t):
        """For each sign: trades with it, their average result, trades without it, theirs, and how sure we are of the gap."""
        recent, out = [x for x in self.seen if x[0] > t - self.memory], {}
        for k in self.signs:
            a = np.array([x[1] for x in recent if k in x[2]])
            b = np.array([x[1] for x in recent if k not in x[2]])
            z = 0.0
            if len(a) > 1 and len(b) > 1:
                se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
                z = (a.mean() - b.mean()) / se if se > 0 else 0.0
            out[k] = (len(a), a.mean() if len(a) else np.nan, len(b), b.mean() if len(b) else np.nan, float(z))
        return out

    def avoid(self, t):
        """The shares not to buy at the close of day t."""
        now = [k for k, (na, _, nb, _, z) in self.table(t).items() if min(na, nb) >= self.least and z < -self.sure]
        if now != (self.heeded[-1][1] if self.heeded else []):
            self.heeded.append((t, now))
        bad = np.zeros(len(self.col), bool)
        for k in now:
            bad |= self.signs[k][t]
        return bad

    def lesson(self, trade, t):
        """What this trade's warning signs are worth, judged on all trades so far."""
        p, j = int(self.dates.searchsorted(pd.Timestamp(trade["picked"]))), self.col.get(trade["symbol"])
        there = [] if j is None or p >= len(self.dates) else [k for k, x in self.signs.items() if x[p, j]]
        if not there:
            return "", "None of the warning signs we track was there before buying."
        out, tab = [], self.table(t)
        for k in there:
            na, a, nb, b, z = tab[k]
            if min(na, nb) < self.least:
                out.append(f"Before buying, {k}. Only {min(na, nb)} trades to compare so far, too few to learn from.")
            else:
                out.append(f"Before buying, {k}. Trades like that averaged {a:+.1f}% against {b:+.1f}% for the rest, "
                           + ("a clear gap, so the bots now avoid them." if z < -self.sure else "not a clear enough gap to act on."))
        return "; ".join(there), " ".join(out)


def write_up(m, r, trade, lessons, t, why_bought, news=None):
    """One row for the log: what is known, the likely cause in words, and what can be learned."""
    f = facts(m, r, trade, news)
    lost = float(trade["result_pct"]) < 0
    label = cause(f) if lost else ""
    signs, lesson = lessons.lesson(trade, t)
    p, j = int(m.dates.searchsorted(pd.Timestamp(trade["picked"]))), m.col.get(trade["symbol"])
    known = j is not None and p < len(m.dates)
    votes = ", ".join(f"{b} {(200 if len(m.symbols) > 1 else 100) * r.score[b][p, j]:+.0f}" for b in ("team", *r.bots)) if known else ""
    num = lambda k: "" if not np.isfinite(f.get(k, np.nan)) else round(float(f[k]), 2)  # noqa: E731
    return {"market": m.name, "symbol": trade["symbol"], "bought": trade["bought"], "sold": trade["sold"], "result_pct": round(float(trade["result_pct"]), 2),
            "cause": CAUSES[label] if lost else "won", "what_happened": explain(label, f) if lost else "", "why_bought": why_bought, "scores_at_buy": votes,
            "warning_signs": signs, "lesson": lesson if lost else "", "price_move_pct": num("move"), "others_move_pct": num("others"), "charges_pct": num("charges"),
            "days": f["days"], "normal_move_pct": num("usual"), "best_pct": num("best"), "worst_pct": num("worst"), "worst_day": f["bad_day"], "worst_day_pct": num("bad_day_move")}


FIELDS = ["market", "symbol", "bought", "sold", "result_pct", "cause", "what_happened", "why_bought", "scores_at_buy", "warning_signs", "lesson", "price_move_pct",
          "others_move_pct", "charges_pct", "days", "normal_move_pct", "best_pct", "worst_pct", "worst_day", "worst_day_pct"]


def no_answer(market, trade):
    """The row for a trade whose reason couldn't be worked out."""
    lost = float(trade["result_pct"]) < 0
    return {**dict.fromkeys(FIELDS, ""), "market": market, **{k: trade[k] for k in ("symbol", "bought", "sold")}, "result_pct": round(float(trade["result_pct"]), 2),
            "cause": CAUSES["unknown"] if lost else "won", "what_happened": explain("unknown", {"move": 0, "days": 0, "others": np.nan}) if lost else ""}


def study(m, r, rules, replay):
    """The past-price test: what past losses came from, and whether heeding warning signs would have helped."""
    signs, trades = warnings(m, r.score), r.trades["team"]
    seen = Lessons(signs, m.col, m.dates, memory=10 ** 9)
    count = {}
    for x in trades:
        seen.add(x, 0)
        if x["result_pct"] < 0:
            k = cause(facts(m, r, x))
            count.setdefault(k, []).append(x["result_pct"])
    out = {"count": count, "signs": seen.table(1), "runs": {}}
    for name, sure in (("strict", 2.0), ("easy", 1.0)):
        les = Lessons(signs, m.col, m.dates, sure=sure)
        value, done, _, _ = replay(m, r.score["team"], rules, r.start, lessons=les)
        out["runs"][name] = (value, len(done), len([1 for _, k in les.heeded if k]))
    return out
