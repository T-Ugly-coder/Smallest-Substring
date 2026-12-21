"""Checks the parts of the research code where a mistake would invent profits."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quant import backtest as B, features as F, recorded as D, risk, stats as S  # noqa: E402

RNG = np.random.default_rng(0)
FREE = B.Costs(0, 0, 0)


def walk(n=3000, step=60_000, sd=0.001, seed=0):
    r = np.random.default_rng(seed)
    c = 50_000 * np.exp(np.cumsum(r.normal(0, sd, n)))
    o = np.concatenate([[50_000], c[:-1]])
    wig = np.abs(r.normal(0, sd / 2, n))
    return pd.DataFrame({"ts": np.arange(n) * step, "open": o, "close": c, "btc": r.exponential(1, n),
                         "high": np.maximum(o, c) * (1 + wig), "low": np.minimum(o, c) * (1 - wig)})


# ---- no look-ahead

SIGNALS = {
    "move_z": lambda d: F.move_z(d.close, 5, 200),
    "trailing_z": lambda d: F.trailing_z(d.btc, 100),
    "rank": lambda d: F.trailing_rank_signal(d.btc, 100),
    "trend": lambda d: F.trend(d.close, 50),
    "breakout": lambda d: F.breakout(d.high, d.low, d.close, 50),
    "vol_target": lambda d: F.vol_target(np.ones(len(d)), d.close, 100),
}


@pytest.mark.parametrize("name", SIGNALS)
def test_signal_does_not_change_when_the_future_does(name):
    d = walk()
    cut = 2000
    e = d.copy()
    for c in ("open", "high", "low", "close", "btc"):
        e.loc[cut:, c] = e.loc[cut:, c] * RNG.uniform(0.5, 1.5, len(d) - cut)
    a, b = SIGNALS[name](d)[:cut], SIGNALS[name](e)[:cut]
    np.testing.assert_allclose(a, b)
    assert np.nanstd(SIGNALS[name](d)[cut:] - SIGNALS[name](e)[cut:]) > 0  # the check can fail


def test_onto_bars_waits_until_a_row_was_available():
    # bars close at 1000, 2000, 3000, 4000; rows became available at 1500 and 2001
    v = F.onto_bars([0, 1000, 2000, 3000], 1000, avail=[1500, 2001], values=[7, 8], max_age_ms=1000)
    np.testing.assert_array_equal(v, [np.nan, 7, 8, np.nan])  # the last one is too old by then


def test_a_perfect_forecast_of_the_signal_bar_earns_nothing():
    """The classic bug: being paid for the move that triggered the signal."""
    d = walk(20_000)
    sig = np.sign(d.close - d.open).astype(int)
    t = B.simulate(d, sig, 1, FREE)
    assert abs(t.gross.mean()) < 4 * t.gross.std() / np.sqrt(len(t))
    r = B.run_positions(d, sig, FREE)
    assert abs(r.gross.mean()) < 4 * r.gross.std() / np.sqrt(len(r))


# ---- arithmetic

def ramp():
    o = np.array([100., 100, 110, 121, 121, 121])
    return pd.DataFrame({"ts": np.arange(6) * 60_000, "open": o, "high": o, "low": o, "close": o})


def test_trade_prices_costs_and_funding_by_hand():
    c = B.Costs(taker=5, maker=2, slip=1)
    t = B.simulate(ramp(), [1, 0, 0, 0, 0, 0], 2, c, funding=[0, 0.001, 0.002, 0, 0, 0])
    assert (t.entry[0], t.exit[0]) == (100, 121)
    assert t.gross[0] == pytest.approx(2100)
    assert t.funding[0] == pytest.approx(30)      # longs pay both hours they held
    assert t.net[0] == pytest.approx(2100 - 12 - 30)
    s = B.simulate(ramp(), [-1, 0, 0, 0, 0, 0], 2, c, funding=[0, 0.001, 0.002, 0, 0, 0])
    assert s.net[0] == pytest.approx(-2100 - 12 + 30)


def test_delay_moves_the_fill():
    assert B.simulate(ramp(), [1, 0, 0, 0, 0, 0], 1, FREE, delay_bars=1).entry[0] == 110


def test_one_trade_at_a_time_and_none_across_missing_data():
    d = walk(50)
    assert len(B.simulate(d, np.ones(50, int), 10, FREE)) == 4
    d.loc[11, "open"] = np.nan
    assert 11 not in (B.simulate(d, np.ones(50, int), 10, FREE).exit_ts // 60_000).tolist()


def test_limit_order_misses_trades_that_run_away():
    d = ramp()
    d["low"] = [100, 100, 110, 121, 121, 121]     # never trades below the entry open
    t = B.simulate(d, [1, 0, 0, 0, 0, 0], 2, FREE, maker_entry=True)
    assert len(t) == 0 and t.attrs["missed"] == 1


def test_resting_limit_order_fills_later_at_its_own_price():
    o = np.array([100., 100, 101, 102, 103, 104, 105])
    d = pd.DataFrame({"ts": np.arange(7) * 60_000, "open": o, "high": o, "low": [100, 100, 99, 102, 103, 104, 105]})
    t = B.simulate(d, [1] + [0] * 6, 2, FREE, maker_entry=True, rest_bars=3)
    assert (t.entry[0], t.exit[0], t.entry_ts[0]) == (100, 103, 120_000)
    assert len(B.simulate(d, [1] + [0] * 6, 2, FREE, maker_entry=True, rest_bars=1)) == 0


def test_both_engines_agree():
    d, c = walk(), B.Costs(5, 2, 1)
    sig = np.zeros(len(d), int)
    sig[[100, 500, 900]] = [1, -1, 1]
    t = B.simulate(d, sig, 20, c)
    pos = np.zeros(len(d))
    for i in (100, 500, 900):
        pos[i:i + 20] = sig[i]
    r = B.run_positions(d, pos, c)
    assert r.net.sum() == pytest.approx(t.net.sum(), rel=0.02)
    assert (r.gross - r.net).sum() == pytest.approx(3 * c.round_trip())


def test_final_exit_is_charged():
    d = walk(100)
    r = B.run_positions(d, np.ones(100), B.Costs(5, 2, 0))
    assert (r.gross - r.net).sum() == pytest.approx(10)


# ---- statistics

def test_block_interval_covers_the_truth_about_95_percent_of_the_time():
    hit = 0
    for s in range(200):
        x = np.random.default_rng(s).normal(3, 10, 400)
        _, lo, hi, _ = S.block_ci(np.arange(400), x, 4, n=400, seed=s)
        hit += lo <= 3 <= hi
    assert 0.88 <= hit / 200 <= 0.99


def test_luck_corrections_reject_the_best_of_many_random_rules():
    x = np.random.default_rng(3).normal(0, 100, (365, 60))
    sr = [S.sharpe(x[:, i]) for i in range(60)]
    best = int(np.argmax(sr))
    assert sr[best] > 1.5                                   # looks great by itself
    assert S.deflated_sharpe(x[:, best], 60) < 0.95
    assert S.luck_p(x) > 0.05


def test_luck_corrections_accept_a_real_edge():
    x = np.random.default_rng(3).normal(0, 100, (365, 60))
    x[:, 7] += 30
    assert S.deflated_sharpe(x[:, 7], 60) > 0.95
    assert S.luck_p(x) < 0.01


def test_luck_test_false_alarm_rate_even_with_hopeless_variants():
    """No rule has an edge and half lose badly: it should rarely cry wolf."""
    p = []
    for s in range(100):
        x = np.random.default_rng(s).normal(0, 100, (300, 20))
        x[:, 10:] -= 100
        p.append(S.luck_p(x, n=300))
    assert np.mean(np.array(p) < 0.05) <= 0.15
    assert 0.35 < np.mean(p) < 0.65


def test_holm():
    np.testing.assert_allclose(S.holm([0.01, 0.04, 0.03, np.nan]), [0.03, 0.06, 0.06, np.nan])


# ---- sizing

def test_no_edge_means_no_bet():
    x = np.random.default_rng(1).normal(-2, 30, 500)
    assert risk.kelly(x) == 0 and risk.safe_size(np.arange(500), x, 10) == 0


def test_drawdown_and_liquidation():
    assert risk.max_drawdown([1000, -5000, 1000]) == pytest.approx(50)
    d = walk(3000)
    assert risk.liquidation_odds(d, 1, 24) == 0
    assert risk.liquidation_odds(d, 100, 24) > risk.liquidation_odds(d, 20, 24)


# ---- books and tape

BOOK = ([["99", "1", 1], ["98", "2", 1]], [["101", "3", 1], ["102", "1", 1]])


def test_book_numbers():
    b = D.book_stats(*BOOK, bands=(150, 5000))
    assert b["mid"] == 100 and b["imb_150"] == pytest.approx(-0.5)
    assert np.isnan(b["imb_5000"])                          # the book does not reach that far
    assert D.walk_cost_bp(BOOK[1], 100, 303 + 51, 1) == pytest.approx((354 / 3.5 / 100 - 1) * 1e4)
    assert np.isnan(D.walk_cost_bp(BOOK[1], 100, 10_000, 1))


def test_tape_fills_at_the_next_trade_and_not_across_holes():
    t = pd.DataFrame({"ts": [0, 100, 5000, 90_000], "px": [1., 2, 3, 4]})
    d = F.tape(t, 0, 91_000, max_wait_ms=10_000)
    assert d.open[0] == 1 and d.close[0] == 2
    assert d.open[3] == 3
    assert np.isnan(d.open[40]) and d.open[85] == 4


def test_resample_drops_incomplete_bars():
    assert len(F.resample(walk(125), 60)) == 2
