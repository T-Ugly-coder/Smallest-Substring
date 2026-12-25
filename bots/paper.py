"""The live paper trades. One run a day: fill yesterday's orders at real prices, value the books,
write the orders for the next open. Nothing here can place a real order."""
import datetime as dt
import json
import os
import traceback

import numpy as np
import pandas as pd

from . import review
from .book import Book
from .sources import IST
from .team import RULES

HOME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paper")
UTC = dt.timezone.utc


def opens_at(market, day):
    """When that day's opening price is set: 9:15 AM in India for shares, 8:30 AM (03:00 UTC) for Bitcoin."""
    d = pd.Timestamp(day)
    if market == "shares":
        return dt.datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)
    return dt.datetime(d.year, d.month, d.day, 3, 0, tzinfo=UTC)


def next_open(market, now):
    """The first opening after `now`. Exchange holidays aren't known in advance; the order then waits."""
    d = pd.Timestamp(now).tz_convert(IST if market == "shares" else UTC).date()
    while opens_at(market, d) <= now or (market == "shares" and d.weekday() > 4):
        d += dt.timedelta(days=1)
    return opens_at(market, d)


def read(name, home=HOME):
    f = os.path.join(home, name)
    if not os.path.exists(f):
        return {} if name.endswith(".json") else None
    if name.endswith(".json"):
        with open(f) as h:
            return json.load(h)
    d = pd.read_csv(f, keep_default_na=False)
    return d if len(d) else None


def append(name, rows, home=HOME):
    if not rows:
        return
    f = os.path.join(home, name)
    d = pd.DataFrame(rows).round(4)
    d.to_csv(f, mode="a", header=not os.path.exists(f), index=False, lineterminator="\n")


def write_state(state, home=HOME):
    f = os.path.join(home, "state.json")
    with open(f + ".tmp", "w") as h:
        json.dump(state, h, indent=1, default=float)
        h.write("\n")
    os.replace(f + ".tmp", f)


def carry_over(books, m, as_of, changes):
    """Old positions in today's units: follows symbol changes, and splits that happened since."""
    t = m.dates.searchsorted(pd.Timestamp(as_of))
    known = t < len(m.dates) and m.dates[t] == pd.Timestamp(as_of)
    new_name = {} if changes is None else dict(zip(changes.old, changes.new))
    for b in books.values():
        for old in list(b["pos"]):
            p = b["pos"][old]
            s = old
            while s not in m.col and s in new_name:
                s = new_name[s]
            if s != old:
                p.symbol = s
                b["pos"][s] = b["pos"].pop(old)
                if old in b["sells"]:
                    b["sells"][s] = b["sells"].pop(old)
            if s in m.col and known and p.quiet == 0:
                f = m.close[t, m.col[s]] / p.last
                if np.isfinite(f) and abs(f - 1) > 1e-3:
                    p.qty, p.entry, p.last = p.qty / f, p.entry * f, p.last * f


class _Tables(dict):
    """Lets `carry_over` change a book's insides by name."""
    def __init__(self, book):
        super().__init__(pos=book.pos, sells=book.sells)


def step(m, r, state, now, home=HOME, changes=None, news=None):
    """Moves every paper book of one market up to `now`. Returns this market's new state and today's orders."""
    rules, name = RULES[m.name], m.name
    old = state.get(name)
    who = ["team", "fixed", *r.bots]
    last = str(m.dates[-1].date())
    if old is None:
        old = {"began": last, "last": last, "made_at": None, "index_start": None, "index_ref": float(m.bench_close[-1]), "books": {}}
    books = {b: Book(rules, old["books"].get(b)) for b in who}
    carry_over({b: _Tables(k) for b, k in books.items()}, m, old["last"], changes)
    # The index fund can be split too.
    t0 = int(m.dates.searchsorted(pd.Timestamp(old["last"])))
    if t0 < len(m.dates) and m.dates[t0] == pd.Timestamp(old["last"]):
        f = m.bench_close[t0] / old["index_ref"]
        if abs(f - 1) > 1e-3:
            old["index_start"] = old["index_start"] and old["index_start"] * f
            for b in books.values():
                for p in b.pos.values():
                    p.bench *= f

    made = old["made_at"] and dt.datetime.fromisoformat(old["made_at"])
    new = np.flatnonzero(m.dates > pd.Timestamp(old["last"]))
    trades, daily = [], []
    for t in new:
        day = str(m.dates[t].date())
        row = lambda x, keys: {k: x[t, m.col[k]] for k in keys if k in m.col}  # noqa: E731
        in_time = made is not None and made < opens_at(name, day)
        if in_time and old["index_start"] is None:
            old["index_start"] = float(m.bench_open[t])     # holding starts at the same open as the first orders
        for b, k in books.items():
            want = set(k.buys) | set(k.sells)
            if in_time and want:
                for x in k.fill(day, row(m.open, want), row(m.high, want), row(m.low, want), float(m.bench_open[t])):
                    trades.append({"market": name, "book": b, **x})
            k.mark(row(m.close, list(k.pos)))
            daily.append({"market": name, "date": day, "book": b, "value": k.value()})
        if old["index_start"]:
            daily.append({"market": name, "date": day, "book": "holding", "value": rules.capital * float(m.bench_close[t]) / old["index_start"]})

    # What the team learned from its closed trades: past-price ones up to the start, its own since then.
    # Trading never depends on this part: if it fails, the orders are made as if it weren't there.
    mine, avoid, heed = [x for x in trades if x["book"] == "team"], set(), old.get("heeded", [])
    try:
        lessons = review.Lessons(review.warnings(m, r.score), m.col, m.dates)
        past = read("trades.csv", home)
        past = [] if past is None else past[(past.market == name) & (past.book == "team")].to_dict("records")
        for x in [x for x in r.trades["team"] if x["sold"] <= old["began"]] + past + mine:
            lessons.add(x, int(m.dates.searchsorted(pd.Timestamp(x["sold"]))))
        t = len(m.dates) - 1
        rows = [review.write_up(m, r, x, lessons, t, reasons(m, r, x["symbol"], day=x["picked"]), news) for x in mine]
        avoid = set(m.symbols[lessons.avoid(t)])
        heed = lessons.heeded[-1][1] if lessons.heeded else []
    except Exception:
        traceback.print_exc()
        rows = [review.no_answer(name, x) for x in mine]
    append("reviews.csv", rows, home)

    # Orders stay as they are from the first open after they were made until that day's prices are in.
    # Changing them in between would pretend the new ones came first, and if every run came after the
    # open, no order would ever fill.
    used = made is not None and any(made < opens_at(name, m.dates[t]) for t in new)
    if made is None or used or now < next_open(name, made):
        j = np.flatnonzero(m.member[-1])
        for b, k in books.items():
            s = r.score[b][-1, j]
            ok = np.isfinite(s)
            k.decide(last, dict(zip(m.symbols[j][ok], s[ok].tolist())), avoid if b == "team" else ())
        made = now
    append("trades.csv", trades, home)
    append("daily.csv", daily, home)
    if heed != old.get("heeded", []):
        append("learning.csv", [{"date": last, "market": name, "what": "warning signs", "detail": ("Now not buying when " + " or when ".join(heed) if heed else "No warning sign is avoided any more")
                                 + ". Results of closed trades decide this."}], home)
    old.update(heeded=heed, last=last, made_at=made.isoformat(timespec="seconds"), index_ref=float(m.bench_close[-1]), books={b: k.state() for b, k in books.items()})
    state[name] = old
    return books, trades


def reasons(m, r, sym, top=2, day=None):
    """The signals that spoke loudest for a pick, in words. `day` is when it was picked; the last day if left out."""
    j, out, t = m.col.get(sym), [], -1 if day is None else int(m.dates.searchsorted(pd.Timestamp(day)))
    if j is None or t >= len(m.dates):
        return ""
    for i, b in enumerate(r.bots):
        if b not in r.models:
            continue
        names, betas, _ = r.models[b]
        x = m.features[b][1][t, j]
        size = np.abs(betas[t]).sum() or 1.0
        out += [(r.votes[t, i] * c / size, n, v) for n, c, v in zip(names, betas[t] * x, x)]
    out = sorted((o for o in out if o[0] > 0.01), reverse=True)[:top]
    if m.name == "bitcoin":
        return ", ".join(n + " up" for _, n, _ in out)
    return ", ".join(("high " if v > 0 else "low ") + n for _, n, v in out)


def learned(m, r, state, home=HOME):
    """Logs changes of votes and models since the last run."""
    old, rows, last = state[m.name].get("learned"), [], str(m.dates[-1].date())
    now = {"votes": {b: round(float(r.votes[-1, i]), 4) for i, b in enumerate(r.bots)}, "exam": {b: str(m.dates[log[-1][0]].date()) for b, (_, _, log) in r.models.items() if log}}
    if old is None:
        rows.append({"date": last, "market": m.name, "what": "start", "detail": "Votes: " + ", ".join(f"{b} {100 * v:.0f}%" for b, v in now["votes"].items())})
    else:
        ch = [f"{b} {100 * old['votes'].get(b, 0):.0f}% to {100 * v:.0f}%" for b, v in now["votes"].items() if abs(v - old["votes"].get(b, 0)) >= 0.005]
        if ch:
            rows.append({"date": last, "market": m.name, "what": "votes", "detail": ", ".join(ch) + ". Recent results after costs decide this."})
        else:
            now["votes"] = old["votes"]
        for b, (names, betas, log) in r.models.items():
            for t, a, z, won in log:
                day = str(m.dates[t].date())
                if day > old["exam"].get(b, ""):
                    d = betas[t] - betas[t - 1]
                    big = int(np.argmax(np.abs(d)))
                    text = f"new model {'took over' if won else 'lost and was dropped'} (exam score {z:+.3f} against {a:+.3f})"
                    if won:
                        text += f"; biggest change: {'more' if d[big] > 0 else 'less'} weight on {names[big]}"
                    rows.append({"date": day, "market": m.name, "what": f"{b} model", "detail": text})
    append("learning.csv", rows, home)
    state[m.name]["learned"] = now
