"""Turns signals into trades, with fees, spread, slippage, delay and funding.

One rule prevents look-ahead: a signal known at the CLOSE of bar i can at the
earliest fill at the OPEN of bar i + 1, plus `delay_bars` more. All returns are
in basis points (bp, 0.01%) of the position's value.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Costs:
    """Per side, in bp. Fees are each exchange's entry-level tier."""
    taker: float
    maker: float
    slip: float  # half the spread plus book impact for a $100k order, from the recorded books

    def round_trip(self, maker_entry=False):
        return (self.maker if maker_entry else self.taker + self.slip) + self.taker + self.slip


OKX = Costs(taker=5.0, maker=2.0, slip=0.15)
HYPERLIQUID = Costs(taker=4.5, maker=1.5, slip=0.35)


def simulate(bars, signal, hold, costs, delay_bars=0, maker_entry=False, rest_bars=1, funding=None):
    """Event trades: enter on a signal, leave `hold` bars later, one at a time.

    bars     DataFrame with ts, open, high, low (evenly spaced; NaN = no data)
    signal   +1 / -1 / 0 per bar, known at that bar's close
    maker_entry  rest a limit order at the entry bar's open for `rest_bars` bars,
             then cancel. It fills only if price trades THROUGH it, so it misses
             the trades that run away and catches the ones that go against it, as
             in real life. The hold starts at the fill.
    funding  rate per bar paid by longs, or None
    Signals during an open trade are ignored. Trades whose entry or exit bar has
    no data, or that would run past the end, are dropped.
    """
    o, hi, lo = (bars[c].to_numpy(float) for c in ("open", "high", "low"))
    ts, sig = bars.ts.to_numpy(), np.asarray(signal)
    cum = None if funding is None else np.concatenate([[0.0], np.cumsum(np.nan_to_num(funding))])
    rows, free, missed = [], 0, 0
    for i in np.flatnonzero(sig):
        j = i + 1 + delay_bars
        if j < free or j + hold + (rest_bars if maker_entry else 0) >= len(o) or not np.isfinite(o[j]):
            continue
        s, px = float(np.sign(sig[i])), o[j]
        if maker_entry:
            w = slice(j, j + rest_bars)
            hit = np.flatnonzero(lo[w] < px if s > 0 else hi[w] > px)
            if not len(hit):
                missed += 1
                free = j + rest_bars
                continue
            j += int(hit[0])
        k = j + hold
        if not np.isfinite(o[k]):
            continue
        fund = 0.0 if cum is None else s * (cum[k] - cum[j]) * 1e4
        rows.append((ts[i], ts[j], ts[k], s, px, o[k], s * (o[k] / px - 1) * 1e4, fund))
        free = k
    t = pd.DataFrame(rows, columns=["signal_ts", "entry_ts", "exit_ts", "side", "entry", "exit", "gross", "funding"])
    t["net"] = t.gross - costs.round_trip(maker_entry) - t.funding
    t.attrs["missed"] = missed
    return t


def run_positions(bars, target, costs, delay_bars=0, funding=None):
    """Always-on strategies. `target` (-1..1) is decided at each bar's close and
    held from the next open. Returns net and gross return per bar, in bp of
    capital, plus the position actually held."""
    o = bars.open.to_numpy(float)
    held = np.zeros(len(o))
    lag = 1 + delay_bars
    held[lag:] = np.nan_to_num(np.asarray(target, float))[:-lag]
    ret = np.zeros(len(o))
    ret[:-1] = np.nan_to_num(o[1:] / o[:-1] - 1) * 1e4
    held[-1] = 0.0  # flat at the end, so the last exit is paid for
    gross = held * ret
    cost = np.abs(np.diff(held, prepend=0.0)) * (costs.taker + costs.slip)
    fund = 0.0 if funding is None else held * np.nan_to_num(funding) * 1e4
    return pd.DataFrame({"ts": bars.ts.to_numpy(), "held": held, "gross": gross, "net": gross - cost - fund})


def daily(ts, values, days=None):
    """Sum of bp per UTC day. Days without trades count as zero."""
    d = pd.Series(np.asarray(values, float)).groupby(np.asarray(ts) // 86_400_000).sum()
    return d if days is None else d.reindex(days, fill_value=0.0)
