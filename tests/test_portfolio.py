import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quant import portfolio as P, risk  # noqa: E402

COINS = ["BTC", "ETH", "SOL", "XRP", "ADA", "LTC", "DOT", "LINK"]
START = 1_690_000_000_000 // P.DAY * P.DAY


def hourly(days=900, seed=0, drift=0.0):
    out = {}
    for j, c in enumerate(COINS):
        r = np.random.default_rng(seed * 100 + j)
        n = days * 24
        c_ = 100 * np.exp(np.cumsum(r.normal(drift, 0.006, n)))
        o = np.concatenate([[100], c_[:-1]])
        w = np.abs(r.normal(0, 0.002, (2, n)))
        out[c] = pd.DataFrame({"ts": START + np.arange(n) * 3_600_000, "open": o, "high": np.maximum(o, c_) * (1 + w[0]),
                               "low": np.minimum(o, c_) * (1 - w[1]), "close": c_, "usd": r.exponential(1e6 * (10 - j), n)})
    return out


def funding(days=900):
    r = np.random.default_rng(4)
    n = days * 24
    return {c: pd.DataFrame({"ts": START + np.arange(n) * 3_600_000, "rate": r.normal(1e-5, 2e-5, n)}) for c in COINS}


SLEEVES = {"trend": P.trend, "relative_strength": P.relative_strength, "reversal": P.reversal, "quiet": P.quiet_coins,
           "carry": P.funding_carry,
           "ridge": lambda p: P.learned_weights(p, P.learned(p, "ridge", start=400, retrain=100)),
           "trees": lambda p: P.learned_weights(p, P.learned(p, "trees", start=400, retrain=200, seeds=1), True)}


@pytest.mark.parametrize("name", SLEEVES)
def test_weights_do_not_change_when_the_future_does(name):
    a, f = hourly(), funding()
    cut = 700
    b = {}
    for c, h in a.items():
        h = h.copy()
        late = h.ts >= START + cut * P.DAY
        k = np.random.default_rng(len(c)).uniform(0.6, 1.6, late.sum())
        for col in ("open", "high", "low", "close", "usd"):
            h.loc[late, col] *= k
        b[c] = h
    g = {c: x.assign(rate=np.where(x.ts >= START + cut * P.DAY, 0.001, x.rate)) for c, x in f.items()}
    wa, wb = (P.scale_to(p, SLEEVES[name](p)) for p in (P.Panel(a, f), P.Panel(b, g)))
    np.testing.assert_allclose(wa[:cut], wb[:cut], atol=1e-9)
    assert np.abs(wa[cut:] - wb[cut:]).max() > 0


def test_profit_and_cost_by_hand():
    p = P.Panel(hourly(200), {}, min_days=10)
    w = np.zeros_like(p.close)
    w[100, 0] = 0.5
    r = P.pnl(p, w)
    move = p.open[102, 0] / p.open[101, 0] - 1 - P.DEFAULT_FUNDING
    assert r[100] == pytest.approx(0.5 * move - 0.5 * p.cost[0])
    assert r[101] == pytest.approx(-0.5 * (1 + move) * p.cost[0])
    assert np.abs(np.delete(r, [100, 101])).max() == 0


def test_machine_learning_finds_nothing_in_noise_and_something_real_when_it_is_there():
    p = P.Panel(hourly(1500, seed=2), {})
    r = P.pnl(p, P.scale_to(p, P.learned_weights(p, P.learned(p, "ridge"))), cost_mult=0)[500:]
    assert abs(r.mean() / r.std() * P.ANN) < 1.6
    p.fwd = p.fwd + np.where(np.nan_to_num(P.momentum(p, 7)) > 0, 0.01, -0.01)
    r = P.pnl(p, P.scale_to(p, P.learned_weights(p, P.learned(p, "ridge"))), cost_mult=0)[500:]
    assert r.mean() / r.std() * P.ANN > 2


def test_leverage_limit():
    x = np.random.default_rng(0).normal(0.001, 0.01, 1500)
    k = risk.leverage_for_limit(x, n=1000)
    assert 0.5 < k < 5
    assert (risk.simulate_years(x, k, haircut=0.5, n=1000)[1] > 0.3).mean() <= 0.05
    assert risk.leverage_for_limit(-x, n=1000) < k
