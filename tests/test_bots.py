"""Checks of the paper-trading bots. No network."""
import datetime as dt
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bots import panel as P, signals as S, sources, team  # noqa: E402
from bots.book import BITCOIN, SHARES, Book, replay, share_charges  # noqa: E402
from bots.learn import Settings, cap, votes, walk  # noqa: E402


def fake_panel(T=700, N=60, seed=0, drift=None):
    r = np.random.default_rng(seed)
    ret = r.normal(0, 0.02, (T, N)) + (0 if drift is None else drift)
    c = 100 * np.exp(np.cumsum(ret, 0))
    o = np.vstack([c[:1], c[:-1]]) * np.exp(r.normal(0, 0.004, (T, N)))
    hi, lo = np.maximum(o, c) * 1.005, np.minimum(o, c) * 0.995
    dates = pd.bdate_range("2020-01-01", periods=T)
    member = np.zeros((T, N), bool)
    member[250:] = True
    f = c.mean(1)
    return P.Panel(dates, np.array([f"S{i:02d}" for i in range(N)]), o, hi, lo, c, r.lognormal(18, 0.5, (T, N)), r.uniform(0.2, 0.8, (T, N)),
                   member, f, f, [])


def fake_btc(T=1500, seed=1):
    r = np.random.default_rng(seed)
    c = 10_000 * np.exp(np.cumsum(r.normal(0, 0.03, T)))
    o = np.concatenate([[10_000], c[:-1]])
    ts = pd.date_range("2018-01-01", periods=T).as_unit("ms").astype("int64").to_numpy()
    day = pd.DataFrame({"ts": ts, "open": o, "high": np.maximum(o, c) * 1.01, "low": np.minimum(o, c) * 0.99, "close": c, "volume": 1.0,
                        "turnover": r.lognormal(18, 0.3, T)})
    hour = pd.DataFrame({"ts": ts + 3 * 3_600_000, "open": o * 1.001})
    return day, hour, pd.Series(r.normal(0, 1, T), pd.date_range("2018-01-01", periods=T))


def cut(p, t):
    return P.Panel(p.dates[:t], p.symbols, *(getattr(p, k)[:t] for k in ("open", "high", "low", "close", "turnover", "delivery", "member",
                                                                       "fund_open", "fund_close")), [])


# --- nothing looks ahead

@pytest.mark.parametrize("t", [560, 641])
def test_shares_do_not_see_the_future(t):
    p = fake_panel()
    a, b = team.run(team.shares_market(p)), team.run(team.shares_market(cut(p, t)))
    for k in a.score:
        assert np.allclose(a.score[k][:t], b.score[k]), k
        assert np.allclose(a.value[k][:t], b.value[k]), k
    assert np.allclose(a.votes[:t], b.votes)


def test_bitcoin_does_not_see_the_future():
    d, h, tone = fake_btc()
    t = 1200
    a, b = team.run(team.btc_market(d, h, tone)), team.run(team.btc_market(d[:t], h[:t], tone[:t]))
    for k in a.score:
        assert np.allclose(a.score[k][:t], b.score[k]), k
        assert np.allclose(a.value[k][:t], b.value[k]), k


def test_tomorrows_prices_do_not_change_todays_score():
    p, t = fake_panel(), 600
    a = team.run(team.shares_market(p))
    for x in (p.open, p.high, p.low, p.close, p.turnover, p.delivery):
        x[t + 1:] *= np.random.default_rng(9).uniform(0.5, 2, x[t + 1:].shape)
    b = team.run(team.shares_market(p))
    assert np.allclose(a.score["team"][: t + 1], b.score["team"][: t + 1])


# --- learning

def test_a_model_learns_a_real_pattern_and_needs_to_win_its_place():
    r = np.random.default_rng(0)
    x = r.uniform(-0.5, 0.5, (900, 50, 2))
    y = -0.3 * x[..., 0] + r.normal(0, 0.2, (900, 50))     # the first signal works the other way round
    s = Settings(days=5)
    _, betas, log = walk(x, y, np.ones((900, 50), bool), np.array([1.0, 1.0]), s)
    assert betas[0, 0] > 0 and betas[-1, 0] < -0.1
    assert any(won for *_, won in log) and all(new > old for _, old, new, won in log if won)
    _, still, none = walk(x, y, np.ones((900, 50), bool), np.array([1.0, 1.0]), s, learn=False)
    assert not none and (still == still[0]).all()


def test_noise_seldom_wins_a_contest():
    r = np.random.default_rng(3)
    x, y = r.uniform(-0.5, 0.5, (3000, 40, 3)), r.uniform(-0.5, 0.5, (3000, 40))
    _, _, log = walk(x, y, np.ones(y.shape, bool), np.ones(3), Settings(days=20))
    assert len(log) > 100 and np.mean([won for *_, won in log]) < 0.12


def test_votes_follow_results_slowly_and_within_limits():
    r = np.random.default_rng(0)
    ret = r.normal(0, 0.01, (1000, 3))
    ret[:500, 0] += 0.004
    ret[500:, 1] += 0.004
    v = votes(ret)
    assert np.allclose(v.sum(1), 1)
    assert v.min() >= 0.10 - 1e-9 and v.max() <= 0.70 + 1e-9
    assert np.abs(np.diff(v, axis=0)).max() <= 0.05 + 1e-9
    assert v[499].argmax() == 0 and v[-1].argmax() == 1


def test_a_late_bot_gets_a_trial_vote_then_joins():
    r = np.random.default_rng(0)
    ret = r.normal(0, 0.01, (300, 3))
    ret[200:, 2] += 0.01
    v = votes(ret, start=[0, 0, 200])
    assert (v[:200, 2] == 0).all() and np.allclose(v[200:240, 2], 0.10)
    assert v[-1, 2] > 0.2 and np.allclose(v.sum(1), 1)


def test_cap():
    w = cap(np.array([0.98, 0.01, 0.01]), np.array([True] * 3), 0.1, 0.7)
    assert np.allclose(w, [0.7, 0.15, 0.15])


# --- the paper account

def test_charges_for_a_20000_rupee_order():
    # 0.1% brokerage 20, exchange 0.594, SEBI 0.02, GST 3.71, STT 20, slippage 20, then stamp 3 or depository 23.6
    assert share_charges(20_000, True) == pytest.approx(67.32, abs=0.02)
    assert share_charges(20_000, False) == pytest.approx(87.92, abs=0.02)


def test_a_trade_fills_next_morning_and_pays_both_ways():
    b = Book(BITCOIN)
    b.decide("d0", {"BTC": 0.5})
    assert b.cash == 200_000 and b.buys == ["BTC"]
    b.fill("d1", {"BTC": 100.0}, {"BTC": 101.0}, {"BTC": 99.0}, 100.0)
    b.mark({"BTC": 110.0})
    assert b.value() == pytest.approx(200_000 * (1 - 0.0025 * 1) * 1.1, rel=2e-3)
    b.decide("d1", {"BTC": -0.1})
    t = b.fill("d2", {"BTC": 120.0}, {"BTC": 121.0}, {"BTC": 119.0}, 120.0)
    assert len(t) == 1 and not b.pos
    assert t[0]["result_pct"] == pytest.approx(20 - 0.25 - 0.30, abs=0.01) and t[0]["index_pct"] == pytest.approx(20)
    assert b.cash == pytest.approx(200_000 + t[0]["profit"])


def test_locked_and_missing_shares_do_not_trade():
    b = Book(SHARES)
    b.decide("d0", {"A": 0.5, "B": 0.4, "C": -0.4})
    b.fill("d1", {"A": 105.0, "B": 50.0}, {"A": 105.0, "B": 51.0}, {"A": 105.0, "B": 49.0}, 1.0)
    assert list(b.pos) == ["B"]                         # A is locked at its upper limit
    b.sells = {"B": "x"}
    assert b.fill("d2", {"B": 45.0}, {"B": 45.0}, {"B": 45.0}, 1.0) == []   # locked at its lower limit
    assert b.fill("d3", {}, {}, {}, 1.0) == [] and "B" in b.pos
    b.pos["B"].quiet = 10
    assert b.fill("d9", {}, {}, {}, 1.0)[0]["sell_price"] == 50.0           # gone for good: last price seen


def test_a_saved_book_carries_on_where_it_stopped():
    import json
    m = team.shares_market(fake_panel())
    sc = team.run(m, extras=False).score["team"]
    whole, _, b1, _ = replay(m, sc, SHARES, 260)
    _, _, b, _ = replay(m, sc, SHARES, 260, 500)
    b = Book(SHARES, json.loads(json.dumps(b.state())))
    for t in range(500, len(m.dates)):
        want = set(b.buys) | set(b.sells)
        at = lambda x: {k: x[t, m.col[k]] for k in want}  # noqa: E731
        b.fill(str(m.dates[t].date()), at(m.open), at(m.high), at(m.low), m.bench_open[t])
        b.mark({k: m.close[t, m.col[k]] for k in b.pos})
        j = np.flatnonzero(m.member[t])
        b.decide(str(m.dates[t].date()), dict(zip(m.symbols[j], sc[t, j])))
    assert b.value() == pytest.approx(whole[-1])


# --- the share table

def test_split_and_bonus_wording():
    f = sources._action_factor
    assert f("Bonus 1:1") == 0.5
    assert f("Bonus 3:2") == pytest.approx(0.4)
    assert f("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share") == pytest.approx(0.2)
    assert f("Face Value Split (Sub-Division) - From Rs 2/- Per Share To Re 1/- Per Share/Bonus 4:1") == pytest.approx(0.1)
    assert f("Interim Dividend - Rs 5 Per Share") == 1.0
    assert f("Rights 1:2 @ Premium Re 1/-") == 1.0


def raw_table(T=320, split_at=300, factor=0.5, gap=None):
    days = pd.bdate_range("2020-01-01", periods=T)
    rows = []
    for name, base in (("AAA", 100.0), ("BBB", 50.0), ("NIFTYBEES", 10.0)):
        last = base
        for i, d in enumerate(days):
            c = base * (1 + 0.001 * i)
            o = last
            if name == "AAA" and i >= split_at:
                c *= gap or factor
                if i == split_at:
                    o = c
            rows.append((d, name, True, o, max(o, c), min(o, c), c, last, 1000.0, 1e8, 500.0))
            last = c
    return pd.DataFrame(rows, columns=["date", "symbol", "eq"] + sources.COLS)


NAMES = {"names": {}, "changes": pd.DataFrame({"old": [], "new": [], "date": pd.to_datetime([])}), "funds": {"NIFTYBEES"}}


def test_a_bonus_is_not_a_crash():
    raw = raw_table()
    acts = pd.DataFrame({"symbol": ["AAA"], "date": [raw.date.unique()[300]], "factor": [0.5], "subject": ["Bonus 1:1"]})
    p = P.build(raw, acts, NAMES)
    c = p.close[:, list(p.symbols).index("AAA")]
    assert np.abs(c[1:] / c[:-1] - 1).max() < 0.01
    assert "NIFTYBEES" not in p.symbols and np.isfinite(p.fund_close).all()


def test_an_announced_factor_that_the_price_contradicts_is_ignored():
    raw = raw_table(gap=0.98)
    acts = pd.DataFrame({"symbol": ["AAA"], "date": [raw.date.unique()[300]], "factor": [0.5], "subject": ["Bonus 1:1"]})
    p = P.build(raw, acts, NAMES)
    c = p.close[:, list(p.symbols).index("AAA")]
    assert np.abs(c[1:] / c[:-1] - 1).max() < 0.03 and any("not applied" in n for n in p.notes)


def test_a_new_symbol_keeps_its_history():
    raw = raw_table()
    when = raw.date.unique()[310]
    raw.loc[(raw.symbol == "BBB") & (raw.date >= when), "symbol"] = "NEW"
    names = dict(NAMES, changes=pd.DataFrame({"old": ["BBB"], "new": ["NEW"], "date": [pd.Timestamp(when)]}))
    p = P.build(raw, pd.DataFrame(columns=["symbol", "date", "factor", "subject"]), names)
    assert "BBB" not in p.symbols and np.isfinite(p.close[:, list(p.symbols).index("NEW")]).all()


def test_the_list_of_shares_uses_only_the_past():
    T, N = 400, 30
    r = np.random.default_rng(0)
    v = r.lognormal(10, 1, (T, N))
    age = np.cumsum(np.ones((T, N)), 0)
    a = P.members(v, np.ones((T, N), bool), np.full((T, N), 10.0), age, size=5)
    v[321:] = v[321:, ::-1]
    b = P.members(v, np.ones((T, N), bool), np.full((T, N), 10.0), age, size=5)
    assert (a[:321] == b[:321]).all() and (a[-1] != b[-1]).any() and a[-1].sum() == 5


def test_nse_files_old_and_new():
    new = b"SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n" \
          b"RELIANCE, EQ, 25-Oct-2024, 2679.60, 2687.00, 2688.70, 2644.00, 2656.30, 2655.70, 2659.80, 9298748, 247328.26, 388238, 5955260, 64.04\n" \
          b"SOMEBOND, N1, 25-Oct-2024, 1, 1, 1, 1, 1, 1, 1, 1, 9.0, 1, -, -\n"
    d = sources.parse_nse(new, dt.date(2024, 10, 25))
    assert len(d) == 1 and d.turnover[0] == pytest.approx(2.4732826e10, rel=1e-5) and d.delivered[0] == 5955260
    assert sources.nse_url(dt.date(2017, 1, 2)).endswith("/2017/JAN/cm02JAN2017bhav.csv.zip")


def test_a_holiday_file_with_the_day_before_inside_is_refused():
    raw = b"SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n" \
          b"RELIANCE, EQ, 28-Mar-2024, 2679.60, 2687.00, 2688.70, 2644.00, 2656.30, 2655.70, 2659.80, 9298748, 247328.26, 388238, 5955260, 64.04\n"
    with pytest.raises(sources.Missing):
        sources.parse_nse(raw, dt.date(2024, 3, 29))


# --- the live run

from bots import news, page, paper  # noqa: E402


def live(tmp_path, runs, p=None, full=None):
    """Calls the live step as the daily job would. `runs` = (sessions known, time of the run)."""
    p, state = p or fake_panel(), {}
    for t, now in runs:
        m = team.shares_market(cut(p, t))
        paper.step(m, team.run(m), state, now, str(tmp_path))
        state = __import__("json").loads(__import__("json").dumps(state, default=float))
    return state["shares"], paper.read("trades.csv", str(tmp_path)), paper.read("daily.csv", str(tmp_path))


def morning(p, t, hour=1, minute=17):
    """The morning on which the first `t` sessions are known: the day of session t."""
    return dt.datetime.combine(p.dates[t].date(), dt.time(hour, minute), dt.timezone.utc)


def test_live_run_matches_the_test_on_past_prices(tmp_path):
    p = fake_panel()
    a, b = 500, 570
    s, trades, daily = live(tmp_path, [(t, morning(p, t)) for t in range(a, b + 1)])
    m = team.shares_market(cut(p, b))
    value, past, *_ = replay(m, team.run(m, extras=False).score["team"], SHARES, a - 1)
    assert float(daily[daily.book == "team"].value.iloc[-1]) == pytest.approx(value[-1], abs=0.01)
    assert (trades.book == "team").sum() == len(past) > 5


def test_a_late_run_gets_no_price_from_before_it(tmp_path):
    p = fake_panel()
    late = morning(p, 500, 6)                             # 11:30 AM in India, after the open
    s, trades, daily = live(tmp_path, [(500, late), (501, morning(p, 501))])
    assert not s["books"]["team"]["pos"] and s["books"]["team"]["buys"]     # that open was missed, new orders wait
    s, *_ = live(tmp_path / "x" if (tmp_path / "x").mkdir() is None else 0, [(500, morning(p, 500)), (501, morning(p, 501))])
    assert s["books"]["team"]["pos"]


def test_orders_still_fill_when_every_run_comes_after_the_open(tmp_path):
    p = fake_panel()
    s, trades, daily = live(tmp_path, [(t, morning(p, t, 7, 27)) for t in range(500, 504)])
    pos = s["books"]["team"]["pos"]
    # Made on day 500 after its open, so filled at the open of day 501, never at an earlier price.
    assert pos and {x["entry_day"] for x in pos} == {str(p.dates[501].date())}
    j = [list(p.symbols).index(x["symbol"]) for x in pos]
    assert [x["entry"] for x in pos] == pytest.approx(p.open[501, j].tolist())


def test_when_there_is_something_to_do():
    from bots.due import due
    at = lambda *x: dt.datetime(2026, 12, *x, tzinfo=dt.timezone.utc)  # noqa: E731
    state = {"shares": {"last": "2026-12-23"}, "bitcoin": {"last": "2026-12-23"}, "ran": at(24, 7, 27).isoformat()}
    assert not due(state, at(24, 18, 0)) and due(state, at(24, 19, 17))       # past midnight in India: Thursday's prices are due
    state["shares"]["last"] = "2026-12-24"
    assert not due(state, at(24, 23, 47)) and due(state, at(25, 0, 17))       # Bitcoin's day closes at midnight UTC
    state.update(bitcoin={"last": "2026-12-26"}, ran=at(27, 0, 30).isoformat())
    state["shares"]["last"] = "2026-12-25"
    assert not due(state, at(27, 3, 17))                                      # Sunday: Friday is still the last market day
    state.update(shares={"last": "2026-12-24"}, bitcoin={"last": "2026-12-25"}, ran=at(26, 0, 30).isoformat())
    assert not due(state, at(26, 1, 17)) and due(state, at(26, 2, 17))        # a holiday's prices never come: ask again, but not at once
    assert due({}, at(24, 1, 0))


def test_orders_are_not_rewritten_after_an_open_whose_prices_are_missing(tmp_path):
    p = fake_panel()
    s, *_ = live(tmp_path, [(500, morning(p, 500)), (500, morning(p, 501))])
    assert s["made_at"].startswith(str(p.dates[500].date()))


def test_a_split_does_not_change_what_a_position_is_worth(tmp_path):
    p = fake_panel()
    m = team.shares_market(cut(p, 501))
    state = {}
    paper.step(team.shares_market(cut(p, 500)), team.run(team.shares_market(cut(p, 500))), state, morning(p, 500), str(tmp_path))
    paper.step(m, team.run(m), state, morning(p, 501), str(tmp_path))
    pos = state["shares"]["books"]["team"]["pos"][0]
    j = list(p.symbols).index(pos["symbol"])
    q = cut(p, 502)
    before = pos["qty"] * p.close[501, j]
    for x in (q.open, q.high, q.low, q.close):
        x[:, j] *= 0.5                                    # a 1:1 bonus: all earlier prices are halved
    m = team.shares_market(q)
    paper.step(m, team.run(m), state, morning(p, 502), str(tmp_path))
    k = [x for x in state["shares"]["books"]["team"]["pos"] if x["symbol"] == pos["symbol"]]
    assert k and k[0]["qty"] == pytest.approx(2 * pos["qty"]) and k[0]["qty"] * k[0]["last"] == pytest.approx(before)


def test_weekend_orders_wait_for_monday():
    fri = dt.datetime(2026, 12, 18, 1, 17, tzinfo=dt.timezone.utc)
    assert paper.next_open("shares", fri).date() == dt.date(2026, 12, 18)
    assert paper.next_open("shares", fri + dt.timedelta(days=1)).date() == dt.date(2026, 12, 21)
    assert paper.next_open("bitcoin", fri).hour == 3


# --- news

@pytest.mark.parametrize("title,sign", [
    ("Suzlon wins 500 MW order from NTPC", 1), ("Yes Bank Q3 profit falls 20%", -1), ("Vodafone Idea narrows loss in Q3", 1),
    ("HAL shares jump 7% to fresh high", 1), ("CBI raids offices in fraud case", -1), ("Sensex ends flat", 0),
    ("Infosys denies fraud claims", 1), ("Actions taken or orders passed: X Limited has informed the Exchange", 0),
    ("Scheme of Arrangement: receipt of certified true copy of the order by the National Company Law Tribunal", 0), ("Bagging/Receiving of orders/contracts", 1), ("Profit booking drags Titan", -1)])
def test_tone(title, sign):
    assert np.sign(news.tone(title)) == sign


def test_headlines_reach_the_right_company():
    names = {"RELIANCE": "Reliance Industries Limited", "RPOWER": "Reliance Power Limited", "SUZLON": "Suzlon Energy Limited", "HDFCBANK": "HDFC Bank Limited",
             "HDFCLIFE": "HDFC Life Insurance Company Limited", "M&M": "Mahindra & Mahindra Limited", "M&MFIN": "Mahindra & Mahindra Financial Services Limited",
             "TATASTEEL": "Tata Steel Limited", "TATAPOWER": "Tata Power Company Limited"}
    h = [{"title": t, "source": "x"} for t in ("Suzlon wins big order", "Reliance Power surges 10%", "Tata Steel profit falls", "HDFC Life misses estimates",
                                               "Suzlon, Tata Steel, HDFC Bank, Tata Power among stocks that gained")]
    s = news.score_shares(h, [{"symbol": "TATAPOWER", "title": "Award of order: Tata Power has received an order"}], names, list(names))
    assert s["SUZLON"][0] > 0 and s["SUZLON"][1] == 1 and s["RPOWER"][0] > 0 and s["TATASTEEL"][0] < 0 and s["HDFCLIFE"][0] < 0 and s["TATAPOWER"][0] > 0
    assert "RELIANCE" not in s and "HDFCBANK" not in s


def test_a_broker_quoted_about_others_is_not_news_about_the_broker():
    names = {"ANGELONE": "Angel One Limited", "HINDALCO": "Hindalco Industries Limited", "ETERNAL": "ETERNAL LIMITED"}
    h = [{"title": t, "source": "x"} for t in ("Here's why Angel One is bullish on Hindalco", "Angel One profit falls 20%", "The eternal rally in gold")]
    s = news.score_shares(h, [], names, list(names))
    assert s["HINDALCO"][0] > 0 and s["ANGELONE"][0] < 0 and s["ANGELONE"][1] == 1 and "ETERNAL" not in s


def test_feeds_and_page_text_are_made_harmless():
    raw = b'<rss><item><title><![CDATA[A &amp; B <b>wins</b> [x](http://evil.example) | <script>]]></title><pubDate>Mon, 21 Dec 2026 10:00:00 +0530</pubDate></item></rss>'
    x = sources.parse_feed(raw, "s")
    assert len(x) == 1 and str(x[0]["time"]) == "2026-12-21 04:30:00+00:00"
    t = page.clean(x[0]["title"])
    assert not set("|<>[]()") & set(t) and "http" not in t and "wins" in t


def test_money():
    assert page.money(200000) == "₹2,00,000" and page.money(12345678) == "₹1,23,45,678" and page.money(999) == "₹999"


def test_the_page_says_too_early(tmp_path):
    p = fake_panel()
    home = tmp_path / "paper"
    home.mkdir()
    state = {}
    log = pd.DataFrame({"date": [str(p.dates[499].date())], "symbol": ["S01"], "score": [0.8]})
    for t in range(500, 506):
        m = team.shares_market(cut(p, t), log)
        r = team.run(m)
        books, _ = paper.step(m, r, state, morning(p, t), str(home))
        paper.learned(m, r, state, str(home))
    d, h, tone = fake_btc()
    b = team.btc_market(d, h, tone)
    rb = team.run(b)
    bb, _ = paper.step(b, rb, state, dt.datetime(2026, 12, 22, 1, tzinfo=dt.timezone.utc), str(home))
    text = page.make(morning(p, 505), {"shares": m, "bitcoin": b}, {"shares": r, "bitcoin": rb}, {"shares": books, "bitcoin": bb}, state,
                     [{"date": str(m.dates[-1].date()), "symbol": "S01", "score": 0.8, "title": "S01 wins"}], (0.1, 0.2), [{"title": "x", "source": "y"}], ["a problem"], str(home))
    assert text.count("Too early to tell") == 2 and "a problem" in text and "Holding now" in text
    assert "nan" not in text.lower().replace("finan", "")
    assert r.votes[-1, r.bots.index("news")] == pytest.approx(0.10)


# --- why a trade lost

from bots import review  # noqa: E402


@pytest.mark.parametrize("label,change", [
    ("charges", {"move": 0.2}), ("market", {"others": -7.0}), ("news", {"bad_day_move": -8.0, "bad_day_size": 5.0, "bad_news": "X probed"}),
    ("shock", {"bad_day_move": -8.0, "bad_day_size": 5.0}), ("swing", {"usual": 15.0}), ("timing", {"best": 9.0}), ("wrong", {}), ("unknown", {"usual": np.nan})])
def test_each_cause(label, change):
    f = {"move": -10.0, "others": 1.0, "usual": 6.0, "best": 1.0, "worst": -11.0, "bad_day": "2026-01-05", "bad_day_move": -2.0, "bad_day_size": 1.0, "bad_news": "",
         "charges": 0.7, "days": 12, **change}
    assert review.cause(f) == label
    text = review.explain(label, f)
    assert text and "nan" not in text and (label != "news" or "probed" in text)


def test_the_reason_uses_nothing_after_the_sale():
    p = fake_panel()
    m = team.shares_market(p)
    r = team.run(m, extras=False)
    x = next(x for x in r.trades["team"] if x["sold"] < str(p.dates[600].date()))
    t = int(p.dates.searchsorted(pd.Timestamp(x["sold"])))
    a = review.facts(m, r, x)
    assert np.isfinite(a["usual"]) and np.isfinite(a["others"]) and a["worst"] <= a["move"] <= a["best"]
    for y in (p.open, p.high, p.low, p.close):
        y[t + 1:] *= 3.0
    p.close[t] *= 2.0                                     # the sale was at that day's open, so its close is the future too
    assert review.facts(m, r, x) == a


def trade(day, result):
    return {"symbol": "A", "picked": str(day.date()), "sold": str(day.date()), "result_pct": result}


def test_lessons_need_strong_evidence_and_are_forgotten():
    r, days = np.random.default_rng(0), pd.bdate_range("2020-01-01", periods=2000)
    sign = np.zeros((2000, 1), bool)
    sign[::4] = True
    les = review.Lessons({"it rained": sign}, {"A": 0}, days)
    for i in range(60):
        les.add(trade(days[i], -8.0 if sign[i, 0] else 3.0 + r.normal()), i)
        if i == 40:
            assert not les.avoid(40).any()                # only 11 trades with the sign: too few
    for i in range(60, 100):
        les.add(trade(days[i], (-8.0 if sign[i, 0] else 3.0) + r.normal()), i)
    assert les.avoid(100)[0] and not les.avoid(101)[0]    # avoided only on days that show the sign
    assert "now avoid" in les.lesson(trade(days[96], -8.0), 101)[1]
    assert not les.avoid(1900).any()                      # evidence over five years old no longer counts


def test_noise_teaches_nothing():
    r, days = np.random.default_rng(1), pd.bdate_range("2020-01-01", periods=400)
    les = review.Lessons({"it rained": r.random((400, 1)) < 0.3}, {"A": 0}, days)
    acted = 0
    for i in range(400):
        les.add(trade(days[i], r.normal(0, 10)), i)
        acted += les.avoid(i).any()
    assert acted < 40


def test_every_closed_trade_gets_a_reason_and_the_page_shows_it(tmp_path):
    p, home = fake_panel(), tmp_path / "paper"
    home.mkdir()
    s, trades, daily = live(home, [(t, morning(p, t)) for t in range(500, 540)])
    rev = paper.read("reviews.csv", str(home))
    mine = trades[trades.book == "team"]
    assert len(rev) == len(mine) > 3 and list(rev.columns) == review.FIELDS
    assert ((rev.cause == "won") == (mine.profit.to_numpy() >= 0)).all()
    lost = rev[rev.cause != "won"]
    assert len(lost) and (lost.what_happened != "").all() and (lost.lesson != "").all() and (rev.why_bought != "").any()
    m = team.shares_market(cut(p, 539))
    r = team.run(m)
    text = page.make(morning(p, 539), {"shares": m}, {"shares": r}, {"shares": {k: Book(SHARES, v) for k, v in s["books"].items()}}, {"shares": s}, [], None, [], [], str(home))
    assert "Why losing trades lost" in text and lost.what_happened.iloc[-1] in text and f"All {len(lost)} losses" in text


def test_trading_goes_on_when_the_reasons_fail(tmp_path, monkeypatch):
    p = fake_panel()
    runs = [(t, morning(p, t)) for t in range(500, 540)]
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    s, trades, _ = live(tmp_path / "a", runs)
    monkeypatch.setattr(review, "warnings", lambda *a: 1 / 0)
    s2, trades2, _ = live(tmp_path / "b", runs)
    assert trades.equals(trades2) and s["books"] == s2["books"]
    rev = paper.read("reviews.csv", str(tmp_path / "b"))
    assert len(rev) == (trades2.book == "team").sum() and set(rev.cause) == {"won", "Unknown"}
