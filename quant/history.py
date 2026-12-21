"""Public, keyless price and funding history, used to test ideas on far more
data than the recorder has collected.

- OKX BTC-USDT-SWAP candles: 1m and 1H for years back, 1s for about three
  months.
- Hyperliquid hourly BTC funding.

Results are cached on disk, so each range is downloaded once. Candle times are
the exchange's bar OPEN times; a bar's close is only known one bar later, and
`features.py` and `backtest.py` treat it that way.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .paths import cache_path

OKX = "https://www.okx.com/api/v5/market/history-candles"
HL = "https://api.hyperliquid.xyz/info"
BAR_MS = {"1s": 1000, "1m": 60_000, "1H": 3_600_000}
PAGE = 300
COLS = ["ts", "open", "high", "low", "close", "contracts", "btc", "usd"]


class _Rate:
    """Spaces calls out across threads (OKX allows 20 requests per 2 s)."""

    def __init__(self, per_s):
        self.gap = 1.0 / per_s
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            t = max(self.next, time.monotonic())
            self.next = t + self.gap
        time.sleep(max(0.0, t - time.monotonic()))


_okx_rate = _Rate(8)


def _get(url, body=None, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                         headers={"User-Agent": "btc-research/1.0", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429:
                raise
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def _okx_page(inst, bar, end_ms):
    """Up to PAGE candles strictly before end_ms."""
    for i in range(6):
        _okx_rate.wait()
        d = _get(f"{OKX}?instId={inst}&bar={bar}&limit={PAGE}&after={end_ms}")
        if d.get("code") == "0":
            return [r[:8] for r in d["data"] if r[8] == "1"]
        if d.get("code") != "50011":  # 50011 = too many requests
            break
        time.sleep(1 + i)
    raise RuntimeError(f"okx candles: {d.get('code')} {d.get('msg')}")


def okx_candles(start_ms, end_ms, bar="1m", inst="BTC-USDT-SWAP"):
    """Confirmed candles with start_ms <= ts < end_ms, one row per bar, sorted.
    Missing bars are NOT filled; check with `missing_bars`."""
    step = BAR_MS[bar]
    start_ms, end_ms = start_ms // step * step, end_ms // step * step
    f = cache_path(f"okx_{inst}_{bar}_{start_ms}_{end_ms}.pkl")
    if os.path.exists(f):
        return pd.read_pickle(f)
    ends = range(end_ms, start_ms, -PAGE * step)
    with ThreadPoolExecutor(6) as ex:
        pages = list(ex.map(lambda e: _okx_page(inst, bar, e), ends))
    d = pd.DataFrame([r for p in pages for r in p], columns=COLS).astype(float)
    d["ts"] = d["ts"].astype(np.int64)
    d = d[(d.ts >= start_ms) & (d.ts < end_ms)].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    d.to_pickle(f)
    return d


def missing_bars(d, bar="1m"):
    """How many bars are absent between the first and last row."""
    return int((d.ts.iloc[-1] - d.ts.iloc[0]) // BAR_MS[bar] + 1 - len(d))


def hl_funding(start_ms, end_ms, coin="BTC"):
    """Hourly funding rate paid by longs to shorts, as a fraction of notional."""
    f = cache_path(f"hl_funding_{coin}_{start_ms}_{end_ms}.pkl")
    if os.path.exists(f):
        return pd.read_pickle(f)
    rows, cur = [], start_ms
    while cur < end_ms:
        page = _get(HL, {"type": "fundingHistory", "coin": coin, "startTime": cur, "endTime": end_ms})
        if not page:
            break
        rows += [(int(r["time"]), float(r["fundingRate"]), float(r["premium"])) for r in page]
        cur = rows[-1][0] + 1
        time.sleep(1.1)
    d = pd.DataFrame(rows, columns=["ts", "rate", "premium"]).drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    d.to_pickle(f)
    return d
