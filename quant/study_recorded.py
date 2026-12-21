"""The recorder's own data: order flow, books, liquidations and wallets, which
no public history has. Prices are OKX's 1-second candles for the same hours
(no holes) and Hyperliquid's recorded trades.

The rules and settings below were fixed before this was run on anything after
SEEN_UNTIL, when the first 50 tests were done, so the hours after it are a fair
exam. Signals are read once a minute, at the minute's close, and orders fill
DELAY_S seconds later.
"""
import numpy as np
import pandas as pd

from . import backtest as B, features as F, history as H, recorded as D, stats as S

MIN, HOUR = 60_000, 3_600_000
SEEN_UNTIL = int(pd.Timestamp("2026-12-19 14:45", tz="UTC").timestamp() * 1000)
DELAY_S = 2
REST_S = 60  # how long a limit order waits before it is cancelled
W = 240    # trailing window, minutes


def signals(okx, hl):
    """Yields (name, venue, signal per minute, hold in minutes)."""
    ts = okx.ts.to_numpy()
    z_okx, z_hl = F.move_z(okx.close, 1, W), F.move_z(hl.close, 1, W)
    yield "Fade a sharp 1-minute move (OKX)", "okx", F.fade(z_okx, 2), 15
    yield "Fade a sharp 1-minute move (Hyperliquid)", "hl", F.fade(z_hl, 2), 15

    ctx = D.hl_context()
    oracle = F.onto_bars(ts, MIN, ctx.avail, ctx.oracle, 2 * MIN)
    gap = F.trailing_z(np.log(hl.close.to_numpy() / oracle), W)
    yield "Hyperliquid price back to its oracle", "hl", F.fade(gap, 2), 15

    liq = D.liquidations()
    liq = liq[~liq.late]
    net = liq.assign(q=liq.sign * liq.btc).groupby(liq.avail // MIN * MIN).q.sum().reindex(ts, fill_value=0.0)
    size = net.abs()
    big = size > size.where(size > 0).shift(1).rolling(720, min_periods=20).quantile(0.9)
    yield "Bounce after BTC liquidations", "okx", np.where(big, -np.sign(net), 0), 15

    b = D.books("okx")
    depth = F.onto_bars(ts, MIN, b.avail, b.depth_5, 2 * MIN)
    thin = F.trailing_z(depth, W) < -1
    yield "Fade a move into a thin book", "okx", np.where(thin, F.fade(z_okx, 1), 0), 5
    imb = F.onto_bars(ts, MIN, b.avail, b.imb_5, 2 * MIN)
    yield "Follow OKX book imbalance", "okx", F.trailing_rank_signal(imb, W), 5

    h = D.books("hl")
    h = h[h.kind == "sig4"]
    imb = F.onto_bars(ts, MIN, h.avail, h.imb_25, 2 * MIN)
    yield "Follow Hyperliquid book imbalance", "hl", F.trailing_rank_signal(imb, W), 15

    t = D.okx_trades()
    t = t[t.inst == D.SWAP]
    # seconds the recorder missed have no flow, so use the share of volume that
    # was buying, which a hole does not bias, and skip minutes that are mostly hole
    g = (t["sign"] * t.sz).groupby(t.ts // MIN * MIN).sum() / t.sz.groupby(t.ts // MIN * MIN).sum()
    secs = (t.ts // 1000).drop_duplicates()
    covered = secs.groupby(secs * 1000 // MIN * MIN).size()
    flow = g.where(covered >= 30).reindex(ts).to_numpy()
    fz = F.trailing_z(flow, W)
    yield "Follow one-sided buying or selling", "okx", -F.fade(fz, 2), 5
    yield "Fade one-sided buying or selling", "okx", F.fade(fz, 2), 15

    w = D.wallet_btc_flow()
    w = w[w.gap_ms < 15 * MIN]
    s = -F.fade(F.trailing_z(w.btc, 72, 24), 2)
    first = np.searchsorted(ts + MIN, w.avail.to_numpy())    # the minute close that first knows it
    sig = np.zeros(len(ts))
    ok = first < len(ts)
    sig[first[ok]] = s[ok]
    yield "Follow the tracked wallets", "okx", sig, 15


def evaluate(sig_min, sec, hold_min, costs, maker_entry=False):
    """Runs a per-minute signal on 1-second prices, DELAY_S after each close."""
    s = np.zeros(len(sec))
    s[59::60] = sig_min
    return B.simulate(sec, s, hold_min * 60, costs, delay_bars=DELAY_S,
                      maker_entry=maker_entry, rest_bars=REST_S)


def run():
    q = D.quality()
    start = int(pd.Timestamp(q["from"], tz="UTC").timestamp() * 1000)
    end = (int(pd.Timestamp(q["to"], tz="UTC").timestamp() * 1000) + 5 * MIN) // HOUR * HOUR
    sec = {"okx": H.okx_candles(start, end, "1s"), "hl": F.tape(D.hl_trades(), start, end)}
    if H.missing_bars(sec["okx"], "1s") or len(sec["okx"]) != len(sec["hl"]):
        raise RuntimeError("the 1-second price series has holes")
    minute = {}
    for v, d in sec.items():
        g = d.groupby(d.ts // MIN * MIN)
        minute[v] = pd.DataFrame({"ts": g.ts.first(), "open": g.open.first(), "close": g.close.last()}).reset_index(drop=True)
    costs = {"okx": B.OKX, "hl": B.HYPERLIQUID}
    rows = []
    for name, v, sig, hold in signals(minute["okx"], minute["hl"]):
        t = evaluate(sig, sec[v], hold, costs[v])
        m = evaluate(sig, sec[v], hold, costs[v], maker_entry=True)
        new = t.entry_ts >= SEEN_UNTIL
        r = {"rule": name, "hold_min": hold, "trades": len(t), "cost": costs[v].round_trip(), "net_all": t.net.mean(),
             "gross_seen": t.gross[~new].mean(), "trades_seen": int((~new).sum()), "trades_new": int(new.sum()),
             "net_limit_entry": m.net.mean(), "trades_limit_entry": len(m), "sd": t.gross.std()}
        for k, d in (("all", t), ("new", t[new])):
            r[f"gross_{k}"], r[f"lo_{k}"], r[f"hi_{k}"], r[f"p_{k}"] = S.block_ci(d.entry_ts, d.gross, HOUR)
        r["trades_for_proof"] = S.trades_needed(r["gross_all"], r["sd"])
        rows.append(r)
    table = pd.DataFrame(rows)
    table["p_all_adj"], table["p_new_adj"] = S.holm(table.p_all), S.holm(table.p_new)

    a = sec["okx"].set_index("ts").close
    t = D.okx_trades()
    t = t[t.inst == D.SWAP].groupby(t.ts // 1000 * 1000).px.last()
    both = pd.concat([a, t], axis=1, keys=["candle", "trades"]).dropna()
    agree = float((both.candle == both.trades).mean())
    books = {v: D.books(v) for v in ("okx", "hl")}
    slip = {"okx": books["okx"].cost_100k.mean(), "hl": books["hl"].cost_100k.mean()}
    return {"quality": q, "table": table, "from": str(pd.to_datetime(start, unit="ms")), "to": str(pd.to_datetime(end, unit="ms")),
            "price_check": agree, "slippage_100k_bp": slip,
            "btc_change_pct": 100 * (sec["okx"].close.iloc[-1] / sec["okx"].open.iloc[0] - 1)}
