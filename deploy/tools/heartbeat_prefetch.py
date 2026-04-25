#!/usr/bin/env python3
"""
Cache pre-warmer — runs at 9:30 AM ET on weekdays before the EOD scan.
Install path: ~/.openclaw/tools/heartbeat_prefetch.py

Fetches fresh OHLCV data from Yahoo Finance for all watchlist tickers and writes
to the parquet cache (~/.openclaw/cache/). The EOD momentum scan at 4:15 PM ET
then reads from cache instead of hitting the API live.

Usage:
    python3 heartbeat_prefetch.py              # pre-warm all watchlist tickers
    python3 heartbeat_prefetch.py --dry-run    # show which tickers would be fetched
"""
import sys, pathlib

_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import db  # noqa
from data_cache import prefetch_watchlist
from log_config import setup_logging

_log = setup_logging("prefetch")
DRY_RUN = "--dry-run" in sys.argv


def run():
    watchlist = db.get_watchlist(status="watchlist")
    if not watchlist:
        _log.info("watchlist empty — nothing to prefetch")
        return {}

    tickers = [s["ticker"] for s in watchlist]
    _log.info("pre-warming OHLCV cache for %d tickers: %s", len(tickers), ", ".join(tickers))

    if DRY_RUN:
        _log.info("dry-run: would prefetch %s", tickers)
        return {}

    results = prefetch_watchlist(tickers, period="3mo")

    ok      = [t for t, r in results.items() if r == "ok"]
    timeout = [t for t, r in results.items() if r == "timeout"]
    empty   = [t for t, r in results.items() if r == "empty"]
    error   = [t for t, r in results.items() if r == "error"]

    _log.info("prefetch done — ok=%d  timeout=%d  empty=%d  error=%d",
              len(ok), len(timeout), len(empty), len(error))

    if timeout:
        _log.warning("timeouts: %s", ", ".join(timeout))
    if error:
        _log.error("errors: %s", ", ".join(error))

    return results


if __name__ == "__main__":
    run()
