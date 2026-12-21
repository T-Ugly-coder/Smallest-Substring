"""The fast search must agree with the plain backtester, bar for bar."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quant import backtest as B, features as F, search as Q  # noqa: E402


def bars(n=2400, seed=0):
    r = np.random.default_rng(seed)
    c = 50_000 * np.exp(np.cumsum(r.normal(0, 0.01, n)))
    o = np.concatenate([[50_000], c[:-1]]) * np.exp(r.normal(0, 0.0005, n))
    w = np.abs(r.normal(0, 0.004, (2, n)))
    return pd.DataFrame({"ts": np.arange(n) * 14_400_000 + 1_577_836_800_000, "open": o, "high": np.maximum(o, c) * (1 + w[0]),
                         "low": np.minimum(o, c) * (1 - w[1]), "close": c, "btc": r.exponential(1, n)})


@pytest.fixture(scope="module")
def world():
    b = bars()
    fund = np.random.default_rng(1).normal(1e-5, 1e-5, len(b))
    return b, fund, Q.run(b, fund, other=bars(seed=9).close.to_numpy(), n_mixes=2000, pool=100)


def plain(b, fund, pos):
    c = B.Costs(taker=Q.COST * 1e4, maker=0, slip=0)
    size = Q.prepare(b, fund)[1]
    r = B.run_positions(b, pos * size, c, funding=fund)
    return r.net.to_numpy() / 1e4


def test_fast_scores_match_the_plain_backtester(world):
    b, fund, r = world
    for k in (0, 7, 50):
        x = plain(b, fund, r["members"][k].astype(float))
        assert x.mean() / x.std() * Q.ANN == pytest.approx(r["single"][r["single_top"][k]], abs=0.03)
    for k in (0, 999):
        x = plain(b, fund, r["members"][r["mix_idx"][k]].mean(0))
        assert x.mean() / x.std() * Q.ANN == pytest.approx(r["mix"][k], abs=0.03)


def test_no_rule_or_gate_looks_ahead():
    b = bars()
    e, cut = b.copy(), 1800
    for k in ("open", "high", "low", "close", "btc"):
        e.loc[cut:, k] *= np.random.default_rng(5).uniform(0.7, 1.4, len(b) - cut)
    o, p = bars(seed=9).close.to_numpy().copy(), bars(seed=9).close.to_numpy().copy()
    p[cut:] *= 1.3
    a, z = Q.library(b, o), Q.library(e, p)
    common = [n for n in a[0] if n in set(z[0])]
    ia, iz = [a[0].index(n) for n in common], [z[0].index(n) for n in common]
    assert len(common) > 500
    np.testing.assert_array_equal(a[1][ia][:, :cut], z[1][iz][:, :cut])
    np.testing.assert_array_equal(Q.gates(b)[1][:, :cut], Q.gates(e)[1][:, :cut])


def test_position_is_paid_from_the_next_open():
    b = bars(300)
    ret, _ = Q.prepare(b, np.zeros(300))
    assert ret[10] == pytest.approx(b.open[12] / b.open[11] - 1, abs=1e-6)


def test_overfit_odds_know_noise_from_an_edge():
    x = np.random.default_rng(0).normal(0, 1, (1200, 50))
    assert Q.overfit_odds(x, 8) > 0.25
    x[:, 3] += 0.25
    assert Q.overfit_odds(x, 8) < 0.02


def test_shuffled_history_is_valid_and_has_no_drift():
    s = Q.shuffled(bars(), 3)
    assert (s.high >= s[["open", "close"]].max(axis=1) - 1e-6).all() and (s.low <= s[["open", "close"]].min(axis=1) + 1e-6).all()
    assert abs(np.log(s.close.iloc[-1] / s.open.iloc[0])) < 1e-6 + 0.05
