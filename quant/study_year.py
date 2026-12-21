"""One year of public OKX prices: does any simple rule survive costs?

Every variant tried is listed in `grid()` and counted against the result. The
first 60% of the year picks the best variant of each family; the last 40% is
only used to grade that pick.
"""
import numpy as np
import pandas as pd

from . import backtest as B, features as F, history as H, risk, stats as S

DAY = 86_400_000
SPLIT = 0.6
VOL_MIN = 240       # minutes of trailing volatility for the fast rules


def minute_funding(ts, fund):
    """Hyperliquid's hourly rate, charged on the minute it is paid. Used as a
    stand-in for OKX, whose own funding history only goes back three months."""
    out = np.zeros(len(ts))
    i = np.searchsorted(ts, fund.ts.to_numpy(), side="right") - 1
    ok = (i >= 0) & (i < len(ts))
    np.add.at(out, i[ok], fund.rate.to_numpy()[ok])
    return out


def slow_grid(h1, funding):
    """Trend rules on hourly bars, scaled down in wild markets, never above 1x."""
    def always_on(family, name, pos):
        r = B.run_positions(h1, F.vol_target(pos, h1.close, 24 * 14), B.OKX, funding=funding)
        return family, name, B.daily(r.ts, r.net), r

    for n in (4, 12, 24, 72, 168, 336, 720):
        yield always_on("trend, long or short", f"{n}h", F.trend(h1.close, n))
        yield always_on("trend, long only", f"{n}h", F.trend(h1.close, n, long_only=True))
    for n in (24, 72, 168, 336):
        yield always_on("breakout", f"{n}h channel", F.breakout(h1.high, h1.low, h1.close, n))


def long_run(end_ms, split_ms, since="2020-01-01"):
    """The slow rules from 2020 on: picked on the years before `split_ms`, graded
    on what follows. Funding is Hyperliquid's from mid-2023 and the usual 0.01%
    per 8 hours before that."""
    start = int(pd.Timestamp(since, tz="UTC").timestamp() * 1000)
    h1 = H.okx_candles(start, end_ms, "1H")
    fund = H.hl_funding(int(pd.Timestamp("2023-05-15", tz="UTC").timestamp() * 1000), end_ms)
    f = np.where(h1.ts < fund.ts.iloc[0], 0.0001 / 8, minute_funding(h1.ts.to_numpy(), fund))
    split = split_ms // DAY
    rows, cols = [], []
    for fam, name, d, _ in slow_grid(h1, f):
        year = pd.to_datetime(d.index * DAY, unit="ms").year
        before, after = d[d.index < split], d[d.index >= split]
        rows.append({"family": fam, "variant": name, "sharpe": S.sharpe(d), "sharpe_before": S.sharpe(before),
                     "sharpe_after": S.sharpe(after), "net_pct_after": after.sum() / 100,
                     "max_drawdown_pct": risk.max_drawdown(d), **{str(y): v for y, v in (d.groupby(year).sum() / 100).items()}})
        cols.append(d)
    table, mat = pd.DataFrame(rows), pd.concat(cols, axis=1).to_numpy()
    days = cols[0].index.to_numpy()

    def grade(i):
        d = mat[:, i]
        after = days >= split
        m, lo, hi, p = S.block_ci(days * DAY, d, 30 * DAY)
        return {"family": table.family[i], "variant": table.variant[i], "sharpe": S.sharpe(d), "bp_per_day": m, "lo": lo, "hi": hi,
                "p": p, "deflated": S.deflated_sharpe(d, len(table)), "max_drawdown_pct": risk.max_drawdown(d),
                "worst_12m_pct": float(pd.Series(d).rolling(365).sum().min() / 100),
                "after": S.block_ci(days[after] * DAY, d[after], 30 * DAY), "after_sharpe": S.sharpe(d[after]),
                "leverage": risk.leverage_table(d), "leverage_low": risk.leverage_table(d - m + lo),
                "safe_size": risk.safe_size(days * DAY, d, 30 * DAY)}
    px = h1.set_index(pd.to_datetime(h1.ts, unit="ms"))
    o = h1.open.to_numpy()
    bh = B.daily(h1.ts, np.append(o[1:] / o[:-1] - 1, 0.0) * 1e4)
    return {"hold": {"sharpe": S.sharpe(bh), "return_pct": 100 * (o[-1] / o[0] - 1), "max_drawdown_pct": 100 * float(
                (1 - h1.close / h1.close.cummax()).max())},
            "table": table, "from": str(px.index[0])[:10], "to": str(px.index[-1])[:10], "missing_bars": H.missing_bars(h1, "1H"),
            "buy_and_hold": {str(y): 100 * (g.close.iloc[-1] / g.open.iloc[0] - 1) for y, g in px.groupby(px.index.year)},
            "luck_p": S.luck_p(mat), "picked_before": grade(int(table.sharpe_before.idxmax())),
            "best_overall": grade(int(table.sharpe.idxmax()))}


def grid(m1, fund):
    """Yields (family, name, daily net bp, trades or None) for every variant."""
    f1 = minute_funding(m1.ts.to_numpy(), fund)
    vol = F.trailing_z(m1.btc, VOL_MIN)
    c = B.OKX

    def event(family, name, sig, hold, **k):
        t = B.simulate(m1, sig, hold, c, funding=f1, **k)
        return family, name, B.daily(t.entry_ts, t.net), t

    for m in (1, 5, 15):
        z = F.move_z(m1.close, m, VOL_MIN)
        for th in (2, 3, 4):
            s = F.fade(z, th)
            for hold in (5, 15, 60):
                n = f"{m}m move > {th} sd, hold {hold}m"
                yield event("fade", n, s, hold)
                yield event("chase", n, -s, hold)
                yield event("fade, limit entry", n, s, hold, maker_entry=True)
        s = np.where(vol > 3, F.fade(z, 2), 0)
        for hold in (5, 15, 60):
            n = f"{m}m move > 2 sd on heavy volume, hold {hold}m"
            yield event("fade on volume", n, s, hold)
            yield event("chase on volume", n, -s, hold)

    h1 = F.resample(m1, 60)
    fh = minute_funding(h1.ts.to_numpy(), fund)
    yield from slow_grid(h1, fh)

    # funding known at the close of the hour in which it was paid
    rate = F.onto_bars(h1.ts, 3_600_000, fund.ts, fund.rate, 2 * 3_600_000)
    s = F.trailing_rank_signal(rate, 720)
    for hold in (8, 24):
        for fam, sg in (("against extreme funding", -s), ("with extreme funding", s)):
            t = B.simulate(h1, sg, hold, c, funding=fh)
            yield fam, f"hold {hold}h", B.daily(t.entry_ts, t.net), t


def walk_forward(mat, train=90, step=30):
    """Each month, trade the variant with the best Sharpe over the last 90 days,
    or nothing if none was positive. Returns the daily bp actually earned."""
    out = []
    for a in range(train, len(mat), step):
        sr = np.array([S.sharpe(mat[a - train:a, i]) for i in range(mat.shape[1])])
        i = int(np.argmax(sr))
        out.append(mat[a:a + step, i] if sr[i] > 0 else np.zeros(len(mat[a:a + step])))
    return np.concatenate(out)


def carry(fund, spot_taker=10.0):
    """Hold BTC spot and short the same amount of perp: price cancels, funding
    stays. Per year, on the full amount of money tied up (spot + 1x margin)."""
    days = (fund.ts.iloc[-1] - fund.ts.iloc[0]) / DAY
    gross = fund.rate.sum() * 1e4 * 365 / days
    cost = 2 * (spot_taker + B.HYPERLIQUID.taker + B.HYPERLIQUID.slip)
    monthly = fund.groupby(pd.to_datetime(fund.ts, unit="ms").dt.strftime("%Y-%m")).rate.sum() * 100
    return {"funding_pct_of_position": gross / 100, "cost_pct": cost / 100, "net_pct_on_capital": (gross - cost) / 200,
            "months_negative": int((monthly < 0).sum()), "months": len(monthly), "worst_month_pct": float(monthly.min()),
            "share_of_hours_positive": float((fund.rate > 0).mean())}


def run(end_ms, days=365):
    start = end_ms - days * DAY
    m1, fund = H.okx_candles(start, end_ms, "1m"), H.hl_funding(start, end_ms)
    all_days = np.arange(m1.ts.iloc[0] // DAY, m1.ts.iloc[-1] // DAY + 1)
    fam, names, cols, det = [], [], [], []
    for f, n, d, t in grid(m1, fund):
        fam.append(f), names.append(n), cols.append(d.reindex(all_days, fill_value=0.0).to_numpy()), det.append(t)
    mat = np.column_stack(cols)
    cut = int(len(all_days) * SPLIT)
    cut_ms = int(all_days[cut]) * DAY
    sr = np.array([S.sharpe(x) for x in mat.T])
    sr_in = np.array([S.sharpe(x) for x in mat[:cut].T])

    rows = []
    for i, t in enumerate(det):
        r = {"family": fam[i], "variant": names[i], "sharpe": sr[i], "sharpe_in": sr_in[i],
             "sharpe_out": S.sharpe(mat[cut:, i]), "net_pct": mat[:, i].sum() / 100, "net_pct_out": mat[cut:, i].sum() / 100}
        if "gross" in t and "entry_ts" in t:
            out = t[t.entry_ts >= cut_ms]
            r.update(trades=len(t), gross_bp=t.gross.mean(), net_bp=t.net.mean(), trades_out=len(out),
                     gross_out=out.gross.mean(), net_out=out.net.mean())
        rows.append(r)
    table = pd.DataFrame(rows)

    picks = []
    for f, g in table.groupby("family", sort=False):
        i = g.sharpe_in.idxmax()
        r = table.loc[i].to_dict()
        t = det[i]
        if "entry_ts" in t:
            o = t[t.entry_ts >= cut_ms]
            _, r["lo"], r["hi"], _ = S.block_ci(o.entry_ts, o.net, DAY)
        r["variants"] = len(g)
        picks.append(r)

    best = int(np.argmax(sr))
    wf = walk_forward(mat)
    hold = m1.close.iloc[-1] / m1.open.iloc[0] - 1
    # the rule frozen in the 17-hour study: 1m move, 2 sd, 15 minutes
    j = next(i for i in range(len(names)) if fam[i] == "fade" and names[i] == "1m move > 2 sd, hold 15m")
    t = det[j]
    frozen = {k: S.block_ci(t.entry_ts, t[k], DAY) for k in ("gross", "net")}
    by_month = t.groupby(pd.to_datetime(t.entry_ts, unit="ms").dt.strftime("%Y-%m")).gross.mean()
    return {
        "long_run": long_run(end_ms, start),
        "bars": len(m1), "missing_bars": H.missing_bars(m1), "from": str(pd.to_datetime(m1.ts.iloc[0], unit="ms")),
        "to": str(pd.to_datetime(m1.ts.iloc[-1], unit="ms")), "holdout_from": str(pd.to_datetime(cut_ms, unit="ms"))[:10],
        "buy_and_hold_pct": 100 * hold, "variants": len(names), "table": table, "picks": pd.DataFrame(picks),
        "positive_after_costs": int((mat.sum(0) > 0).sum()),
        "best": {**table.iloc[best].to_dict(), "deflated": S.deflated_sharpe(mat[:, best], len(names)),
                 "max_drawdown_pct": risk.max_drawdown(mat[:, best]), "kelly": risk.kelly(mat[:, best]),
                 "safe_size": risk.safe_size(np.arange(len(mat)), mat[:, best], 5),
                 "leverage": risk.leverage_table(mat[:, best])},
        "luck_p": S.luck_p(mat),
        "walk_forward": {"net_pct": wf.sum() / 100, "sharpe": S.sharpe(wf), "max_drawdown_pct": risk.max_drawdown(wf), "days": len(wf)},
        "frozen": {"trades": len(t), "gross": frozen["gross"], "net": frozen["net"], "sd": t.gross.std(),
                   "months_positive": int((by_month > 0).sum()), "months": len(by_month)},
        "carry": carry(fund),
        "liquidation": [{"leverage": lv, **{f"{h}h {n}": risk.liquidation_odds(m1, lv, h, side=s)
                                            for h in (24, 168) for n, s in (("long", 1), ("short", -1))}}
                        for lv in (3, 5, 10, 20, 50)],
    }
