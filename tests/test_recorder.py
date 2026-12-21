"""Each test here reproduces a bug that was found in the live recorder."""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import recorder as R  # noqa: E402


class FakeSink:
    def __init__(self):
        self.recs, self.rows = [], []

    def rec(self, ex, ds, obj):
        self.recs.append((ex, ds, obj))

    def row(self, ex, ds, header, row):
        self.rows.append(dict(zip(header, row)))


def addr(i):
    return "0x" + f"{i:04x}" + "abcdef0123456789abcdef0123456789abcd"


def full_transfer_group(value=50_000):
    return {"wallets": {addr(i): {"source": "transfer", "hop": 1, "first_seen": i, "active": True,
                                  "last_account_value": value} for i in range(R.CAP_TRANSFER)}}


def active(state, source):
    return sum(w["source"] == source and w["active"] for w in state["wallets"].values())


# ---- wallet caps

def test_resuming_a_paused_wallet_respects_the_cap():
    s = full_transfer_group()
    s["wallets"][addr(5000)] = {"source": "transfer", "hop": 1, "first_seen": 0, "active": False}
    R.wallet_add(s, addr(5000), "transfer", 1)
    assert active(s, "transfer") == R.CAP_TRANSFER


def test_groups_already_over_the_cap_are_trimmed_smallest_first():
    s = full_transfer_group()
    for i in range(130):
        s["wallets"][addr(5000 + i)] = {"source": "transfer", "hop": 1, "first_seen": 0, "active": True,
                                        "last_account_value": 10}
    R.enforce_caps(s)
    assert active(s, "transfer") == R.CAP_TRANSFER
    assert not any(s["wallets"][addr(5000 + i)]["active"] for i in range(130))


def test_wallet_paused_as_big_trade_is_tracked_again_from_the_leaderboard(monkeypatch):
    s = {"wallets": {addr(1): {"source": "big_trade", "hop": 0, "first_seen": 0, "active": False}}}
    row = {"ethAddress": addr(1), "accountValue": "5e6", "windowPerformances": [["month", {"pnl": "1e6"}]]}

    async def fake_fetch(*a, **k):
        return {"leaderboardRows": [row]}
    monkeypatch.setattr(R, "fetch", fake_fetch)
    asyncio.run(R.leaderboard(FakeSink(), s))
    assert s["wallets"][addr(1)]["active"] and s["wallets"][addr(1)]["source"] == "leaderboard"


# ---- rotation

def test_rotation_does_not_skip_wallets_cut_off_at_the_deadline(monkeypatch):
    s = {"hlp_children_done": True, "leaderboard_last": time.time(), "wallets": {
        addr(i): {"source": "leaderboard", "hop": 0, "first_seen": 0, "active": True} for i in range(40)}}

    async def fake_hl(body, **k):
        return {} if "State" in body["type"] else []
    monkeypatch.setattr(R, "hl", fake_hl)
    asyncio.run(R.wallets(FakeSink(), s, deadline=time.time() - 1))  # no time left at all
    assert s.get("rotation", 0) == 0


# ---- snapshots

def test_minute_snapshot_is_not_queued_behind_wallet_calls():
    async def go():
        b = R.Bucket(per_min=900, cap=240)
        waiting = [asyncio.create_task(b.take(20)) for _ in range(60)]  # 1200 weight queued
        await asyncio.sleep(0.05)
        t = time.monotonic()
        await asyncio.wait_for(b.take(2, urgent=True), 5)
        dt = time.monotonic() - t
        for w in waiting:
            w.cancel()
        return dt
    assert asyncio.run(go()) < 0.1


def test_urgent_calls_still_count_against_the_budget():
    async def go():
        b = R.Bucket(per_min=900, cap=240)
        await b.take(240)
        await b.take(30, urgent=True)
        return b.tokens
    assert asyncio.run(go()) < -29


def test_snapshots_carry_the_time_the_answer_arrived(monkeypatch):
    async def fake_hl(body, **k):
        await asyncio.sleep(0.05)
        if body["type"] == "l2Book":
            return {"time": 1, "levels": [[], []]}
        return [{"universe": [{"name": "BTC"}]}, [{}]] if body["type"] == "metaAndAssetCtxs" else []
    monkeypatch.setattr(R, "hl", fake_hl)
    k = FakeSink()
    asyncio.run(R.hl_minute(k, 0))
    assert len(k.recs) == 6
    assert all(o["recv"] >= o["t"] + 45 for _, _, o in k.recs)


# ---- Hyperliquid trades between runs

class FakeWS:
    def __init__(self, msgs):
        self.msgs = [json.dumps(m) for m in msgs]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send(self, _):
        pass

    async def recv(self):
        if self.msgs:
            return self.msgs.pop(0)
        await asyncio.sleep(3600)


def run_stream(monkeypatch, state, start_ms, trades):
    msg = {"channel": "trades", "data": [{"time": t, "tid": i, "px": "1", "sz": "1", "side": "B"} for t, i in trades]}
    monkeypatch.setattr(R.websockets, "connect", lambda *a, **k: FakeWS([msg]))
    k = FakeSink()

    async def go():
        t = asyncio.create_task(R.hl_ws(k, asyncio.Event(), {}, state, start_ms))
        await asyncio.sleep(0.05)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
    asyncio.run(go())
    return [r["tid"] for r in k.rows]


def test_trades_from_the_hole_between_runs_are_kept_once(monkeypatch):
    s, start = {}, 1_000_000_000
    assert run_stream(monkeypatch, s, start, [(start - 5, 1), (start + 1, 2), (start + 9, 3), (start + 9, 4)]) == [2, 3, 4]
    # next run starts 20 s later; its opening batch overlaps the last run and covers part of the hole
    nxt = start + 20_000
    got = run_stream(monkeypatch, s, nxt, [(start + 1, 2), (start + 9, 4), (start + 9, 5), (start + 8000, 6), (nxt + 5, 7)])
    assert got == [5, 6, 7]


def test_a_long_outage_does_not_resume_from_stale_state():
    s = {"hl_last_trade": {"time": 5, "tids": [1]}}
    assert R.hl_resume(s, 10**12) == (10**12, set())
