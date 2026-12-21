#!/usr/bin/env python3
"""Records public Bitcoin market data from OKX and Hyperliquid, plus a
Hyperliquid big-wallet tracker, for a few minutes per run.

Run by .github/workflows/record.yml every 5 minutes. Everything uses public,
keyless endpoints. See README.md for the folder layout and every field.

Usage: python recorder.py --seconds 285 --out OUT_DIR --state state/wallets.json
"""
import argparse
import asyncio
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import random
import sys
import time
import traceback
import urllib.error
import urllib.request

import websockets

END = dt.datetime(2027, 1, 1, 18, 0, tzinfo=dt.timezone.utc)  # 14 days from 2026-12-18

OKX = "https://www.okx.com"
OKX_WS = "wss://ws.okx.com:8443/ws/v5/public"
HL = "https://api.hyperliquid.xyz/info"
HL_WS = "wss://api.hyperliquid.xyz/ws"
HL_LEADERBOARD = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
HLP_VAULT = "0xdfc24b077bc1425ad1dea75bcb6f8158e10df303"

SWAP = "BTC-USDT-SWAP"
SPOT = "BTC-USDT"

# Wallet tracker limits (keep inside Hyperliquid's 1200 weight/minute per IP
# and the repo size).
CAP_LEADERBOARD = 150     # top wallets by 30-day PnL (with size filter)
CAP_TRANSFER = 100        # wallets found by following transfers out of tracked wallets
CAP_BIG_TRADE = 40        # wallets seen on very large BTC trades
MAX_HOPS = 2              # leaderboard wallet = hop 0, its transfer target = hop 1, next = hop 2
MIN_TRANSFER_USD = 10_000
BIG_TRADE_USD = 500_000
MIN_ACCOUNT_USD = 100_000
FILLS_LEDGER_PER_RUN = 12  # wallets whose fills + ledger are refreshed per run (rotating)
MAX_PAGES = 3              # pages per wallet per endpoint per visit
BIG_TRADE_TTL_S = 86400    # big-trade wallets are watched for a day
HL_WEIGHT_PER_MIN = 900    # stay under Hyperliquid's 1200/min per IP
LEADERBOARD_EVERY_S = 3600
OPTIONS_EVERY_S = 3600

ERRORS = []


def now_ms():
    return int(time.time() * 1000)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def err(where, e):
    msg = f"{type(e).__name__}: {e}"
    ERRORS.append({"t": now_ms(), "where": where, "error": msg[:500]})
    log("ERROR", where, msg[:300])


# ---------------------------------------------------------------- storage

class Sink:
    """Buffers rows per dataset and writes one gzip file per dataset per run:
    OUT/data/<exchange>/<dataset>/<YYYY-MM-DD>/<HHMM>.<ext>.gz"""

    def __init__(self, out_dir, run_start):
        self.out = out_dir
        self.day = run_start.strftime("%Y-%m-%d")
        self.hhmm = run_start.strftime("%H%M")
        self.jsonl = {}   # (ex, ds) -> [str]
        self.csv = {}     # (ex, ds) -> (header, [rows])

    def rec(self, ex, ds, obj):
        self.jsonl.setdefault((ex, ds), []).append(json.dumps(obj, separators=(",", ":")))

    def row(self, ex, ds, header, row):
        self.csv.setdefault((ex, ds), (header, []))[1].append(row)

    def path(self, ex, ds, ext):
        d = os.path.join(self.out, "data", ex, ds, self.day)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f"{self.hhmm}.{ext}.gz")

    def flush(self):
        counts = {}
        for (ex, ds), lines in self.jsonl.items():
            with gzip.open(self.path(ex, ds, "jsonl"), "wt", compresslevel=9) as f:
                f.write("\n".join(lines) + "\n")
            counts[f"{ex}/{ds}"] = len(lines)
        for (ex, ds), (header, rows) in self.csv.items():
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)
            with gzip.open(self.path(ex, ds, "csv"), "wt", compresslevel=9) as f:
                f.write(buf.getvalue())
            counts[f"{ex}/{ds}"] = len(rows)
        return counts


# ---------------------------------------------------------------- http

def _http(url, body=None, timeout=20):
    data = None
    headers = {"User-Agent": "btc-orderbook-recorder/1.0", "Accept-Encoding": "gzip"}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw)


async def fetch(url, body=None, timeout=20, tries=3):
    last = None
    for i in range(tries):
        try:
            return await asyncio.to_thread(_http, url, body, timeout)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:
                await asyncio.sleep(3 + 3 * i)
                continue
            if e.code < 500:
                break
        except Exception as e:  # network errors, timeouts, bad json
            last = e
        await asyncio.sleep(1 + i + random.random())
    raise last


async def okx(path, tries=3):
    d = await fetch(OKX + path, tries=tries)
    if str(d.get("code")) != "0":
        raise RuntimeError(f"okx code={d.get('code')} msg={d.get('msg')}")
    return d["data"]


class Bucket:
    """Token bucket shared by every Hyperliquid REST call."""

    def __init__(self, per_min, cap=240):
        self.rate = per_min / 60.0
        self.cap = cap
        self.tokens = cap
        self.ts = time.monotonic()
        self.lock = asyncio.Lock()

    def refill(self):
        n = time.monotonic()
        self.tokens = min(self.cap, self.tokens + (n - self.ts) * self.rate)
        self.ts = n

    async def take(self, w, urgent=False):
        """Waits until `w` can be spent. Urgent calls (the minute snapshots) go
        straight through and leave the balance negative, so the wallet calls
        queued behind them wait longer instead and the total stays in budget."""
        if urgent:
            self.refill()
            self.tokens -= w
            return
        async with self.lock:
            while True:
                self.refill()
                if self.tokens >= w:
                    self.tokens -= w
                    return
                await asyncio.sleep((w - self.tokens) / self.rate)


HL_BUCKET = None
LIGHT = {"l2Book", "clearinghouseState", "spotClearinghouseState", "orderStatus"}


async def hl(body, timeout=20, urgent=False, tries=3):
    global HL_BUCKET
    if HL_BUCKET is None:
        HL_BUCKET = Bucket(HL_WEIGHT_PER_MIN)
    await HL_BUCKET.take(2 if body.get("type") in LIGHT else 20, urgent)
    r = await fetch(HL, body, timeout=timeout, tries=tries)
    if isinstance(r, list) and len(r) >= 20:  # list responses cost extra per item
        await HL_BUCKET.take(min(len(r) // 20, 200), urgent)
    return r


async def stamped(coro):
    """(receive time in ms, result): `t` in the files is when the request was
    sent, `recv` is when the answer was in hand and could be acted on."""
    r = await coro
    return now_ms(), r


# ---------------------------------------------------------------- OKX REST

def okx_book(d):
    b = d[0]
    # level = [price, size, order_count]. /books returns [px, sz, 0(deprecated), count],
    # /books-full returns [px, sz, count]; the count is always the last field.
    lv = lambda side: [[x[0], x[1], x[-1]] for x in side]
    return {"ts": b["ts"], "bids": lv(b["bids"]), "asks": lv(b["asks"])}


async def okx_minute(sink, minute_ts):
    t = now_ms()
    jobs = {
        "book_swap": f"/api/v5/market/books?instId={SWAP}&sz=400",
        "book_spot": f"/api/v5/market/books?instId={SPOT}&sz=400",
        "ticker_swap": f"/api/v5/market/ticker?instId={SWAP}",
        "ticker_spot": f"/api/v5/market/ticker?instId={SPOT}",
        "mark_price": f"/api/v5/public/mark-price?instType=SWAP&instId={SWAP}",
        "index_ticker": "/api/v5/market/index-tickers?instId=BTC-USDT",
        "funding_rate": f"/api/v5/public/funding-rate?instId={SWAP}",
        "open_interest": f"/api/v5/public/open-interest?instType=SWAP&instId={SWAP}",
        "price_limit": f"/api/v5/public/price-limit?instId={SWAP}",
        "candles_1m": f"/api/v5/market/candles?instId={SWAP}&bar=1m&limit=3",
        "mark_candles_1m": f"/api/v5/market/mark-price-candles?instId={SWAP}&bar=1m&limit=3",
        "index_candles_1m": "/api/v5/market/index-candles?instId=BTC-USDT&bar=1m&limit=3",
    }
    names = list(jobs)
    res = await asyncio.gather(*(stamped(okx(jobs[n], tries=2)) for n in names), return_exceptions=True)
    for n, r in zip(names, res):
        if isinstance(r, Exception):
            err(f"okx/{n}", r)
            continue
        recv, r = r
        if n.startswith("book_"):
            sink.rec("okx", "orderbook", {"t": t, "recv": recv, "minute": minute_ts, "inst": SWAP if n == "book_swap" else SPOT, **okx_book(r)})
        else:
            sink.rec("okx", "market", {"t": t, "recv": recv, "minute": minute_ts, "src": n, "data": r})


async def okx_per_run(sink, state):
    t = now_ms()
    # deep book once per run
    try:
        d = await okx(f"/api/v5/market/books-full?instId={SWAP}&sz=5000")
        sink.rec("okx", "orderbook_full", {"t": t, "inst": SWAP, **okx_book(d)})
    except Exception as e:
        err("okx/books-full", e)

    stats = {
        # rubik = OKX trading statistics (aggregated across all OKX users)
        "long_short_account_ratio": "/api/v5/rubik/stat/contracts/long-short-account-ratio?ccy=BTC&period=5m",
        "taker_volume_all_contracts": "/api/v5/rubik/stat/taker-volume?ccy=BTC&instType=CONTRACTS&period=5m",
        "taker_volume_spot": "/api/v5/rubik/stat/taker-volume?ccy=BTC&instType=SPOT&period=5m",
        "oi_volume_all_contracts": "/api/v5/rubik/stat/contracts/open-interest-volume?ccy=BTC&period=5m",
        "top_trader_account_ratio": f"/api/v5/rubik/stat/contracts/long-short-account-ratio-contract-top-trader?instId={SWAP}&period=5m",
        "top_trader_position_ratio": f"/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader?instId={SWAP}&period=5m",
        "contract_account_ratio": f"/api/v5/rubik/stat/contracts/long-short-account-ratio-contract?instId={SWAP}&period=5m",
        "contract_taker_volume": f"/api/v5/rubik/stat/taker-volume-contract?instId={SWAP}&period=5m",
        "contract_oi_history": f"/api/v5/rubik/stat/contracts/open-interest-history?instId={SWAP}&period=5m",
        "margin_loan_ratio": "/api/v5/rubik/stat/margin/loan-ratio?ccy=BTC&period=5m",
        "options_oi_volume": "/api/v5/rubik/stat/option/open-interest-volume?ccy=BTC&period=8H",
        "options_put_call_ratio": "/api/v5/rubik/stat/option/open-interest-volume-ratio?ccy=BTC&period=8H",
        "options_taker_flow": "/api/v5/rubik/stat/option/taker-block-volume?ccy=BTC&period=8H",
        "candles_5m": f"/api/v5/market/candles?instId={SWAP}&bar=5m&limit=3",
        "candles_15m": f"/api/v5/market/candles?instId={SWAP}&bar=15m&limit=3",
        "candles_1h": f"/api/v5/market/candles?instId={SWAP}&bar=1H&limit=3",
        "candles_4h": f"/api/v5/market/candles?instId={SWAP}&bar=4H&limit=3",
        "candles_1d": f"/api/v5/market/candles?instId={SWAP}&bar=1D&limit=3",
        "funding_rate_history": f"/api/v5/public/funding-rate-history?instId={SWAP}&limit=3",
        "liquidations_rest": "/api/v5/public/liquidation-orders?instType=SWAP&instFamily=BTC-USDT&state=filled&limit=100",
        "insurance_fund": "/api/v5/public/insurance-fund?instType=SWAP&instFamily=BTC-USDT&limit=1",
    }
    for n, p in stats.items():  # rubik is rate limited (5 req / 2 s), go sequentially
        try:
            sink.rec("okx", "stats", {"t": now_ms(), "src": n, "data": await okx(p)})
        except Exception as e:
            err(f"okx/{n}", e)
        await asyncio.sleep(0.45)

    if time.time() - state.get("okx_options_last", 0) >= OPTIONS_EVERY_S:
        try:
            d = await okx("/api/v5/public/opt-summary?instFamily=BTC-USD")
            sink.rec("okx", "options_summary", {"t": now_ms(), "data": d})
            state["okx_options_last"] = time.time()
        except Exception as e:
            err("okx/opt-summary", e)


# ---------------------------------------------------------------- Hyperliquid REST

def hl_book(d):
    lv = lambda side: [[x["px"], x["sz"], x["n"]] for x in side]
    return {"time": d["time"], "bids": lv(d["levels"][0]), "asks": lv(d["levels"][1])}


async def hl_minute(sink, minute_ts):
    t = now_ms()
    books = {"exact": {"type": "l2Book", "coin": "BTC"},
             "sig4": {"type": "l2Book", "coin": "BTC", "nSigFigs": 4},
             "sig3": {"type": "l2Book", "coin": "BTC", "nSigFigs": 3},
             "sig2": {"type": "l2Book", "coin": "BTC", "nSigFigs": 2}}
    names = list(books)
    res = await asyncio.gather(*(stamped(hl(books[n], urgent=True, tries=2)) for n in names), return_exceptions=True)
    for n, r in zip(names, res):
        if isinstance(r, Exception):
            err(f"hl/l2Book/{n}", r)
        else:
            recv, r = r
            sink.rec("hyperliquid", "orderbook", {"t": t, "recv": recv, "minute": minute_ts, "agg": n, **hl_book(r)})
    try:
        recv, (meta, ctxs) = await stamped(hl({"type": "metaAndAssetCtxs"}, urgent=True, tries=2))
        names = [u["name"] for u in meta["universe"]]
        btc = ctxs[names.index("BTC")]
        sink.rec("hyperliquid", "market", {"t": t, "recv": recv, "minute": minute_ts, "src": "btc_asset_ctx", "data": btc})
    except Exception as e:
        err("hl/metaAndAssetCtxs", e)
    try:
        recv, c = await stamped(hl({"type": "candleSnapshot", "req": {"coin": "BTC", "interval": "1m",
                                                                       "startTime": t - 180_000, "endTime": t}},
                                   urgent=True, tries=2))
        sink.rec("hyperliquid", "market", {"t": t, "recv": recv, "minute": minute_ts, "src": "candles_1m", "data": c})
    except Exception as e:
        err("hl/candles_1m", e)


async def hl_per_run(sink):
    t = now_ms()
    try:
        sink.rec("hyperliquid", "all_assets", {"t": t, "data": await hl({"type": "metaAndAssetCtxs"})})
    except Exception as e:
        err("hl/all_assets", e)
    reqs = {
        "predicted_fundings": {"type": "predictedFundings"},
        "funding_history": {"type": "fundingHistory", "coin": "BTC", "startTime": t - 3 * 3600_000},
        "perps_at_oi_cap": {"type": "perpsAtOpenInterestCap"},
    }
    for iv, back in (("5m", 15 * 60_000), ("15m", 45 * 60_000), ("1h", 3 * 3600_000),
                     ("4h", 12 * 3600_000), ("1d", 3 * 86400_000)):
        reqs[f"candles_{iv}"] = {"type": "candleSnapshot", "req": {"coin": "BTC", "interval": iv,
                                                                     "startTime": t - back, "endTime": t}}
    for n, body in reqs.items():
        try:
            sink.rec("hyperliquid", "stats", {"t": now_ms(), "src": n, "data": await hl(body)})
        except Exception as e:
            err(f"hl/{n}", e)


# ---------------------------------------------------------------- websockets

TRADE_HDR_OKX = ["recv_ms", "ts", "inst", "px", "sz", "side", "count", "trade_id"]
TRADE_HDR_HL = ["recv_ms", "time", "px", "sz", "side", "tid", "buyer", "seller", "hash"]


async def okx_ws(sink, stop):
    subs = [{"channel": "trades", "instId": SWAP}, {"channel": "trades", "instId": SPOT},
            {"channel": "liquidation-orders", "instType": "SWAP"}]
    while not stop.is_set():
        try:
            async with websockets.connect(OKX_WS, ping_interval=20, max_size=2**23) as ws:
                await ws.send(json.dumps({"op": "subscribe", "args": subs}))
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=25)
                    except asyncio.TimeoutError:
                        await ws.send("ping")
                        continue
                    if raw == "pong":
                        continue
                    m = json.loads(raw)
                    if "event" in m:
                        if m["event"] == "error":
                            err("okx/ws", RuntimeError(str(m)))
                        continue
                    ch = m.get("arg", {}).get("channel")
                    r = now_ms()
                    if ch == "trades":
                        for x in m.get("data", []):
                            sink.row("okx", "trades", TRADE_HDR_OKX,
                                     [r, x["ts"], x["instId"], x["px"], x["sz"], x["side"], x.get("count", ""), x["tradeId"]])
                    elif ch == "liquidation-orders":
                        for x in m.get("data", []):
                            sink.rec("okx", "liquidations", {"recv_ms": r, **x})
        except asyncio.CancelledError:
            raise
        except Exception as e:
            err("okx/ws", e)
            await asyncio.sleep(2)


HL_CATCHUP_MS = 10 * 60_000


def hl_resume(state, start_ms):
    """(since_ms, seen): where the trade stream should pick up. Hyperliquid opens
    each connection with its last ~30 trades, which reach back into the hole
    since the previous run, so keep everything after the last trade on file."""
    last = state.get("hl_last_trade") or {}
    if last.get("time", 0) >= start_ms - HL_CATCHUP_MS:
        return last["time"], set(last.get("tids", []))
    return start_ms, set()


def hl_mark(state, time_ms, tid):
    """Remember the newest trade on file, with every trade id at that time."""
    last = state.get("hl_last_trade") or {"time": 0, "tids": []}
    if time_ms > last["time"]:
        state["hl_last_trade"] = {"time": time_ms, "tids": [tid]}
    elif time_ms == last["time"]:
        last["tids"].append(tid)


async def hl_ws(sink, stop, big_traders, state, start_ms):
    since_ms, seen = hl_resume(state, start_ms)
    while not stop.is_set():
        try:
            async with websockets.connect(HL_WS, ping_interval=20, max_size=2**23) as ws:
                await ws.send(json.dumps({"method": "subscribe", "subscription": {"type": "trades", "coin": "BTC"}}))
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30)
                    except asyncio.TimeoutError:
                        await ws.send(json.dumps({"method": "ping"}))
                        continue
                    m = json.loads(raw)
                    if m.get("channel") != "trades":
                        continue
                    r = now_ms()
                    for x in m.get("data", []):
                        # each (re)connect starts with a snapshot of recent trades:
                        # drop anything already on file or already seen
                        if x["time"] < since_ms or x["tid"] in seen:
                            continue
                        seen.add(x["tid"])
                        hl_mark(state, x["time"], x["tid"])
                        users = x.get("users") or ["", ""]
                        # users = [buyer, seller] per Hyperliquid docs
                        sink.row("hyperliquid", "trades", TRADE_HDR_HL,
                                 [r, x["time"], x["px"], x["sz"], x["side"], x["tid"], users[0], users[1], x.get("hash", "")])
                        try:
                            if float(x["px"]) * float(x["sz"]) >= BIG_TRADE_USD:
                                for u in users:
                                    if u:
                                        big_traders[u.lower()] = big_traders.get(u.lower(), 0) + float(x["px"]) * float(x["sz"])
                        except ValueError:
                            pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            err("hl/ws", e)
            await asyncio.sleep(2)


# ---------------------------------------------------------------- wallet tracker

CAPS = {"leaderboard": CAP_LEADERBOARD, "transfer": CAP_TRANSFER, "big_trade": CAP_BIG_TRADE, "vault": 10}


def is_system_address(a):
    """Hyperliquid bridge/system addresses (0x2000...0000, 0x2000...00XX,
    0x2222...2222) are not wallets and must not be followed."""
    body = a.lower()[2:]
    return body.count("0") >= 30 or len(set(body)) == 1


def active_in(state, source):
    return [(k, w) for k, w in state.get("wallets", {}).items() if w["source"] == source and w.get("active", True)]


def eviction_order(source, group):
    """Which wallets of a full group go first: for `transfer`, only those that
    have gone empty, oldest first; for `big_trade`, the oldest. `leaderboard`
    is managed hourly and `vault` never evicts."""
    if source == "transfer":
        group = [x for x in group if (x[1].get("last_account_value") or 0) < 1000]
    elif source != "big_trade":
        return []
    return sorted(group, key=lambda x: x[1]["first_seen"])


def wallet_add(state, addr, source, hop, parent=None, note=None):
    """Start (or resume) tracking a wallet, never going over the group's cap.
    Returns True only for a wallet that was not known before."""
    addr = addr.lower()
    W = state.setdefault("wallets", {})
    old = W.get(addr)
    if is_system_address(addr) or (old and old.get("active", True)):
        return False
    act = active_in(state, source)
    if len(act) >= CAPS.get(source, 0):
        out = eviction_order(source, act)
        if not out:
            return False
        out[0][1]["active"] = False
    if old:  # paused earlier: resume it under the reason it is wanted for now
        if old["source"] != source:
            old.update(source=source, hop=hop, parent=parent, note=note)
        old.update(active=True, first_seen=now_ms())
        return False
    W[addr] = {"source": source, "hop": hop, "parent": parent, "note": note,
               "first_seen": now_ms(), "active": True}
    return True


def enforce_caps(state):
    """Pause whatever is over a group's cap: empty wallets first, then those
    with the smallest accounts. Nothing is deleted, so cursors are kept."""
    for source in ("transfer", "big_trade"):
        act = active_in(state, source)
        extra = len(act) - CAPS[source]
        if extra > 0:
            act.sort(key=lambda x: x[1].get("last_account_value") or 0)
            for _, w in act[:extra]:
                w["active"] = False
            log(f"paused {extra} {source} wallets over the cap of {CAPS[source]}")


def pick_leaderboard(rows):
    """'Big and making money' = account value >= MIN_ACCOUNT_USD and positive
    30-day PnL; ranked by 30-day PnL, best first."""
    out = []
    for r in rows:
        try:
            addr = r["ethAddress"].lower()
            av = float(r.get("accountValue") or 0)
            perf = dict(r.get("windowPerformances") or [])
            pnl = float((perf.get("month") or {}).get("pnl") or 0)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if av >= MIN_ACCOUNT_USD and pnl > 0:
            out.append((pnl, addr, r))
    out.sort(key=lambda x: -x[0])
    return out


def _av(r):
    try:
        return float(r.get("accountValue") or 0)
    except (TypeError, ValueError):
        return 0.0


async def leaderboard(sink, state):
    if time.time() - state.get("leaderboard_last", 0) < LEADERBOARD_EVERY_S:
        return
    try:
        d = await fetch(HL_LEADERBOARD, timeout=90, tries=2)
    except Exception as e:
        err("hl/leaderboard", e)
        return
    rows = [r for r in d.get("leaderboardRows", []) if isinstance(r, dict) and r.get("ethAddress")]
    best = pick_leaderboard(rows)
    by_value = sorted(rows, key=lambda r: -_av(r))[:1000]
    keep = {r["ethAddress"].lower(): r for r in [x[2] for x in best[:1000]] + by_value}
    sink.rec("hyperliquid", "leaderboard", {"t": now_ms(), "total_rows": len(rows), "rows": list(keep.values())})
    state["leaderboard_last"] = time.time()
    top = [x[1] for x in best[:CAP_LEADERBOARD]]
    topset = set(top)
    W = state.setdefault("wallets", {})
    for a, w in W.items():  # wallets that fell out of the top are paused, not deleted
        if w["source"] == "leaderboard":
            w["active"] = a in topset
    for i, a in enumerate(top):
        if a in W and W[a].get("active", True):
            if W[a]["source"] == "leaderboard":
                W[a]["note"] = f"rank {i + 1} by 30d pnl"
        else:  # new, or paused under another reason (e.g. a big trade a day ago)
            wallet_add(state, a, "leaderboard", 0, note=f"rank {i + 1} by 30d pnl")


async def hlp_children(state):
    """The HLP parent vault holds no positions itself; its child vaults trade."""
    if state.get("hlp_children_done"):
        return
    try:
        d = await hl({"type": "vaultDetails", "vaultAddress": HLP_VAULT})
        kids = (d.get("relationship") or {}).get("data", {}).get("childAddresses", [])
        for k in kids:
            wallet_add(state, k, "vault", 0, note="HLP child vault")
        state["hlp_children_done"] = bool(kids)
    except Exception as e:
        err("hl/vaultDetails", e)


class _Skip(Exception):
    pass


def outgoing_transfer(delta, wallet):
    """Returns (destination, usd) if this ledger entry moved value OUT of
    `wallet` to another Hyperliquid address, else None. `withdraw` (to
    Arbitrum), `deposit`, `accountClassTransfer` and vault moves have no
    `destination` and are not followed."""
    dest = delta.get("destination")
    if not dest:
        return None
    src = (delta.get("user") or wallet).lower()
    dest = dest.lower()
    if src != wallet or dest == wallet or is_system_address(dest):
        return None
    usd = None
    for k in ("usdcValue", "usdc", "usd"):
        if delta.get(k) not in (None, ""):
            try:
                usd = abs(float(delta[k]))
                break
            except ValueError:
                pass
    if usd is None and str(delta.get("token", "")).upper().startswith("USDC"):
        try:
            usd = abs(float(delta.get("amount", 0)))
        except ValueError:
            pass
    return dest, usd


def row_key(r):
    return hashlib.sha1(json.dumps(r, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


async def paged(w, name, body_fn, page_size, default_start):
    """Fetch rows newer than the wallet's cursor, oldest first, several pages.
    Cursor = latest timestamp seen; rows at exactly that timestamp that were
    already stored are remembered by key so nothing is skipped or repeated."""
    cur = w.get(f"{name}_cursor") or default_start
    edge = set(w.get(f"{name}_edge") or [])
    out = []
    for _ in range(MAX_PAGES):
        page = await hl(body_fn(cur))
        if not isinstance(page, list):
            break
        new = [r for r in page if not (r.get("time") == cur and row_key(r) in edge)]
        out.extend(new)
        if page:
            mx = max(r["time"] for r in page)
            edge = {row_key(r) for r in page if r["time"] == mx} | (edge if mx == cur else set())
            cur = mx
        if len(page) < page_size or not new:
            break
    w[f"{name}_cursor"] = cur
    w[f"{name}_edge"] = sorted(edge)
    w[f"{name}_lag_ms"] = now_ms() - cur if out else 0
    return out


async def wallets(sink, state, deadline):
    W = state.setdefault("wallets", {})
    wallet_add(state, HLP_VAULT, "vault", 0, note="HLP parent vault")
    await hlp_children(state)
    enforce_caps(state)
    lb = asyncio.create_task(guarded("leaderboard", leaderboard(sink, state)))
    t0 = now_ms()

    # 1) positions + margin for every active wallet, every run; start at a random
    #    point so that a deadline cut doesn't always hit the same wallets
    active = sorted(a for a, w in W.items() if w.get("active", True))
    if active:
        k = random.randrange(len(active))
        active = active[k:] + active[:k]
    for a in active:
        if time.time() > deadline:
            err("wallets", RuntimeError("positions loop cut off at deadline"))
            break
        try:
            s = await hl({"type": "clearinghouseState", "user": a})
            sink.rec("hyperliquid", "wallet_positions", {"t": now_ms(), "wallet": a, "source": W[a]["source"], "data": s})
            W[a]["last_account_value"] = float(s.get("marginSummary", {}).get("accountValue") or 0)
        except Exception as e:
            err(f"hl/clearinghouseState/{a}", e)
    await lb

    # 2) fills, funding payments, transfers and spot balances for a rotating slice
    active = sorted(a for a, w in W.items() if w.get("active", True))
    cur = state.get("rotation", 0) % max(len(active), 1)
    batch = [active[(cur + i) % len(active)] for i in range(min(FILLS_LEDGER_PER_RUN, len(active)))] if active else []
    for i, a in enumerate(batch):
        if time.time() > deadline:
            err("wallets", RuntimeError("rotation cut off at deadline"))
            break
        # moved on one wallet at a time, so a cut-off wallet is first next run
        state["rotation"] = (cur + i + 1) % len(active)
        w = W[a]
        try:
            fills = await paged(w, "fills", lambda st: {"type": "userFillsByTime", "user": a, "startTime": st,
                                                        "aggregateByTime": False}, 2000, t0 - 7 * 86400_000)
            for f in fills:
                sink.rec("hyperliquid", "wallet_fills", {"wallet": a, **f})
        except Exception as e:
            err(f"hl/userFillsByTime/{a}", e)

        if w["source"] != "vault":  # vault ledgers are thousands of depositor entries
            try:
                led = await paged(w, "ledger", lambda st: {"type": "userNonFundingLedgerUpdates", "user": a,
                                                           "startTime": st}, 2000, t0 - 30 * 86400_000)
                for x in led:
                    sink.rec("hyperliquid", "wallet_ledger", {"wallet": a, **x})
                    o = outgoing_transfer(x.get("delta") or {}, a)
                    if not o or o[1] is None or o[1] < MIN_TRANSFER_USD:
                        continue
                    dest, usd = o
                    added = False
                    if w.get("hop", 0) < MAX_HOPS:
                        added = wallet_add(state, dest, "transfer", w.get("hop", 0) + 1, parent=a,
                                           note=f"{x['delta'].get('type')} ${usd:,.0f}")
                    sink.rec("hyperliquid", "wallet_flows", {"t": x.get("time"), "from": a, "to": dest, "usd": usd,
                                                             "type": x["delta"].get("type"), "hash": x.get("hash"),
                                                             "from_hop": w.get("hop", 0), "newly_tracked": added})
            except Exception as e:
                err(f"hl/userNonFundingLedgerUpdates/{a}", e)

        try:
            fund = await paged(w, "funding", lambda st: {"type": "userFunding", "user": a, "startTime": st},
                               500, t0 - 7 * 86400_000)
            for x in fund:
                sink.rec("hyperliquid", "wallet_funding", {"wallet": a, **x})
        except Exception as e:
            err(f"hl/userFunding/{a}", e)
        try:
            sp = await hl({"type": "spotClearinghouseState", "user": a})
            sink.rec("hyperliquid", "wallet_spot", {"t": now_ms(), "wallet": a, "data": sp})
        except Exception as e:
            err(f"hl/spotClearinghouseState/{a}", e)


def add_big_traders(state, big_traders):
    W = state.get("wallets", {})
    for a, w in W.items():
        if w["source"] == "big_trade" and w.get("active", True) and now_ms() - w["first_seen"] > BIG_TRADE_TTL_S * 1000:
            w["active"] = False
    for a, usd in sorted(big_traders.items(), key=lambda x: -x[1])[:10]:
        wallet_add(state, a, "big_trade", 0, note=f"${usd:,.0f} in BTC trades >= ${BIG_TRADE_USD:,}")


# ---------------------------------------------------------------- main

async def guarded(name, coro):
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception as e:
        err(name, e)
        traceback.print_exc()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=285)
    ap.add_argument("--out", default="out")
    ap.add_argument("--state", default="state/wallets.json")
    ap.add_argument("--no-wallets", action="store_true")
    args = ap.parse_args()

    start = dt.datetime.now(dt.timezone.utc)
    if start >= END:
        log("past end date", END.isoformat(), "- nothing to do")
        return 0
    deadline = time.time() + args.seconds

    state = {}
    if os.path.exists(args.state):
        with open(args.state) as f:  # a broken state file must fail the run, not be overwritten
            state = json.load(f)

    sink = Sink(args.out, start)
    stop = asyncio.Event()
    big_traders = {}

    streams = [asyncio.create_task(okx_ws(sink, stop)), asyncio.create_task(hl_ws(sink, stop, big_traders, state, int(start.timestamp() * 1000)))]
    once = [asyncio.create_task(guarded("okx_per_run", okx_per_run(sink, state))),
            asyncio.create_task(guarded("hl_per_run", hl_per_run(sink)))]
    if not args.no_wallets:
        once.append(asyncio.create_task(guarded("wallets", wallets(sink, state, deadline - 10))))

    # one snapshot now, then one at the top of every minute until the deadline
    # (each runs as its own task, so a slow answer can't make the next one late)
    minutes = 0
    nxt = time.time()
    while nxt < deadline:
        await asyncio.sleep(max(0, nxt - time.time()))
        m = int(time.time() // 60 * 60_000)
        once += [asyncio.create_task(guarded("okx_minute", okx_minute(sink, m))),
                 asyncio.create_task(guarded("hl_minute", hl_minute(sink, m)))]
        minutes += 1
        nxt = (time.time() // 60 + 1) * 60 + 1

    await asyncio.sleep(max(0, deadline - time.time()))
    stop.set()
    for t in streams:
        t.cancel()
    done, pending = await asyncio.wait(once, timeout=30)
    for t in pending:
        t.cancel()
        err("timeout", RuntimeError("task still running 30 s after the deadline, cut off"))
    await asyncio.gather(*streams, *pending, return_exceptions=True)

    add_big_traders(state, big_traders)
    counts = sink.flush()
    W = state.get("wallets", {})
    state["updated"] = dt.datetime.now(dt.timezone.utc).isoformat()
    state["tracked_active"] = sum(1 for w in W.values() if w.get("active", True))
    state_out = os.path.join(args.out, "state", "wallets.json")
    os.makedirs(os.path.dirname(state_out), exist_ok=True)
    with open(state_out, "w") as f:
        json.dump(state, f, indent=0, sort_keys=True)

    meta = {"run_start": start.isoformat(), "seconds": args.seconds, "minute_snapshots": minutes,
            "rows": counts, "errors": ERRORS[:200], "error_count": len(ERRORS),
            "wallets_active": state["tracked_active"], "wallets_total": len(W)}
    sink.rec("_meta", "runs", meta)
    sink.jsonl = {k: v for k, v in sink.jsonl.items() if k == ("_meta", "runs")}
    sink.csv = {}
    sink.flush()
    log("done", json.dumps({k: meta[k] for k in ("minute_snapshots", "error_count", "wallets_active")}))
    log("rows", json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
