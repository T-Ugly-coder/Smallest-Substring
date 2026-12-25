"""A paper account. The same code runs the test on past prices and the live paper trades, so what
is tested is what runs. Orders decided after the close of one day fill at the next day's open."""
from dataclasses import asdict, dataclass

import numpy as np

SLIP_SHARES = 0.0010   # price given up on each order, on top of the charges
BTC_FEE, BTC_SLIP = 0.0020, 0.0005


def share_charges(value, buy):
    """Rupees charged by a typical Indian discount broker for one delivery order, slippage included."""
    brokerage = min(20.0, 0.001 * value)
    exchange, sebi = 0.0000297 * value, 0.000001 * value
    c = brokerage + exchange + sebi + 0.18 * (brokerage + exchange + sebi) + 0.001 * value + SLIP_SHARES * value
    return c + (0.00015 * value if buy else 20.0 * 1.18)   # stamp duty when buying, depository fee when selling


def btc_charges(value, buy):
    return (BTC_FEE + BTC_SLIP) * value


@dataclass
class Rules:
    slots: int
    capital: float
    charges: callable
    kind: str              # "rank": hold the best shares. "level": hold or stay in cash.
    keep: float = 0.70     # a share is sold when it falls out of the top 30%
    enter: float = 0.10
    leave: float = 0.0


SHARES = Rules(10, 200_000.0, share_charges, "rank")
BITCOIN = Rules(1, 200_000.0, btc_charges, "level")


@dataclass
class Position:
    symbol: str
    qty: float
    entry: float
    paid: float            # charges on the way in
    entry_day: str
    picked: str
    bench: float           # benchmark price at the same moment
    last: float            # last price seen
    quiet: int = 0         # sessions without a price


class Book:
    def __init__(self, rules, state=None):
        self.r = rules
        s = state or {}
        self.cash = s.get("cash", rules.capital)
        self.pos = {p["symbol"]: Position(**p) for p in s.get("pos", [])}
        self.buys, self.sells = list(s.get("buys", [])), dict(s.get("sells", {}))
        self.picked = s.get("picked", "")

    def state(self):
        return {"cash": self.cash, "pos": [asdict(p) for p in self.pos.values()], "buys": self.buys, "sells": self.sells, "picked": self.picked}

    def value(self):
        return self.cash + sum(p.qty * p.last for p in self.pos.values())

    def fill(self, day, price, high, low, bench):
        """Morning: carries out yesterday's orders at the open. Returns the trades that closed."""
        closed = []
        for sym, why in list(self.sells.items()):
            p = self.pos.get(sym)
            if p is None:
                del self.sells[sym]
                continue
            px = price.get(sym, np.nan)
            stuck = not np.isfinite(px)
            if stuck and p.quiet < 10:
                continue                      # not trading today, try again tomorrow
            if not stuck and high.get(sym) == low.get(sym) and px < p.last:
                continue                      # locked at its lower limit: nobody would buy it
            px = p.last if stuck else px
            v = p.qty * px
            fee = self.r.charges(v, False)
            self.cash += v - fee
            put_in = p.qty * p.entry
            closed.append({"symbol": sym, "picked": p.picked, "bought": p.entry_day, "buy_price": p.entry, "sold": day, "sell_price": px,
                           "amount": put_in, "charges": p.paid + fee, "profit": v - put_in - p.paid - fee,
                           "result_pct": 100 * (v - put_in - p.paid - fee) / put_in, "index_pct": 100 * (bench / p.bench - 1), "why": why})
            del self.pos[sym], self.sells[sym]
        size = self.value() / self.r.slots
        for sym in self.buys:
            px = price.get(sym, np.nan)
            if sym in self.pos or len(self.pos) >= self.r.slots or not np.isfinite(px):
                continue
            if high.get(sym) == low.get(sym):
                continue                      # locked at its limit: nobody would sell it
            v = min(size, self.cash)
            v = min(v, self.cash - self.r.charges(v, True))
            if v < 0.2 * size:
                continue
            fee = self.r.charges(v, True)
            self.cash -= v + fee
            self.pos[sym] = Position(sym, v / px, px, fee, day, self.picked, bench, px)
        self.buys = []
        return closed

    def mark(self, close):
        """Evening: values what is held at the close."""
        for p in self.pos.values():
            px = close.get(p.symbol, np.nan)
            if np.isfinite(px):
                p.last, p.quiet = float(px), 0
            else:
                p.quiet += 1

    def decide(self, day, score, avoid=()):
        """After the close: `score` holds today's pickable names. Writes the orders for the next open.
        Names in `avoid` are not bought; they are still sold by the usual rule."""
        self.picked, self.buys = day, []
        # Ties are common, because scores are built from ranks. Rounding makes every machine break them the same way.
        score = {k: round(float(v), 9) for k, v in score.items()}
        if self.r.kind == "level":
            for sym, v in score.items():
                if sym in self.pos and v < self.r.leave:
                    self.sells[sym] = "score fell below zero"
                elif sym not in self.pos and v > self.r.enter and sym not in avoid:
                    self.buys = [sym]
            return
        order = sorted(score, key=lambda k: (-score[k], k))
        place = {k: 1 - i / len(order) for i, k in enumerate(order)}
        self.sells = {}
        for sym, p in self.pos.items():
            if p.quiet >= 10:
                self.sells[sym] = "stopped trading"
            elif sym not in place:
                self.sells[sym] = "no longer among the most traded"
            elif place[sym] < self.r.keep:
                self.sells[sym] = "fell out of the top 30%"
        free = self.r.slots - len(self.pos) + len(self.sells)
        self.buys = [k for k in order if k not in self.pos and score[k] > 0 and k not in avoid][:max(0, free)]


def replay(market, score, rules, start=0, end=None, lessons=None):
    """Runs a book over past days. Returns daily value and the closed trades.
    `lessons` (see review.py) learns from each closed trade and can veto buys."""
    T = len(market.dates)
    end = T if end is None else end
    b, value, trades, held = Book(rules), np.full(T, rules.capital), [], np.zeros(T)
    sym = market.symbols
    for t in range(start, end):
        day = str(market.dates[t].date())
        if t > start:
            want = set(b.buys) | set(b.sells)
            j = [market.col[k] for k in want]
            new = b.fill(day, dict(zip(want, market.open[t, j])), dict(zip(want, market.high[t, j])), dict(zip(want, market.low[t, j])),
                         market.bench_open[t])
            trades += new
            if lessons is not None:
                for x in new:
                    lessons.add(x, t)
        b.mark({k: market.close[t, market.col[k]] for k in b.pos})
        m = np.flatnonzero(market.member[t] & np.isfinite(score[t]))
        b.decide(day, dict(zip(sym[m], score[t, m])), () if lessons is None else set(sym[lessons.avoid(t)]))
        value[t], held[t] = b.value(), len(b.pos)
    value[end:] = value[end - 1]
    return value, trades, b, held
