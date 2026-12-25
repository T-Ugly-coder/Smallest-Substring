import numpy as np

from bots import team
from bots.book import SHARES, replay
from studies.group_weak import rules as R
from tests.test_bots import fake_panel


def market(T=700):
    return team.shares_market(fake_panel(T=T))


def test_ward_finds_planted_groups():
    r = np.random.default_rng(0)
    true = np.repeat(np.arange(6), 12)
    x = r.normal(size=(250, 6))[:, true] + r.normal(size=(250, 72))
    g = R.ward(np.corrcoef(x.T), 6)
    assert len(set(zip(g, true))) == 6


def test_groups_and_weak_flags_do_not_see_the_future():
    m = market()
    g, w, b = R.groups(m, 10), R.weak_fund(m), R.weak_breadth(m)
    t = 500
    m.close[t + 1:] *= np.random.default_rng(1).uniform(0.5, 2, m.close[t + 1:].shape)
    m.bench_close[t + 1:] *= 3
    assert np.array_equal(g[: t + 1], R.groups(m, 10)[: t + 1])
    assert np.array_equal(w[: t + 1], R.weak_fund(m)[: t + 1]) and np.array_equal(b[: t + 1], R.weak_breadth(m)[: t + 1])


def test_without_rules_it_is_the_bots_own_book():
    m = market()
    s = team.run(m, extras=False)
    a, tr, *_ = R.run(m, s.score["team"], SHARES, s.start)
    v, tr2, *_ = replay(m, s.score["team"], SHARES, s.start)
    assert np.allclose(a, v) and tr == tr2
    # a limit nobody can reach goes through the new ordering code and must change nothing
    assert np.allclose(v, R.run(m, s.score["team"], SHARES, s.start, R.groups(m, 10), 99)[0])


def test_limits_hold():
    b = R.RuleBook(SHARES)
    score = {f"S{i}": 1 - i / 100 for i in range(40)}
    group = {f"S{i}": 0 if i < 20 else i for i in range(40)}
    b.orders("d", score, (), group, 2, 10)
    assert b.buys == ["S0", "S1"] + [f"S{i}" for i in range(20, 28)]
    b.orders("d", score, (), group, None, 5)
    assert b.buys == [f"S{i}" for i in range(5)]
    b.orders("d", score, (), group, 2, 0)
    assert b.buys == []


def test_fakes_keep_the_sizes():
    m = market()
    g = R.groups(m, 10)
    f = R.shuffled(g, np.random.default_rng(3))
    assert not np.array_equal(f, g) and np.array_equal(f >= 0, g >= 0)
    for t in (400, 699):
        assert np.array_equal(np.bincount(f[t][f[t] >= 0]), np.bincount(g[t][g[t] >= 0]))
