"""Free, keyless data. Everything is cached on disk, so a normal day downloads one
new NSE file, a page of Bitcoin candles and today's news."""
import datetime as dt
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

CACHE = os.environ.get("BOTS_CACHE", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache"))
NSE = "https://nsearchives.nseindia.com/"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
START = dt.date(2017, 1, 2)
DELIVERY_FROM = dt.date(2019, 10, 1)  # NSE's file with delivery figures starts here
HEAD = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}


class Missing(Exception):
    """The server says there is no such file (a holiday, or not out yet)."""


def get(url, tries=4, wait=2.0, timeout=40):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEAD), timeout=timeout) as r:
                b = r.read()
                return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Missing(url)
            if i == tries - 1 or e.code in (401, 403, 451):
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(wait * (i + 1))


def path(name):
    os.makedirs(CACHE, exist_ok=True)
    return os.path.join(CACHE, name)


def save(obj, name):
    """Write to one side and swap in, so a run that dies can't leave half a file."""
    pd.to_pickle(obj, path(name) + ".tmp", compression="gzip")
    os.replace(path(name) + ".tmp", path(name))


def load(name):
    return pd.read_pickle(path(name), compression="gzip") if os.path.exists(path(name)) else None


# ---------------------------------------------------------------- NSE shares

COLS = ["open", "high", "low", "close", "prev", "volume", "turnover", "delivered"]


def parse_nse(raw, day, old=None):
    """One day of the exchange's file as symbol, eq, open ... delivered (rupees and shares)."""
    if not (day < DELIVERY_FROM if old is None else old):
        d = pd.read_csv(io.BytesIO(raw), skipinitialspace=True)
        d.columns = d.columns.str.strip()
        d = d.rename(columns={"SYMBOL": "symbol", "SERIES": "series", "OPEN_PRICE": "open", "HIGH_PRICE": "high", "LOW_PRICE": "low",
                              "CLOSE_PRICE": "close", "PREV_CLOSE": "prev", "TTL_TRD_QNTY": "volume", "TURNOVER_LACS": "turnover",
                              "DELIV_QTY": "delivered"})
        d["turnover"] = pd.to_numeric(d.turnover, errors="coerce") * 1e5
    else:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            d = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        d = d.rename(columns={"SYMBOL": "symbol", "SERIES": "series", "OPEN": "open", "HIGH": "high", "LOW": "low", "CLOSE": "close",
                              "PREVCLOSE": "prev", "TOTTRDQTY": "volume", "TOTTRDVAL": "turnover"})
        d["delivered"] = np.nan
    # On some holidays NSE serves the day before under the holiday's name.
    inside = pd.to_datetime(str(d["DATE1" if "DATE1" in d else "TIMESTAMP"].iloc[0]).strip(), format="mixed", dayfirst=True).date()
    if inside != day:
        raise Missing(f"file for {day} holds {inside}")
    d["symbol"], d["series"] = d.symbol.astype(str).str.strip(), d.series.astype(str).str.strip()
    d = d[d.series.isin(["EQ", "BE", "BZ"])]
    for c in COLS:
        d[c] = pd.to_numeric(d[c], errors="coerce").astype("float32")
    d = d[(d.close > 0) & (d.open > 0) & (d.turnover >= 5e5)]
    d = d.sort_values("turnover").drop_duplicates("symbol", keep="last")
    d["eq"] = d.series == "EQ"
    d["date"] = pd.Timestamp(day)
    return d[["date", "symbol", "eq"] + COLS].reset_index(drop=True)


def nse_url(day, old=False):
    if day >= DELIVERY_FROM and not old:
        return f"{NSE}products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"
    m = f"{day:%b}".upper()
    return f"{NSE}content/historical/EQUITIES/{day:%Y}/{m}/cm{day:%d}{m}{day:%Y}bhav.csv.zip"


def nse_days(today, start=START):
    """Every share on every trading day up to yesterday. Returns the table and the days that failed."""
    kept = load("nse.pkl") or {"days": {}, "none": set()}
    want = [d.date() for d in pd.bdate_range(start, today - dt.timedelta(days=1))]
    want = [d for d in want if d not in kept["days"] and d not in kept["none"]]

    def one(day):
        try:
            try:
                return day, parse_nse(get(nse_url(day)), day)
            except Missing:
                return day, None
            except ValueError:
                # On 8 Aug 2022 NSE put a spreadsheet under the usual name. The older file has the prices.
                if not DELIVERY_FROM <= day < dt.date(2024, 7, 1):
                    raise
                return day, parse_nse(get(nse_url(day, old=True)), day, old=True)
        except Exception as e:
            return day, e

    failed, gone = [], []
    with ThreadPoolExecutor(6) as ex:
        for day, d in ex.map(one, want):
            if d is None:
                # A missing file is a holiday, unless it is so recent that it may still come.
                if (today - day).days > 4:
                    gone.append(day)
                else:
                    failed.append(f"{day}: no file (holiday, or not out yet)")
            elif isinstance(d, Exception):
                failed.append(f"{day}: {d!r}"[:120])
            else:
                kept["days"][day] = d
    if any(d in kept["days"] for d in want):
        kept["none"].update(gone)      # only when NSE is answering at all, so a refusal is never taken for a holiday
    if want and kept["days"]:
        save(kept, "nse.pkl")
    if not kept["days"]:
        raise RuntimeError(f"NSE gave no prices at all, for example {failed[:2]}")
    d = pd.concat([kept["days"][k] for k in sorted(kept["days"])], ignore_index=True)
    return d, failed


def _action_factor(subject):
    """What a split or bonus does to the price: 0.5 for a 1:1 bonus, 0.1 for a 10-to-1 split."""
    s, f = subject.lower(), 1.0
    m = re.search(r"bonus[^0-9]*(\d+)\s*:\s*(\d+)", s)
    if m and "debenture" not in s and "preference" not in s and "ncrps" not in s:
        a, b = int(m[1]), int(m[2])
        f *= b / (a + b)
    if "split" in s or "sub-division" in s or "sub division" in s or "consolidation" in s:
        n = re.findall(r"r[se]\.?\s*(\d+(?:\.\d+)?)", s[s.find("from"):] if "from" in s else s)
        if len(n) >= 2 and float(n[0]) > 0:
            f *= float(n[1]) / float(n[0])
    return f


def corporate_actions(today, start=START):
    """Splits, bonuses, demergers and rights: symbol, ex-date, price factor (NaN = read it off the prices)."""
    kept = load("actions.pkl") or {}
    for y in range(start.year, today.year + 1):
        if y in kept and y < today.year - (today.month < 3):
            continue
        rows = []
        for a, b in (("01-01", "30-06"), ("01-07", "31-12")):
            raw = get(f"https://www.nseindia.com/api/corporates-corporateActions?index=equities&from_date={a}-{y}&to_date={b}-{y}")
            for r in json.loads(raw):
                sub = r.get("subject") or ""
                f = _action_factor(sub)
                if re.search(r"demerger|spin.?off|arrangement|rights", sub.lower()) and f == 1.0:
                    f = np.nan
                if f != 1.0 and r.get("exDate") not in (None, "-"):
                    rows.append((r["symbol"].strip(), pd.to_datetime(r["exDate"], format="%d-%b-%Y"), f, sub.strip()))
            time.sleep(0.5)
        kept[y] = rows
    save(kept, "actions.pkl")
    d = pd.DataFrame([r for y in sorted(kept) for r in kept[y]], columns=["symbol", "date", "factor", "subject"]).drop_duplicates()
    # A split and a bonus on the same day come as two rows (sometimes with the same words twice).
    return d.groupby(["symbol", "date"], as_index=False).agg(factor=("factor", lambda f: f.prod(min_count=1)), subject=("subject", " + ".join))


def nse_names():
    """Company names, symbol changes and the list of funds. Falls back to the last good copy."""
    try:
        n = pd.read_csv(io.BytesIO(get(NSE + "content/equities/EQUITY_L.csv")))
        n.columns = n.columns.str.strip()
        c = pd.read_csv(io.BytesIO(get(NSE + "content/equities/symbolchange.csv")), encoding="latin-1", header=0,
                        names=["name", "old", "new", "date"])
        c["date"] = pd.to_datetime(c.date.str.strip(), format="%d-%b-%Y", errors="coerce")
        e = pd.read_csv(io.BytesIO(get(NSE + "content/equities/eq_etfseclist.csv")), encoding="latin-1")
        out = {"names": dict(zip(n["SYMBOL"].str.strip(), n["NAME OF COMPANY"].str.strip())),
               "changes": c.dropna().assign(old=lambda x: x.old.str.strip(), new=lambda x: x.new.str.strip()),
               "funds": set(e["Symbol"].astype(str).str.strip())}
        save(out, "names.pkl")
        return out
    except Exception:
        kept = load("names.pkl")
        if kept is None:
            raise
        return kept


# ---------------------------------------------------------------- Bitcoin

def _okx(bar, before_ms):
    d = json.loads(get(f"https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT&bar={bar}&limit=300&after={before_ms}"))
    if d.get("code") != "0":
        raise RuntimeError(f"OKX: {d.get('code')} {d.get('msg')}")
    return [(int(r[0]), *map(float, r[1:6]), float(r[7])) for r in d["data"] if r[8] == "1"]


def btc_candles(bar, now_ms, start="2018-01-11"):
    """Finished candles, oldest first. `ts` is when the candle OPENED."""
    step = {"1Dutc": 86_400_000, "1H": 3_600_000}[bar]
    kept = load(f"btc_{bar}.pkl")
    have = -1 if kept is None or not len(kept) else int(kept.ts.iloc[-1])
    floor = max(int(pd.Timestamp(start, tz="UTC").timestamp() * 1000), have + 1)
    ends = range(now_ms // step * step + step, floor, -300 * step)

    def page(end):
        time.sleep(0.4)            # 4 at a time stays well under OKX's 10 a second
        return _okx(bar, end)

    with ThreadPoolExecutor(4) as ex:
        rows = [r for p in ex.map(page, ends) for r in p]
    d = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "turnover"])
    d = d[d.ts >= floor]
    d = (d if kept is None else pd.concat([kept, d])).drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    if rows:
        save(d, f"btc_{bar}.pkl")
    return d


def news_tone(today, seed=None, budget=240):
    """GDELT's average tone of world news that mentions Bitcoin, one number per finished UTC day.
    `seed` is the copy kept in the repository. GDELT is slow and often busy, so this gives up after
    `budget` seconds and the news bot works with what it has."""
    kept = load("tone.pkl")
    if kept is None:
        kept = seed if seed is not None else pd.Series(dtype=float)
    end, limit = today - dt.timedelta(days=1), time.monotonic() + budget
    begin = dt.date(2017, 1, 1) if not len(kept) else kept.index.max().date() - dt.timedelta(days=9)
    if len(kept) and kept.index.max().date() >= end:
        return kept, []
    q = urllib.parse.urlencode({"query": "bitcoin", "mode": "timelinetone", "format": "json",
                                "startdatetime": f"{begin:%Y%m%d}000000", "enddatetime": f"{end:%Y%m%d}235959"})
    err = "no answer"
    while time.monotonic() < limit:
        try:
            raw = json.loads(get("https://api.gdeltproject.org/api/v2/doc/doc?" + q, tries=1, timeout=60))
            s = pd.Series({pd.Timestamp(r["date"][:8]): float(r["value"]) for r in raw["timeline"][0]["data"]})
            s = s[(s.index >= pd.Timestamp(begin)) & (s.index <= pd.Timestamp(end))]
            kept = pd.concat([kept[~kept.index.isin(s.index)], s]).sort_index()
            save(kept, "tone.pkl")
            return kept, []
        except Exception as e:
            err = repr(e)[:80]
            time.sleep(15)     # GDELT asks for at most one request every 5 seconds
    return kept, [f"Bitcoin news tone: GDELT did not answer ({err})"]


# ---------------------------------------------------------------- headlines

INDIA_FEEDS = {
    "Economic Times": ["https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
                       "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
                       "https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms"],
    "Mint": ["https://www.livemint.com/rss/markets", "https://www.livemint.com/rss/companies"],
    "BusinessLine": ["https://www.thehindubusinessline.com/markets/feeder/default.rss",
                     "https://www.thehindubusinessline.com/companies/feeder/default.rss"],
    "Business Standard": ["https://www.business-standard.com/rss/markets-106.rss",
                          "https://www.business-standard.com/rss/companies-101.rss"],
}
BTC_FEEDS = {"Cointelegraph": ["https://cointelegraph.com/rss"], "Decrypt": ["https://decrypt.co/feed"],
             "Bitcoin Magazine": ["https://bitcoinmagazine.com/feed"]}


def parse_feed(raw, source):
    """Titles, links and times from an RSS file. Regular expressions on purpose: feeds are often
    not valid XML, and this way a hostile file can't make the parser fetch or expand anything."""
    import html
    out = []
    for item in re.findall(r"<item\b.*?</item>", raw.decode("utf-8", "replace"), re.S)[:200]:
        def tag(t):
            m = re.search(rf"<{t}\b[^>]*>(.*?)</{t}>", item, re.S)
            x = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m[1], flags=re.S) if m else ""
            return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(x))).strip()
        try:
            when = pd.Timestamp(tag("pubDate"))
            when = when.tz_localize(IST) if when.tzinfo is None else when
        except (ValueError, TypeError):
            continue
        if tag("title") and when is not pd.NaT:
            out.append({"source": source, "title": tag("title")[:300], "time": when.tz_convert("UTC")})
    return out


def headlines(feeds, now, hours=26):
    """Headlines of the last day or so, and notes on feeds that failed."""
    rows, notes = [], []
    for source, urls in feeds.items():
        for u in urls:
            try:
                rows += parse_feed(get(u, tries=2, timeout=25), source)
            except Exception as e:
                notes.append(f"{source} feed: {e!r}"[:120])
    now = pd.Timestamp(now)
    rows = [r for r in rows if now - pd.Timedelta(hours=hours) <= r["time"] <= now]
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r["time"], reverse=True):
        k = re.sub(r"\W+", "", r["title"].lower())
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out, notes


def nse_filings(now, days=1):
    """What companies told the exchange since yesterday: symbol, title, time."""
    d = pd.Timestamp(now).tz_convert(IST)
    a = d - pd.Timedelta(days=days)
    raw = json.loads(get(f"https://www.nseindia.com/api/corporate-announcements?index=equities&from_date={a:%d-%m-%Y}&to_date={d:%d-%m-%Y}", tries=2))
    import html
    out = []
    for r in raw:
        when = pd.to_datetime(r.get("an_dt"), format="%d-%b-%Y %H:%M:%S", errors="coerce")
        if pd.isna(when) or not r.get("symbol"):
            continue
        out.append({"source": "NSE filing", "symbol": r["symbol"].strip(), "time": when.tz_localize(IST).tz_convert("UTC"),
                    "title": html.unescape(f"{r.get('desc') or ''}: {r.get('attchmntText') or ''}")[:400]})
    return [r for r in out if r["time"] <= pd.Timestamp(now)]
