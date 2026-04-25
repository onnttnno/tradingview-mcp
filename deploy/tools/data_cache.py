#!/usr/bin/env python3
"""
Daily OHLCV data cache for OpenClaw agent tools.
Install path: ~/.openclaw/tools/data_cache.py

Caches Yahoo Finance OHLCV data once per market day (~23 hours TTL).
Pass force_refresh=True (or --live CLI flag via trading.py) for real-time data.

When to use cache vs live:
  - Heartbeat / scheduled batch scans  → use cache (default, force_refresh=False)
  - User-initiated / inter-agent live   → use live (force_refresh=True / --live flag)
"""
import pathlib
import signal
import time
import logging

_log = logging.getLogger("data_cache")

CACHE_DIR = pathlib.Path.home() / ".openclaw" / "cache"
CACHE_TTL_HOURS = 23   # refresh once per market day
_YF_TIMEOUT_SEC = 15   # hard timeout per Yahoo Finance request


# ── SIGALRM-based timeout (Linux/macOS only — VPS is Ubuntu) ──────────────────

class _YFTimeout(Exception):
    pass


def _yf_history(ticker_obj, **kwargs):
    """Fetch yfinance history with a 15-second hard timeout via SIGALRM."""
    def _handler(*_):
        raise _YFTimeout(f"yfinance timeout after {_YF_TIMEOUT_SEC}s: {ticker_obj.ticker}")

    signal.signal(signal.SIGALRM, _handler)
    signal.alarm(_YF_TIMEOUT_SEC)
    try:
        df = ticker_obj.history(**kwargs)
        return df
    except _YFTimeout as e:
        _log.warning(str(e))
        return None
    finally:
        signal.alarm(0)


# ── Cache read/write ───────────────────────────────────────────────────────────

def cached_yf_history(ticker: str, period: str = "3mo",
                      force_refresh: bool = False):
    """
    Return OHLCV DataFrame for ticker, using on-disk cache when fresh.

    Args:
        ticker:        Yahoo Finance ticker symbol (e.g. "AAPL")
        period:        yfinance period string (e.g. "3mo", "1y")
        force_refresh: If True, bypass cache and fetch from Yahoo Finance directly.
                       Use for real-time user requests or live inter-agent data.
                       Scheduled batch scans (heartbeats) should always leave this False.

    Returns:
        pandas DataFrame or None on timeout/error.
    """
    try:
        import yfinance as yf
        import pandas as pd
    except ImportError as e:
        _log.error("Missing dependency: %s — run: pip install yfinance pandas pyarrow", e)
        return None

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe_ticker = ticker.replace("/", "_").replace(":", "_")
    cache_file = CACHE_DIR / f"{safe_ticker}_{period}.parquet"

    if not force_refresh and cache_file.exists():
        age_hours = (time.time() - cache_file.stat().st_mtime) / 3600
        if age_hours < CACHE_TTL_HOURS:
            _log.debug("Cache hit: %s (%.1fh old)", cache_file.name, age_hours)
            try:
                return pd.read_parquet(cache_file)
            except Exception as e:
                _log.warning("Cache read failed for %s, fetching fresh: %s", ticker, e)

    mode = "force-refresh" if force_refresh else "cache-miss"
    _log.info("Fetching %s %s from Yahoo Finance (%s)", ticker, period, mode)
    df = _yf_history(yf.Ticker(ticker), period=period)

    if df is not None and not df.empty:
        try:
            df.to_parquet(cache_file)
            _log.debug("Cached %s → %s", ticker, cache_file.name)
        except Exception as e:
            _log.warning("Cache write failed for %s: %s", ticker, e)
    elif df is None:
        _log.warning("No data returned for %s (timeout or API error)", ticker)
    else:
        _log.warning("Empty DataFrame returned for %s", ticker)

    return df


def prefetch_watchlist(tickers: list[str], period: str = "3mo") -> dict:
    """
    Pre-warm the cache for all watchlist tickers.
    Called by heartbeat_prefetch.py at 9:30 AM ET before EOD scan.
    Returns {ticker: "ok"|"timeout"|"empty"|"error"}.
    """
    results = {}
    for ticker in tickers:
        try:
            df = cached_yf_history(ticker, period=period, force_refresh=True)
            if df is None:
                results[ticker] = "timeout"
            elif df.empty:
                results[ticker] = "empty"
            else:
                results[ticker] = "ok"
        except Exception as e:
            _log.error("prefetch error for %s: %s", ticker, e)
            results[ticker] = "error"
    return results


if __name__ == "__main__":
    import sys
    import json
    if len(sys.argv) < 2:
        print("Usage: data_cache.py <TICKER> [period] [--live]")
        sys.exit(1)
    _ticker = sys.argv[1].upper()
    _period = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else "3mo"
    _live   = "--live" in sys.argv
    df = cached_yf_history(_ticker, period=_period, force_refresh=_live)
    if df is None:
        print(json.dumps({"error": f"no data for {_ticker}"}))
    else:
        print(json.dumps({
            "ticker": _ticker, "period": _period, "rows": len(df),
            "columns": list(df.columns),
            "latest_close": float(df["Close"].iloc[-1]) if "Close" in df else None,
        }, indent=2))
