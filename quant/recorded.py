"""Loads the recorder's files, on exchange time, with quality checks.

Two clocks matter and are kept apart:
- `ts`: when it happened, by the exchange's clock. Prices are built on this.
- `avail`: the earliest moment a live program could have acted on the row.
  Signals may only use rows whose `avail` has passed.
"""
import glob
import gzip
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from .paths import DATA, cache_path

SWAP = "BTC-USDT-SWAP"
CONTRACT_BTC = 0.01      # one OKX BTC-USDT-SWAP contract
LATE_LIQ_MS = 60_000     # OKX re-sends some liquidations hours after the fact
SNAPSHOT_DELAY_MS = 1000  # assumed answer time for rows from before `recv` existed


def files(ds, ext="*"):
    return sorted(glob.glob(os.path.join(DATA, ds, "*", f"*.{ext}.gz")))


def _jsonl(f):
    with gzip.open(f, "rt") as h:
        return [json.loads(x) for x in h]


def _run_id(f):
    p = f.split(os.sep)
    return p[-2] + "_" + p[-1][:4]


def _map(fn, fs, workers=4):
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(fn, fs, chunksize=max(1, len(fs) // (workers * 8))))


def _cached(name, ds, build):
    """Rebuilds when files are added, so the cache follows the recorder."""
    fs = files(ds)
    if not fs:
        raise FileNotFoundError(f"no recorded files under {os.path.join(DATA, ds)}")
    f = cache_path(f"{name}_{len(fs)}_{_run_id(fs[-1])}.pkl")
    if os.path.exists(f):
        return pd.read_pickle(f)
    d = build(fs)
    d.to_pickle(f)
    return d


# ------------------------------------------------------------------ trades

def _okx_trades(f):
    d = pd.read_csv(f, dtype={"side": str, "inst": str})
    return d.assign(run=_run_id(f))


def okx_trades():
    """OKX taker orders on exchange time. `contracts` for the swap are 0.01 BTC."""
    def build(fs):
        d = pd.concat(_map(_okx_trades, fs), ignore_index=True)
        d = d.drop_duplicates(["inst", "trade_id"]).sort_values(["inst", "trade_id"])
        d["sign"] = np.where(d.side == "buy", 1, -1).astype(np.int8)
        return d.drop(columns="side").reset_index(drop=True)
    return _cached("okx_trades", "okx/trades", build)


def _hl_trades(f):
    d = pd.read_csv(f, usecols=["recv_ms", "time", "px", "sz", "side", "tid"])
    return d.assign(run=_run_id(f))


def hl_trades():
    def build(fs):
        d = pd.concat(_map(_hl_trades, fs), ignore_index=True)
        d = d.drop_duplicates("tid").rename(columns={"time": "ts"}).sort_values(["ts", "tid"])
        d["sign"] = np.where(d.side == "B", 1, -1).astype(np.int8)
        return d.drop(columns="side").reset_index(drop=True)
    return _cached("hl_trades", "hyperliquid/trades", build)


# ------------------------------------------------------------------ books

def book_stats(bids, asks, bands=(5, 10, 25)):
    """Mid, spread and depth from [[price, size, ...], ...], best level first.
    `imb_k` = (bid - ask) / (bid + ask) size within k bp of mid; NaN when the
    book does not reach that far on both sides, instead of a one-sided number."""
    b = np.array([[float(x[0]), float(x[1])] for x in bids])
    a = np.array([[float(x[0]), float(x[1])] for x in asks])
    mid = (b[0, 0] + a[0, 0]) / 2
    out = {"mid": mid, "spread_bp": (a[0, 0] - b[0, 0]) / mid * 1e4}
    reach = min((mid - b[-1, 0]), (a[-1, 0] - mid)) / mid * 1e4
    for k in bands:
        if reach < k:
            out[f"depth_{k}"] = out[f"imb_{k}"] = np.nan
            continue
        db = b[b[:, 0] >= mid * (1 - k / 1e4), 1].sum()
        da = a[a[:, 0] <= mid * (1 + k / 1e4), 1].sum()
        out[f"depth_{k}"] = db + da
        out[f"imb_{k}"] = (db - da) / (db + da) if db + da > 0 else np.nan
    return out


def walk_cost_bp(levels, mid, usd, unit=1.0):
    """How far from mid a market order of `usd` fills on average, in bp.
    NaN if the visible book is too thin."""
    left, paid, got = usd, 0.0, 0.0
    for x in levels:
        px, sz = float(x[0]), float(x[1]) * unit
        take = min(left, px * sz)
        paid += take
        got += take / px
        left -= take
        if left <= 1e-9:
            return abs(paid / got / mid - 1) * 1e4
    return np.nan


def _available(r, ts):
    return r["recv"] if "recv" in r else max(r["t"], ts) + SNAPSHOT_DELAY_MS


def _books(f):
    out = []
    for r in _jsonl(f):
        venue = "okx" if "inst" in r else "hl"
        kind = r["inst"] if venue == "okx" else r["agg"]
        if kind not in (SWAP, "exact", "sig4"):
            continue
        ts = int(r["ts"] if venue == "okx" else r["time"])
        row = {"ts": ts, "avail": _available(r, ts), "kind": kind, **book_stats(r["bids"], r["asks"])}
        if kind != "sig4":
            unit = CONTRACT_BTC if venue == "okx" else 1.0
            for usd in (10_000, 100_000):
                row[f"cost_{usd // 1000}k"] = (walk_cost_bp(r["bids"], row["mid"], usd, unit)
                                               + walk_cost_bp(r["asks"], row["mid"], usd, unit)) / 2
        out.append(row)
    return out


def books(venue):
    """One row per snapshot. The recorder's `minute` label repeats when a run
    starts, so rows are identified by exchange time instead."""
    def build(fs):
        d = pd.DataFrame([r for x in _map(_books, fs) for r in x])
        return d.drop_duplicates(["kind", "ts"]).sort_values(["kind", "ts"]).reset_index(drop=True)
    return _cached(f"books_{venue}", {"okx": "okx/orderbook", "hl": "hyperliquid/orderbook"}[venue], build)


def _ctx(f):
    out = []
    for r in _jsonl(f):
        if r["src"] == "btc_asset_ctx":
            d = r["data"]
            # no exchange time here; before `recv` was stored it could sit behind
            # other calls for seconds, so assume it was slow
            out.append({"ts": r["t"], "avail": r.get("recv", r["t"] + 5000), "mark": float(d["markPx"]),
                        "oracle": float(d["oraclePx"]), "oi": float(d["openInterest"]),
                        "funding": float(d["funding"]), "premium": float(d["premium"] or "nan")})
    return out


def hl_context():
    def build(fs):
        d = pd.DataFrame([r for x in _map(_ctx, fs) for r in x])
        return d.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    return _cached("hl_ctx", "hyperliquid/market", build)


# ------------------------------------------------------------------ liquidations

def _liq(f):
    return [{"avail": r["recv_ms"], "ts": int(d["ts"]), "sign": 1 if d["side"] == "buy" else -1,
             "btc": float(d["sz"]) * CONTRACT_BTC, "px": float(d["bkPx"])}
            for r in _jsonl(f) if r["instId"] == SWAP for d in r["details"]]


def liquidations():
    """BTC liquidations. `sign` is the forced order's direction (-1 = longs being
    sold out). Rows that OKX sent over a minute late are flagged, not used."""
    def build(fs):
        d = pd.DataFrame([r for x in _map(_liq, fs) for r in x]).drop_duplicates()
        d["late"] = d.avail - d.ts > LATE_LIQ_MS
        return d.sort_values("ts").reset_index(drop=True)
    return _cached("liq", "okx/liquidations", build)


# ------------------------------------------------------------------ wallets

def _wallet_btc(f):
    out, t = {}, 0
    for r in _jsonl(f):
        pos = [p["position"] for p in r["data"].get("assetPositions", [])]
        out[r["wallet"]] = sum(float(p["szi"]) for p in pos if p["coin"] == "BTC")
        t = max(t, r["t"])
    return {"avail": t, "pos": out}


def wallet_btc_flow():
    """Net BTC bought by tracked wallets between consecutive runs, counting only
    wallets seen in both, so a wallet joining the list is not read as a trade."""
    def build(fs):
        s = [x for x in _map(_wallet_btc, fs) if x["avail"]]
        s.sort(key=lambda x: x["avail"])
        rows = []
        for a, b in zip(s, s[1:]):
            both = a["pos"].keys() & b["pos"].keys()
            rows.append({"avail": b["avail"], "gap_ms": b["avail"] - a["avail"], "wallets": len(both),
                         "btc": sum(b["pos"][w] - a["pos"][w] for w in both)})
        return pd.DataFrame(rows)
    return _cached("wallet_flow", "hyperliquid/wallet_positions", build)


# ------------------------------------------------------------------ quality

def quality():
    """What is missing, late or repeated in the recording."""
    runs = pd.DataFrame([r for f in files("_meta/runs") for r in _jsonl(f)])
    start = pd.to_datetime(runs.run_start, format="ISO8601").astype("datetime64[ms, UTC]").astype("int64")
    hole = (start.shift(-1) - (start + runs.seconds * 1000)).dropna().clip(lower=0) / 1000
    span = (start.iloc[-1] + runs.seconds.iloc[-1] * 1000 - start.iloc[0]) / 1000
    o, h, liq = okx_trades(), hl_trades(), liquidations()
    s = o[o.inst == SWAP]
    # OKX trade ids count every fill and each row carries its fill count, so the
    # ids show exactly how many fills were never recorded
    fills = int(s["count"].sum())
    span_ids = int(s.trade_id.iloc[-1] - s.trade_id.iloc[0] + s["count"].iloc[0])
    missed = s.trade_id.diff() - s["count"]
    same = s.run.eq(s.run.shift())
    b = books("hl")
    b = b[b.kind == "exact"]
    return {
        "runs": len(runs), "from": runs.run_start.iloc[0][:16], "to": runs.run_start.iloc[-1][:16],
        "hours": span / 3600, "hours_missing": hole.sum() / 3600, "pct_missing": 100 * hole.sum() / span,
        "median_hole_s": hole.median(), "holes_over_5min": int((hole > 300).sum()),
        "okx_swap_rows": len(s), "okx_swap_fills_missing_pct": 100 * (1 - fills / span_ids),
        "okx_swap_fills_missing_inside_runs": int(missed[same].sum()),
        "okx_trades_over_3s_late": int((o.recv_ms - o.ts > 3000).sum()),
        "runs_with_late_okx_trades": int(o[o.recv_ms - o.ts > 3000].run.nunique()),
        "hl_trades": len(h), "hl_book_snapshots": len(b),
        "btc_liquidations": len(liq), "btc_liquidations_late_pct": 100 * liq.late.mean(),
    }
