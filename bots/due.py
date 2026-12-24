"""Is there anything to do? GitHub starts scheduled jobs hours late and skips many, so the job is
asked for all through the Indian night, and this makes the extra starts stop at once.
Uses only the standard library, so it runs before anything is installed."""
import datetime as dt
import json
import os

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paper", "state.json")


def newest(market, now):
    """The last day whose prices should be out: yesterday for Bitcoin, the last weekday before today for shares."""
    d = now.astimezone(IST if market == "shares" else dt.timezone.utc).date() - dt.timedelta(days=1)
    while market == "shares" and d.weekday() > 4:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def due(state, now):
    if all(state.get(m, {}).get("last", "") >= newest(m, now) for m in ("shares", "bitcoin")):
        return False
    # After a market holiday the prices never come, so don't ask again straight away.
    ran = state.get("ran")
    return not ran or now - dt.datetime.fromisoformat(ran) > dt.timedelta(minutes=100)


if __name__ == "__main__":
    state = {}
    if os.path.exists(STATE):
        with open(STATE) as f:
            state = json.load(f)
    print("go=" + str(due(state, dt.datetime.now(dt.timezone.utc))).lower())
