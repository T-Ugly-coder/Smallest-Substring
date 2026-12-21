"""Where data is read from and where derived files are cached."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("BTC_DATA", os.path.join(ROOT, "data"))
CACHE = os.environ.get("BTC_CACHE", os.path.join(ROOT, ".quant_cache"))


def cache_path(name):
    os.makedirs(CACHE, exist_ok=True)
    return os.path.join(CACHE, name)
