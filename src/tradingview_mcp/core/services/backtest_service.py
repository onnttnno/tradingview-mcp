"""
Backtesting Service for tradingview-mcp — v3 (v0.7.0)

Pure Python — no pandas, no numpy, no external backtesting libraries.

Supported strategies:
  rsi, bollinger, ema_cross (confirmation only), supertrend, rvi, macd_slope,
  amt, amt_rvi, amt_bull, amt_bull_macd, amt_bull_rvol, amt_bull_ema60, amt_orderflow

v0.7.0 additions:
  - 1h (hourly) timeframe support
  - Full trade log with per-trade detail
  - Equity curve data points
  - Walk-forward backtesting (overfitting detection)
"""
from __future__ import annotations

import json
import math
import statistics
import urllib.request
from datetime import datetime, timezone
from typing import Optional

from tradingview_mcp.core.services.indicators_calc import (
    calc_rsi, calc_bollinger, calc_macd, calc_ema, calc_supertrend, calc_atr,
    calc_rvi, calc_amt, calc_slope, calc_adx, calc_orderflow_delta,
    calc_adx_with_di, calc_sma,
)

_UA       = "tradingview-mcp/0.7.0 backtest-bot"
_YF_BASE  = "https://query1.finance.yahoo.com/v8/finance/chart"

# ─── Sector Profile (adaptive ATR stop-loss multipliers) ──────────────────────

def _load_sector_profiles() -> dict:
    """Load sector_profile.json — checks config/ subdirectory first, then directory itself."""
    import os
    search = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        for sub in ("config", ""):
            candidate = os.path.join(search, sub, "sector_profile.json") if sub else os.path.join(search, "sector_profile.json")
            if os.path.isfile(candidate):
                with open(candidate, encoding="utf-8") as f:
                    data = json.load(f)
                return data.get("symbols", {})
        search = os.path.dirname(search)
    return {}

_SYMBOL_PROFILES: dict = _load_sector_profiles()
_DEFAULT_ATR_MULT = 2.0


def _get_symbol_params(symbol: str) -> dict:
    """Return all adaptive strategy parameters for a symbol from sector_profile.json."""
    p = _SYMBOL_PROFILES.get(symbol.upper(), {})
    adx_trend_threshold    = float(p.get("adx_trend_threshold",   25.0))
    dt_fallback_adx_ratio  = float(p.get("dt_fallback_adx_ratio",  1.20))
    return {
        "atr_mult":              float(p.get("atr_mult",             _DEFAULT_ATR_MULT)),
        "rvi_os_threshold":      float(p.get("rvi_os_threshold",     30.0)),
        "rvi_trail_mult":        float(p.get("rvi_trail_mult",       1.5)),
        "rvi_ob_threshold":      float(p.get("rvi_ob_threshold",     70.0)),
        "adx_trend_threshold":   adx_trend_threshold,
        "rsi_bull_threshold":    float(p.get("rsi_bull_threshold",   50.0)),
        "vah_mult":              float(p.get("vah_mult",             1.0)),
        "absorption_atr_pct":    float(p.get("absorption_atr_pct",  0.30)),
        "fb_trail_mult":         float(p.get("fb_trail_mult",        0.75)),
        "downtrend_fallback":     str(p.get("downtrend_fallback",    "rsi")),
        "use_vah_pullback":       bool(p.get("use_vah_pullback",     True)),
        "absorption_threshold":   float(p.get("absorption_threshold", 0.20)),
        "dt_fallback_adx_max":    round(adx_trend_threshold * dt_fallback_adx_ratio, 1),
        "use_downtrend_fallback":  bool(p.get("use_downtrend_fallback", True)),
        "uptrend_entry":           str(p.get("uptrend_entry",   "ema_pullback")),
        "downtrend_entry":         str(p.get("downtrend_entry",  "rsi_bounce")),
        "sideways_entry":          str(p.get("sideways_entry",   "amt_absorption")),
    }

_VALID_PERIODS   = {"1mo", "3mo", "6mo", "1y", "2y"}
_VALID_INTERVALS = {"1d", "1h"}

# Annualization factor for Sharpe ratio
_ANNUALIZATION = {"1d": 252, "1h": 252 * 6}

_STRATEGY_LABELS = {
    "rsi":        "RSI Oversold/Overbought",
    "bollinger":  "Bollinger Band Mean Reversion",
    "ema_cross":  "EMA 20/50 Golden/Death Cross (confirmation filter — not a standalone recommendation)",
    "supertrend": "Supertrend (ATR-based Trend Following)",
    "rvi":        "RVI Mean Reversion + ATR stop (custom: std=10, smooth=14, adaptive OB/OS per sector)",
    "macd_slope": "MACD-Primary + RVI/RSI Filter v0.2 (adaptive RSI gate, ATR stop, max 60-bar hold)",
    "amt":        "Auction Market Theory — VAH/VAL Breakout + ATR stop (custom)",
    "amt_rvi":    "AMT-Primary + RVI/RSI Filter v0.2 (adaptive RSI gate, ATR stop)",
    "amt_bull":      "AMT Only Bullish Trend + ATR stop (VAH breakout + adaptive RSI gate + POC rising)",
    "amt_bull_macd": "AMT Bull + MACD Confirmation + ATR stop",
    "amt_bull_rvol": "AMT Bull + Rolling Volume + ATR stop",
    "amt_bull_ema60": "AMT Bull + EMA60 Trend Filter + ATR stop",
    "amt_orderflow":  "AMT Cheap Zone + Orderflow Absorption (Delta confirmation + Cumulative Delta divergence)",
    "trend_regime_flow": "Trend Regime Flow — ADX+DI+/DI- regime detection with sector-adaptive entry per regime (uptrend/downtrend/sideways)",
}


# ─── Data Fetching ────────────────────────────────────────────────────────────

# AMT strategies use 1h candles for indicator resolution but only trade at EOD
_AMT_STRATEGIES = {"amt", "amt_rvi", "amt_bull", "amt_bull_macd", "amt_bull_rvol", "amt_bull_ema60", "amt_orderflow", "trend_regime_flow"}
# Last hourly candle of US trading day = 15:00 UTC-4/5 (varies by DST)
# Yahoo Finance returns UTC timestamps; US market close 20:00–21:00 UTC
_EOD_HOURS_UTC = {19, 20}  # 3 PM or 4 PM ET depending on DST


def _is_eod_candle(date_str: str) -> bool:
    """Return True if this 1h candle is the last candle of the trading day (US close)."""
    try:
        hour = int(date_str[11:13])
        return hour in _EOD_HOURS_UTC
    except (IndexError, ValueError):
        return False


def _fetch_ohlcv(symbol: str, period: str, interval: str = "1d") -> list[dict]:
    url = f"{_YF_BASE}/{symbol}?interval={interval}&range={period}"
    req = urllib.request.Request(url, headers={"User-Agent": _UA})

    data = None
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass

    if data is None:
        try:
            from tradingview_mcp.core.services.proxy_manager import build_opener_with_proxy
            opener = build_opener_with_proxy(_UA)
            with opener.open(url, timeout=18) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            raise RuntimeError(f"Both direct and proxy connections failed: {e}")

    result     = data["chart"]["result"][0]
    timestamps = result["timestamp"]
    q          = result["indicators"]["quote"][0]
    date_fmt   = "%Y-%m-%d %H:%M" if interval == "1h" else "%Y-%m-%d"

    candles = []
    for i, ts in enumerate(timestamps):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if None in (o, h, l, c):
            continue
        candles.append({
            "date":   datetime.fromtimestamp(ts, tz=timezone.utc).strftime(date_fmt),
            "open":   round(o, 4),
            "high":   round(h, 4),
            "low":    round(l, 4),
            "close":  round(c, 4),
            "volume": v or 0,
        })
    return candles


def _fetch_ohlcv_1h_eod_tagged(symbol: str, period: str) -> list[dict]:
    """
    Fetch 1h candles and tag each with `is_eod=True` on the last candle of each trading day.

    AMT strategies compute indicators on all 1h bars (higher resolution)
    but only execute trade decisions on EOD-tagged bars.
    """
    candles = _fetch_ohlcv(symbol, period, interval="1h")
    # Group by date prefix (YYYY-MM-DD) to find last candle of each day
    from collections import defaultdict
    day_indices: dict[str, list[int]] = defaultdict(list)
    for idx, c in enumerate(candles):
        day_indices[c["date"][:10]].append(idx)

    eod_set: set[int] = set()
    for indices in day_indices.values():
        eod_set.add(indices[-1])  # last 1h candle of each day = EOD

    for idx, c in enumerate(candles):
        c["is_eod"] = idx in eod_set

    return candles


# ─── Strategy Engines ─────────────────────────────────────────────────────────

def _run_rsi(candles, oversold=40, overbought=60, period=14, **_):
    closes = [c["close"] for c in candles]
    rsi    = calc_rsi(closes, period)
    trades, position = [], None
    for i in range(1, len(candles)):
        if rsi[i] is None:
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        if position is None and rsi[i] < oversold:
            position = {"entry_date": date, "entry_price": price, "strategy": "rsi"}
        elif position is not None and rsi[i] > overbought:
            trades.append({**position, "exit_date": date, "exit_price": price})
            position = None
    return trades


def _run_bollinger(candles, period=20, std_mult=2.0, **_):
    closes = [c["close"] for c in candles]
    bb     = calc_bollinger(closes, period, std_mult)
    trades, position = [], None
    for i in range(1, len(candles)):
        if bb["lower"][i] is None:
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        if position is None and price < bb["lower"][i]:
            position = {"entry_date": date, "entry_price": price, "strategy": "bollinger"}
        elif position is not None and price > bb["middle"][i]:
            trades.append({**position, "exit_date": date, "exit_price": price})
            position = None
    return trades


def _run_macd(candles, fast=12, slow=26, signal=9, **_):
    closes = [c["close"] for c in candles]
    macd   = calc_macd(closes, fast, slow, signal)
    trades, position = [], None
    for i in range(1, len(candles)):
        m, s, mp, sp = macd["macd"][i], macd["signal"][i], macd["macd"][i-1], macd["signal"][i-1]
        if None in (m, s, mp, sp):
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        if position is None and mp < sp and m >= s:
            position = {"entry_date": date, "entry_price": price, "strategy": "macd"}
        elif position is not None and mp > sp and m <= s:
            trades.append({**position, "exit_date": date, "exit_price": price})
            position = None
    return trades


def _run_ema_cross(candles, fast_period=20, slow_period=50, **_):
    closes   = [c["close"] for c in candles]
    ema_fast = calc_ema(closes, fast_period)
    ema_slow = calc_ema(closes, slow_period)
    trades, position = [], None
    for i in range(1, len(candles)):
        f, s, fp, sp = ema_fast[i], ema_slow[i], ema_fast[i-1], ema_slow[i-1]
        if None in (f, s, fp, sp):
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        if position is None and fp < sp and f >= s:
            position = {"entry_date": date, "entry_price": price, "strategy": "ema_cross"}
        elif position is not None and fp > sp and f <= s:
            trades.append({**position, "exit_date": date, "exit_price": price})
            position = None
    return trades


def _run_supertrend(candles, atr_period=10, multiplier=3.0, **_):
    highs  = [c["high"]  for c in candles]
    lows   = [c["low"]   for c in candles]
    closes = [c["close"] for c in candles]
    st     = calc_supertrend(highs, lows, closes, atr_period, multiplier)
    trades, position = [], None
    for i in range(1, len(candles)):
        d, dp = st["direction"][i], st["direction"][i - 1]
        if d is None or dp is None:
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        if position is None and dp == -1 and d == 1:
            position = {"entry_date": date, "entry_price": price, "strategy": "supertrend"}
        elif position is not None and dp == 1 and d == -1:
            trades.append({**position, "exit_date": date, "exit_price": price})
            position = None
    return trades


def _run_rvi(candles, std_period=10, smooth_period=14, rvi_ob_threshold=70,
             atr_period=14, atr_mult=2.0, rvi_os_threshold=30, rvi_trail_mult=1.5, **_):
    """
    Custom RVI Mean Reversion + ATR stop + adaptive trailing exit.

    Entry : RVI crosses up from oversold (< rvi_os_threshold, from sector profile).
    Stop  : price < entry - atr_mult * ATR at entry bar (initial hard floor).
    Exit  : once RVI >= rvi_ob_threshold (from sector profile), activate trailing stop
            at price - rvi_trail_mult * ATR. Trail ratchets up as price rises.
            All thresholds come from sector_profile.json per symbol.
    """
    closes = [c["close"] for c in candles]
    highs  = [c["high"]  for c in candles]
    lows   = [c["low"]   for c in candles]
    rvi_s  = calc_rvi(closes, std_period=std_period, smooth_period=smooth_period)
    atr_s  = calc_atr(highs, lows, closes, atr_period)

    trades       = []
    position     = None
    trail_active = False
    trail_stop   = None

    for i in range(1, len(candles)):
        rv, rv_prev = rvi_s[i], rvi_s[i - 1]
        if rv is None or rv_prev is None:
            continue
        price, date = candles[i]["close"], candles[i]["date"]
        atr_val = atr_s[i] or 0

        if position is None:
            # Entry: RVI rises out of oversold zone (threshold from sector profile)
            if rv_prev <= rvi_os_threshold and rv > rvi_os_threshold:
                position     = {"entry_date": date, "entry_price": price, "strategy": "rvi",
                                "stop_loss": price - atr_mult * atr_val}
                trail_active = False
                trail_stop   = None
        else:
            stop_hit = price <= position["stop_loss"]

            # Activate trailing stop the first time RVI enters overbought zone
            if rv >= rvi_ob_threshold and not trail_active:
                trail_active = True
                trail_stop   = price - rvi_trail_mult * atr_val

            # Ratchet trail up as price moves higher (never move trail down)
            if trail_active:
                new_trail  = price - rvi_trail_mult * atr_val
                trail_stop = max(trail_stop, new_trail)

            trail_hit = trail_active and price <= trail_stop

            if stop_hit or trail_hit:
                trades.append({**position, "exit_date": date, "exit_price": price})
                position     = None
                trail_active = False
                trail_stop   = None

    return trades


def _run_macd_slope(candles, fast=12, slow=26, signal=9, rsi_period=14, std_period=10,
                    smooth_period=14, atr_period=14, atr_mult=2.0, max_hold_bars=60,
                    rsi_bull_threshold=50, **_):
    """
    MACD-Primary + RVI/RSI Filter  v0.2

    Bull-trend gate: RSI > rsi_bull_threshold required for all entries (sector-adaptive).

    Entry rules:
      Strong Buy : MACD bullish crossover + both lines < 0 + RVI < 30
                   (exception 1.1 — RVI < 30 allows entry even when RSI <= 50)
      Buy        : MACD bullish crossover + both lines > 0 + RSI > 50

    Exit rules:
      ATR stop-loss    : price < entry - atr_mult * ATR (adaptive floor, set at entry)
      Normal exit      : MACD bearish crossover
      Exception exit   : entry was made with RSI <= 50 (via RVI < 30 exception);
                         hold until MACD line > 0 AND RSI > 50, then exit at first
                         MACD bearish crossover (rule 1.2)
      Max hold         : force exit after max_hold_bars bars regardless of conditions
    """
    closes    = [c["close"] for c in candles]
    highs     = [c["high"]  for c in candles]
    lows      = [c["low"]   for c in candles]
    macd_data = calc_macd(closes, fast, slow, signal)
    rsi_s     = calc_rsi(closes, rsi_period)
    rvi_s     = calc_rvi(closes, std_period=std_period, smooth_period=smooth_period)
    atr_s     = calc_atr(highs, lows, closes, atr_period)

    trades, position = [], None
    strong_sell_flag = False
    entry_bar = 0

    for i in range(1, len(candles)):
        m, s   = macd_data["macd"][i],     macd_data["signal"][i]
        mp, sp = macd_data["macd"][i - 1], macd_data["signal"][i - 1]
        rsi    = rsi_s[i]
        rv     = rvi_s[i]
        if None in (m, s, mp, sp):
            continue

        price, date   = candles[i]["close"], candles[i]["date"]
        bullish_cross = mp < sp and m >= s
        bearish_cross = mp > sp and m <= s

        # Strong sell flag tracking
        if position is None and m > s and m > 0 and s > 0 and rv is not None and rv > 70:
            strong_sell_flag = True
        elif m <= s:
            strong_sell_flag = False

        if position is None:
            if bullish_cross:
                both_below = m < 0 and s < 0
                both_above = m > 0 and s > 0
                atr_val = atr_s[i] or 0
                # Exception 1.1: RVI < 30 → buy regardless of RSI
                if both_below and rv is not None and rv < 30:
                    exception = rsi is None or rsi <= 50
                    position = {"entry_date": date, "entry_price": price,
                                "strategy": "macd_slope", "signal": "Strong Buy",
                                "exception": exception,
                                "stop_loss": price - atr_mult * atr_val}
                    entry_bar = i
                # Normal bull-trend buy: RSI > rsi_bull_threshold required
                elif both_above and rsi is not None and rsi > rsi_bull_threshold:
                    position = {"entry_date": date, "entry_price": price,
                                "strategy": "macd_slope", "signal": "Buy",
                                "exception": False,
                                "stop_loss": price - atr_mult * atr_val}
                    entry_bar = i
        else:
            stop_hit      = price <= position["stop_loss"]
            max_hold_hit  = (i - entry_bar) >= max_hold_bars
            exception     = position.get("exception", False)

            if stop_hit or max_hold_hit:
                trades.append({**position, "exit_date": date, "exit_price": price})
                position = None
                strong_sell_flag = False
                continue

            if bearish_cross:
                if exception:
                    # Rule 1.2: hold until MACD line > 0 AND RSI > rsi_bull_threshold
                    if m <= 0 or rsi is None or rsi <= rsi_bull_threshold:
                        continue
                else:
                    if position.get("signal") == "Strong Buy" and (rsi is None or rsi <= rsi_bull_threshold):
                        continue
                trades.append({**position, "exit_date": date, "exit_price": price})
                position = None
                strong_sell_flag = False

    return trades


def _run_amt(candles, period=20, fast=12, slow=26, signal=9,
             std_period=10, smooth_period=14, atr_period=14, atr_mult=2.0,
             adx_trend_threshold=25, vah_mult=1.0, **_):
    """
    Auction Market Theory — VAH breakout + Bearish Bounce.

    Bullish exit  : price < POC OR ATR stop.
                    Strong-trend override: if ADX > adx_trend_threshold AND price > EMA60,
                    skip POC exit — only exit on price < VAL (hard reversal) or ATR stop.
    Bearish Bounce exit: RVI >= 65 OR ATR stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt    = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    macd_d = calc_macd(closes, fast, slow, signal)
    rvi_s  = calc_rvi(closes, std_period=std_period, smooth_period=smooth_period)
    atr_s  = calc_atr(highs, lows, closes, atr_period)
    adx_s  = calc_adx(highs, lows, closes)
    ema60  = calc_ema(closes, 60)

    trades, position = [], None
    eod_only = "is_eod" in candles[0]
    for i in range(1, len(candles)):
        vah   = amt["vah"][i];  vah_p = amt["vah"][i - 1]
        val   = amt["val"][i]
        poc   = amt["poc"][i]
        state = amt["state"][i]
        ml    = macd_d["macd"][i]
        ms    = macd_d["signal"][i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        e60   = ema60[i]
        if vah is None or vah_p is None or poc is None or val is None:
            continue
        price = candles[i]["close"]
        date  = candles[i]["date"]

        if eod_only and not candles[i].get("is_eod", False):
            continue

        atr_val      = atr_s[i] or 0
        strong_trend = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None:
            if candles[i - 1]["close"] <= vah_p and price > vah:
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt", "signal": "Bull",
                            "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and ml is not None and ml < 0
                  and ms is not None and ms < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt", "signal": "Bearish_Bounce",
                            "stop_loss": price - atr_mult * atr_val}
        else:
            stop_hit = price <= position["stop_loss"]
            if position["signal"] == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
            else:
                # Strong-trend: hold through POC, exit only at VAL or ATR stop
                exit_trigger = stop_hit or (price < val if strong_trend else price < poc)
                if exit_trigger:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None

    return trades


def _run_amt_rvi(candles, period=20, rsi_period=14, std_period=10, smooth_period=14,
                 fast=12, slow=26, signal=9, atr_period=14, atr_mult=2.0,
                 adx_trend_threshold=25, rsi_bull_threshold=50, vah_mult=1.0, **_):
    """
    AMT-Primary + RVI/RSI Filter v0.2 + strong-trend stay-in rule.

    Bull exit strong-trend override: if ADX > adx_trend_threshold AND price > EMA60,
    skip POC exit — only exit at VAL (hard reversal) or ATR stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt       = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    macd_data = calc_macd(closes, fast, slow, signal)
    rsi_s     = calc_rsi(closes, rsi_period)
    rvi_s     = calc_rvi(closes, std_period=std_period, smooth_period=smooth_period)
    atr_s     = calc_atr(highs, lows, closes, atr_period)
    adx_s     = calc_adx(highs, lows, closes)
    ema60     = calc_ema(closes, 60)

    trades, position = [], None
    strong_sell_flag = False
    eod_only = "is_eod" in candles[0]

    for i in range(1, len(candles)):
        vah   = amt["vah"][i];   vah_p = amt["vah"][i - 1]
        val   = amt["val"][i];   val_p = amt["val"][i - 1]
        poc   = amt["poc"][i];   poc_p = amt["poc"][i - 3] if i >= 3 else None
        state = amt["state"][i]
        m     = macd_data["macd"][i]
        rsi   = rsi_s[i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        e60   = ema60[i]
        if vah is None or val is None or poc is None or vah_p is None or val_p is None:
            continue

        price      = candles[i]["close"]
        prev_price = candles[i - 1]["close"]
        date       = candles[i]["date"]

        if eod_only and not candles[i].get("is_eod", False):
            continue

        bullish_break = prev_price <= vah_p and price > vah
        poc_rising    = poc_p is not None and poc > poc_p
        strong_trend  = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None and state == "balanced" and rv is not None and rv > 70:
            strong_sell_flag = True
        elif price > vah:
            strong_sell_flag = False

        ms_line = macd_data["signal"][i]
        atr_val = atr_s[i] or 0

        if position is None:
            if bullish_break:
                if poc_rising and rv is not None and rv < 30:
                    exception = rsi is None or rsi <= 50
                    position = {"entry_date": date, "entry_price": price,
                                "strategy": "amt_rvi", "signal": "Strong Buy",
                                "exception": exception,
                                "stop_loss": price - atr_mult * atr_val}
                elif rsi is not None and rsi > rsi_bull_threshold:
                    position = {"entry_date": date, "entry_price": price,
                                "strategy": "amt_rvi", "signal": "Buy",
                                "exception": False,
                                "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and m is not None and m < 0
                  and ms_line is not None and ms_line < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_rvi", "signal": "Bearish_Bounce",
                            "exception": False,
                            "stop_loss": price - atr_mult * atr_val}
        else:
            entry_signal = position.get("signal", "Buy")
            exception    = position.get("exception", False)
            stop_hit     = price <= position["stop_loss"]

            if entry_signal == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
                    strong_sell_flag = False
            elif entry_signal == "Strong Buy":
                poc_exit = (price < val) if strong_trend else (price < poc)
                if stop_hit or (poc_exit and ((exception and m is not None and m > 0 and rsi is not None and rsi > rsi_bull_threshold) or (not exception and rsi is not None and rsi > rsi_bull_threshold))):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
                    strong_sell_flag = False
            else:
                exit_level = val if strong_trend else vah
                if stop_hit or price < exit_level:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
                    strong_sell_flag = False

    return trades


def _run_amt_bull(candles, period=20, rsi_period=14, poc_lookback=3,
                  atr_period=14, atr_mult=2.0, adx_trend_threshold=25,
                  rsi_bull_threshold=50, vah_mult=1.0, **_):
    """
    AMT Only Bullish Trend + ATR stop + strong-trend stay-in rule.

    Bull exit strong-trend override: if ADX > adx_trend_threshold AND price > EMA60,
    skip POC exit — only exit at VAL (hard reversal) or ATR stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt    = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    rsi_s  = calc_rsi(closes, rsi_period)
    macd_d = calc_macd(closes)
    rvi_s  = calc_rvi(closes)
    atr_s  = calc_atr(highs, lows, closes, atr_period)
    adx_s  = calc_adx(highs, lows, closes)
    ema60  = calc_ema(closes, 60)

    trades, position = [], None
    bars_above_vah = 0
    eod_only = "is_eod" in candles[0]

    for i in range(1, len(candles)):
        vah   = amt["vah"][i];  vah_p = amt["vah"][i - 1]
        val   = amt["val"][i]
        poc   = amt["poc"][i];  poc_p = amt["poc"][i - poc_lookback] if i >= poc_lookback else None
        state = amt["state"][i]
        rsi   = rsi_s[i]
        ml    = macd_d["macd"][i]
        ms    = macd_d["signal"][i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        e60   = ema60[i]
        if vah is None or vah_p is None or poc is None or val is None:
            continue

        price   = candles[i]["close"]
        date    = candles[i]["date"]
        atr_val = atr_s[i] or 0

        if price > vah:
            bars_above_vah += 1
        else:
            bars_above_vah = 0

        if eod_only and not candles[i].get("is_eod", False):
            continue

        strong_trend = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None:
            bullish_break = bars_above_vah >= 2
            poc_rising    = poc_p is not None and poc > poc_p
            in_bull_trend = rsi is not None and rsi > rsi_bull_threshold
            if bullish_break and poc_rising and in_bull_trend:
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull", "signal": "Bull",
                            "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and ml is not None and ml < 0
                  and ms is not None and ms < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull", "signal": "Bearish_Bounce",
                            "stop_loss": price - atr_mult * atr_val}
        else:
            stop_hit = price <= position["stop_loss"]
            if position["signal"] == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
            else:
                exit_level   = val if strong_trend else poc
                if stop_hit or price < exit_level:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None

    return trades


def _run_amt_bull_macd(candles, period=20, rsi_period=14, poc_lookback=3, macd_fast=12,
                       macd_slow=26, macd_signal=9, atr_period=14, atr_mult=2.0,
                       adx_trend_threshold=25, rsi_bull_threshold=50, vah_mult=1.0, **_):
    """
    AMT Only Bullish Trend + MACD Confirmation.

    Entry: same as amt_bull (VAH breakout + RSI>50 + POC rising)
            AND MACD line > Signal line (bullish crossover state)
            AND MACD line is higher than it was 1 bar ago (positive slope = momentum building).
    Exit:  price drops below POC (same as amt_bull).
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt    = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    rsi_s  = calc_rsi(closes, rsi_period)
    macd_d = calc_macd(closes, macd_fast, macd_slow, macd_signal)
    rvi_s  = calc_rvi(closes)
    atr_s  = calc_atr(highs, lows, closes, atr_period)
    adx_s  = calc_adx(highs, lows, closes)
    ema60  = calc_ema(closes, 60)

    trades, position = [], None
    bars_above_vah = 0
    eod_only = "is_eod" in candles[0]
    for i in range(1, len(candles)):
        vah   = amt["vah"][i];  vah_p = amt["vah"][i - 1]
        val   = amt["val"][i]
        poc   = amt["poc"][i];  poc_p = amt["poc"][i - poc_lookback] if i >= poc_lookback else None
        state = amt["state"][i]
        rsi   = rsi_s[i]
        ml    = macd_d["macd"][i];    ml_p = macd_d["macd"][i - 1]
        ms    = macd_d["signal"][i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        e60   = ema60[i]
        if vah is None or vah_p is None or poc is None or val is None:
            continue
        price   = candles[i]["close"]
        date    = candles[i]["date"]
        atr_val = atr_s[i] or 0

        if price > vah:
            bars_above_vah += 1
        else:
            bars_above_vah = 0

        if eod_only and not candles[i].get("is_eod", False):
            continue

        strong_trend = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None:
            bullish_break = bars_above_vah >= 2
            poc_rising    = poc_p is not None and poc > poc_p
            in_bull_trend = rsi is not None and rsi > rsi_bull_threshold
            macd_bullish  = ml is not None and ms is not None and ml > ms
            macd_slope_up = ml is not None and ml_p is not None and ml > ml_p
            if bullish_break and poc_rising and in_bull_trend and macd_bullish and macd_slope_up:
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_macd", "signal": "Bull",
                            "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and ml is not None and ml < 0
                  and ms is not None and ms < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_macd", "signal": "Bearish_Bounce",
                            "stop_loss": price - atr_mult * atr_val}
        else:
            stop_hit = price <= position["stop_loss"]
            if position["signal"] == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
            else:
                exit_level = val if strong_trend else poc
                if stop_hit or price < exit_level:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
    return trades


def _run_amt_bull_rvol(candles, period=20, rsi_period=14, poc_lookback=3, rvol_bars=3,
                       atr_period=14, atr_mult=2.0, adx_trend_threshold=25,
                       rsi_bull_threshold=50, vah_mult=1.0, **_):
    """
    AMT Bull + Rolling Volume + strong-trend stay-in rule.

    Bull exit strong-trend override: if ADX > adx_trend_threshold AND price > EMA60,
    skip POC exit — only exit at VAL or ATR stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt    = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    rsi_s  = calc_rsi(closes, rsi_period)
    macd_d = calc_macd(closes)
    rvi_s  = calc_rvi(closes)
    atr_s  = calc_atr(highs, lows, closes, atr_period)
    adx_s  = calc_adx(highs, lows, closes)
    ema60  = calc_ema(closes, 60)

    trades, position = [], None
    bars_above_vah = 0
    eod_only = "is_eod" in candles[0]
    for i in range(1, len(candles)):
        vah   = amt["vah"][i];  vah_p = amt["vah"][i - 1]
        val   = amt["val"][i]
        poc   = amt["poc"][i];  poc_p = amt["poc"][i - poc_lookback] if i >= poc_lookback else None
        state = amt["state"][i]
        rsi   = rsi_s[i]
        ml    = macd_d["macd"][i]
        ms    = macd_d["signal"][i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        e60   = ema60[i]
        if vah is None or vah_p is None or poc is None or val is None:
            continue
        price   = candles[i]["close"]
        date    = candles[i]["date"]
        atr_val = atr_s[i] or 0

        if price > vah:
            bars_above_vah += 1
        else:
            bars_above_vah = 0

        rvol_ok = False
        if i >= rvol_bars * 2 - 1:
            recent_avg = sum(volumes[i - rvol_bars + 1 : i + 1]) / rvol_bars
            prior_avg  = sum(volumes[i - rvol_bars * 2 + 1 : i - rvol_bars + 1]) / rvol_bars
            rvol_ok    = recent_avg > prior_avg

        if eod_only and not candles[i].get("is_eod", False):
            continue

        strong_trend = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None:
            bullish_break = bars_above_vah >= 2
            poc_rising    = poc_p is not None and poc > poc_p
            in_bull_trend = rsi is not None and rsi > rsi_bull_threshold
            if bullish_break and poc_rising and in_bull_trend and rvol_ok:
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_rvol", "signal": "Bull",
                            "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and ml is not None and ml < 0
                  and ms is not None and ms < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_rvol", "signal": "Bearish_Bounce",
                            "stop_loss": price - atr_mult * atr_val}
        else:
            stop_hit = price <= position["stop_loss"]
            if position["signal"] == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
            else:
                exit_level = val if strong_trend else poc
                if stop_hit or price < exit_level:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
    return trades


def _run_amt_bull_ema60(candles, period=20, rsi_period=14, poc_lookback=3, ema_period=60,
                        atr_period=14, atr_mult=2.0, adx_trend_threshold=25,
                        rsi_bull_threshold=50, vah_mult=1.0, **_):
    """
    AMT Bull + EMA60 Trend Filter + strong-trend stay-in rule.

    Entry: VAH breakout + RSI>50 + POC rising + price > EMA60.
    Bull exit strong-trend override: if ADX > adx_trend_threshold AND price > EMA60,
    skip POC exit — only exit at VAL or ATR stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]
    amt    = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    rsi_s  = calc_rsi(closes, rsi_period)
    ema60  = calc_ema(closes, ema_period)
    macd_d = calc_macd(closes)
    rvi_s  = calc_rvi(closes)
    atr_s  = calc_atr(highs, lows, closes, atr_period)
    adx_s  = calc_adx(highs, lows, closes)

    trades, position = [], None
    bars_above_vah = 0
    eod_only = "is_eod" in candles[0]
    for i in range(1, len(candles)):
        vah   = amt["vah"][i];  vah_p = amt["vah"][i - 1]
        val   = amt["val"][i]
        poc   = amt["poc"][i];  poc_p = amt["poc"][i - poc_lookback] if i >= poc_lookback else None
        state = amt["state"][i]
        rsi   = rsi_s[i]
        e60   = ema60[i]
        ml    = macd_d["macd"][i]
        ms    = macd_d["signal"][i]
        rv    = rvi_s[i]
        adx   = adx_s[i]
        if vah is None or vah_p is None or poc is None or val is None:
            continue
        price   = candles[i]["close"]
        date    = candles[i]["date"]
        atr_val = atr_s[i] or 0

        if price > vah:
            bars_above_vah += 1
        else:
            bars_above_vah = 0

        if eod_only and not candles[i].get("is_eod", False):
            continue

        strong_trend = adx is not None and adx > adx_trend_threshold and e60 is not None and price > e60

        if position is None:
            bullish_break  = bars_above_vah >= 2
            poc_rising     = poc_p is not None and poc > poc_p
            in_bull_trend  = rsi is not None and rsi > rsi_bull_threshold
            ema60_bullish  = e60 is not None and price > e60
            if bullish_break and poc_rising and in_bull_trend and ema60_bullish:
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_ema60", "signal": "Bull",
                            "stop_loss": price - atr_mult * atr_val}
            elif (state == "bearish_imbalance"
                  and rv is not None and rv < 35
                  and ml is not None and ml < 0
                  and ms is not None and ms < 0):
                position = {"entry_date": date, "entry_price": price,
                            "strategy": "amt_bull_ema60", "signal": "Bearish_Bounce",
                            "stop_loss": price - atr_mult * atr_val}
        else:
            stop_hit = price <= position["stop_loss"]
            if position["signal"] == "Bearish_Bounce":
                if stop_hit or (rv is not None and rv >= 65):
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
            else:
                exit_level = val if strong_trend else poc
                if stop_hit or price < exit_level:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position = None
    return trades


def _run_amt_orderflow(
    candles,
    period=20, atr_period=14, atr_mult=2.0,
    absorption_threshold=0.2,
    absorption_atr_pct=0.30,
    fb_trail_mult=0.75,
    cum_period=20,
    div_lookback=10,
    vah_mult=1.0,
    downtrend_fallback="rsi",
    rvi_os_threshold=30,
    rvi_ob_threshold=70,
    rvi_trail_mult=1.5,
    rsi_bull_threshold=50,
    use_vah_pullback=True,       # from sector_profile — False for ranging sectors (financial, ETF)
    use_downtrend_fallback=True,
    adx_trend_threshold=25.0,   # Fix 1: suppress fb_trail above this ADX
    dt_fallback_adx_max=22.0,   # Fix 2: suppress Mode C above this ADX
    **_
):
    """
    AMT Orderflow — multi-regime entry strategy.

    Mode A — Absorption (ranging / cheap zone):
        AMT bearish_imbalance + sellers active + price absorbed (not dropping).
    Mode B — VAH Pullback (uptrend continuation):
        Price was above VAH last bar, pulls back into VAH zone, delta > 0.
    Mode C — Downtrend Fallback (bounce at oversold extreme):
        AMT bearish_imbalance + price IS falling (no absorption) +
        RSI or RVI oversold cross (sector-selected via downtrend_fallback param).

    Exit A/B: ATR hard stop | failed-breakout trail | cumulative delta divergence.
    Exit C:   ATR hard stop | RSI overbought cross | RVI overbought trailing stop.
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]

    amt_d = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    atr_s = calc_atr(highs, lows, closes, atr_period)
    of_d  = calc_orderflow_delta(highs, lows, closes, volumes, cum_period=cum_period)
    adx_s = calc_adx(highs, lows, closes, 14)

    rsi_os = 40   # fixed oversold level for RSI fallback entry
    rsi_s  = calc_rsi(closes, 14)
    rvi_s  = calc_rvi(closes, std_period=10, smooth_period=14)

    trades, position = [], None
    fb_trail_stop    = None
    rvi_trail_active = False
    rvi_trail_stop   = None

    for i in range(1, len(candles)):
        vah   = amt_d["vah"][i];   vah_p = amt_d["vah"][i - 1]
        val   = amt_d["val"][i]
        state = amt_d["state"][i]
        delta = of_d["delta"][i]
        cum   = of_d["cum_delta"][i]
        if vah is None or val is None or state is None or delta is None:
            continue

        price      = closes[i]
        prev_price = closes[i - 1]
        date       = candles[i]["date"]
        atr_val    = atr_s[i] or 0
        vol        = volumes[i] or 1

        if position is None:
            # ── Mode A: Absorption at cheap zone ────────────────────────────
            amt_cheap    = (state == "bearish_imbalance") or (price < val)
            sellers_hard = delta < -(absorption_threshold * vol)
            price_held   = (price - prev_price) > -(absorption_atr_pct * atr_val)
            if amt_cheap and sellers_hard and price_held and atr_val > 0:
                position = {
                    "entry_date":  date,
                    "entry_price": price,
                    "strategy":    "amt_orderflow",
                    "signal":      "Absorption",
                    "stop_loss":   price - atr_mult * atr_val,
                }
                fb_trail_stop = None

            # ── Mode B: VAH Pullback (uptrend continuation) ──────────────────
            # Price must have been ABOVE VAH, now pulls back within 0.5 ATR of VAH.
            # State must not be bearish_imbalance (no full reversal underway).
            # Tight tolerance prevents low-vol stocks from flooding with signals.
            elif (use_vah_pullback and vah_p is not None and atr_val > 0
                  and prev_price > vah_p                          # was above VAH last bar
                  and abs(price - vah) <= 0.5 * atr_val           # within 0.5 ATR of VAH
                  and state != "bearish_imbalance"                 # not in full reversal
                  and delta > 0):                                  # buyers active at VAH
                position = {
                    "entry_date":  date,
                    "entry_price": price,
                    "strategy":    "amt_orderflow",
                    "signal":      "VAH_Pullback",
                    "stop_loss":   price - atr_mult * atr_val,
                }
                fb_trail_stop = None

            # ── Mode C: Downtrend Fallback (RSI or RVI oversold cross) ────────
            # Downtrend zone (price below VAL or bearish AMT state) +
            # RSI/RVI cross up from oversold — the cross is the entry filter.
            # Fix 2: suppress in strong trends (ADX >= dt_fallback_adx_max) — bounces in
            # trending downturns fail; only fire in ranging/weak-trend downswings.
            elif use_downtrend_fallback and atr_val > 0:
                adx_now = adx_s[i]
                adx_ok  = adx_now is None or adx_now < dt_fallback_adx_max
                downtrend_zone = (state == "bearish_imbalance") or (price < val)
                if adx_ok and downtrend_zone:
                    fallback_entry = False
                    if downtrend_fallback == "rsi":
                        rs, rs_p = rsi_s[i], rsi_s[i - 1]
                        if rs is not None and rs_p is not None and rs_p < rsi_os and rs >= rsi_os:
                            fallback_entry = True
                    else:
                        rv, rv_p = rvi_s[i], rvi_s[i - 1]
                        if rv is not None and rv_p is not None and rv_p <= rvi_os_threshold and rv > rvi_os_threshold:
                            fallback_entry = True
                    if fallback_entry:
                        position = {
                            "entry_date":  date,
                            "entry_price": price,
                            "strategy":    "amt_orderflow",
                            "signal":      f"DT_{downtrend_fallback.upper()}_Fallback",
                            "stop_loss":   price - 1.5 * atr_val,  # tighter than atr_mult — DT bounces are risky
                        }
                        fb_trail_stop    = None
                        rvi_trail_active = False
                        rvi_trail_stop   = None

        else:
            stop_hit = price <= position["stop_loss"]
            sig      = position.get("signal", "Absorption")

            if sig.startswith("DT_"):
                # ── Exit: Downtrend fallback ─────────────────────────────────
                fallback_exit = False
                if sig == "DT_RSI_Fallback":
                    rs = rsi_s[i]
                    if rs is not None and rs > rsi_bull_threshold:
                        fallback_exit = True
                else:
                    rv = rvi_s[i]
                    if rv is not None and rv >= rvi_ob_threshold and not rvi_trail_active:
                        rvi_trail_active = True
                        rvi_trail_stop   = price - rvi_trail_mult * atr_val
                    if rvi_trail_active:
                        rvi_trail_stop = max(rvi_trail_stop, price - rvi_trail_mult * atr_val)
                        if price <= rvi_trail_stop:
                            fallback_exit = True

                if stop_hit or fallback_exit:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position         = None
                    fb_trail_stop    = None
                    rvi_trail_active = False
                    rvi_trail_stop   = None

            else:
                # ── Exit: Absorption / VAH Pullback ──────────────────────────
                # Fix 1: only set fb_trail in ranging markets; strong trends (ADX > threshold) should ride through false breakouts
                adx_now = adx_s[i]
                if (vah_p is not None and prev_price <= vah_p and price > vah and delta < 0
                        and (adx_now is None or adx_now <= adx_trend_threshold)):
                    fb_trail_stop = price - fb_trail_mult * atr_val

                if fb_trail_stop is not None:
                    fb_trail_stop = max(fb_trail_stop, price - fb_trail_mult * atr_val)

                fb_hit = fb_trail_stop is not None and price <= fb_trail_stop

                dist_exit = False
                if cum is not None and i >= div_lookback:
                    cum_prev   = of_d["cum_delta"][i - div_lookback]
                    price_high = price >= max(closes[i - div_lookback:i + 1])
                    if price_high and cum_prev is not None and cum < cum_prev:
                        dist_exit = True

                if stop_hit or fb_hit or dist_exit:
                    trades.append({**position, "exit_date": date, "exit_price": price})
                    position      = None
                    fb_trail_stop = None

    return trades


def _run_trend_regime_flow(
    candles,
    atr_period=14, atr_mult=2.0, period=20,
    adx_trend_threshold=25.0,
    rsi_bull_threshold=50.0,
    rvi_os_threshold=30.0, rvi_ob_threshold=70.0, rvi_trail_mult=1.5,
    vah_mult=1.0,
    absorption_threshold=0.20, absorption_atr_pct=0.30,
    uptrend_entry="ema_pullback",
    downtrend_entry="rsi_bounce",
    sideways_entry="amt_absorption",
    **_
):
    """
    Trend Regime Flow — three-regime strategy driven by ADX + DI+/DI-.

    Regime detection (per bar):
      UPTREND   : ADX > adx_trend_threshold AND DI+ > DI-
      DOWNTREND : ADX > adx_trend_threshold AND DI- > DI+
      SIDEWAYS  : ADX <= adx_trend_threshold

    Entry methods (sector-adaptive via sector_profile):
      Uptrend   — ema_pullback | macd_bull | vah_pullback
      Downtrend — rsi_bounce   | rvi_bounce
      Sideways  — amt_absorption | bollinger_lower

    Exit: ATR hard stop | RSI overbought | DI trend-flip (uptrend entries only)
    """
    closes  = [c["close"]  for c in candles]
    highs   = [c["high"]   for c in candles]
    lows    = [c["low"]    for c in candles]
    volumes = [c["volume"] for c in candles]

    adx_d   = calc_adx_with_di(highs, lows, closes, 14)
    atr_s   = calc_atr(highs, lows, closes, atr_period)
    rsi_s   = calc_rsi(closes, 14)
    rvi_s   = calc_rvi(closes, std_period=10, smooth_period=14)
    ema20_s = calc_ema(closes, 20)
    macd_d  = calc_macd(closes)
    sma20_s = calc_sma(closes, 20)
    amt_d   = calc_amt(closes, highs, lows, volumes, period, vah_mult=vah_mult)
    of_d    = calc_orderflow_delta(highs, lows, closes, volumes, cum_period=period)

    trades, position = [], None

    for i in range(1, len(candles)):
        adx_val  = adx_d["adx"][i]
        di_plus  = adx_d["plus_di"][i]
        di_minus = adx_d["minus_di"][i]
        if adx_val is None or di_plus is None or di_minus is None:
            continue

        # ── Regime classification ──────────────────────────────────────────────
        if adx_val > adx_trend_threshold:
            regime = "uptrend" if di_plus > di_minus else "downtrend"
        else:
            regime = "sideways"

        price     = closes[i]
        prev_price = closes[i - 1]
        atr_val   = atr_s[i] or 0
        date      = candles[i]["date"]
        vol       = volumes[i] or 1
        if atr_val == 0:
            continue

        if position is None:
            stop    = price - atr_mult * atr_val
            entered = False
            sig     = ""

            if regime == "uptrend":
                if uptrend_entry == "ema_pullback":
                    ema = ema20_s[i]
                    rsi = rsi_s[i]
                    if (ema is not None and rsi is not None
                            and price > ema
                            and abs(price - ema) <= atr_val
                            and rsi > rsi_bull_threshold):
                        entered = True; sig = "UT_EMA_Pullback"
                elif uptrend_entry == "macd_bull":
                    h  = macd_d["histogram"][i]
                    hp = macd_d["histogram"][i - 1]
                    if h is not None and hp is not None and hp < 0 and h >= 0:
                        entered = True; sig = "UT_MACD_Bull"
                elif uptrend_entry == "vah_pullback":
                    vah   = amt_d["vah"][i]
                    vah_p = amt_d["vah"][i - 1]
                    delta = of_d["delta"][i]
                    state = amt_d["state"][i]
                    if (vah is not None and vah_p is not None
                            and prev_price > vah_p
                            and abs(price - vah) <= 0.5 * atr_val
                            and state != "bearish_imbalance"
                            and delta is not None and delta > 0):
                        entered = True; sig = "UT_VAH_Pullback"

            elif regime == "downtrend":
                if downtrend_entry == "rsi_bounce":
                    rs  = rsi_s[i]
                    rsp = rsi_s[i - 1]
                    if rs is not None and rsp is not None and rsp < 40 and rs >= 40:
                        entered = True; sig = "DT_RSI_Bounce"
                elif downtrend_entry == "rvi_bounce":
                    rv  = rvi_s[i]
                    rvp = rvi_s[i - 1]
                    if (rv is not None and rvp is not None
                            and rvp <= rvi_os_threshold and rv > rvi_os_threshold):
                        entered = True; sig = "DT_RVI_Bounce"

            else:  # sideways
                if sideways_entry == "amt_absorption":
                    state = amt_d["state"][i]
                    val   = amt_d["val"][i]
                    delta = of_d["delta"][i]
                    if val is not None and delta is not None:
                        cheap = (state == "bearish_imbalance") or (price < val)
                        held  = (price - prev_price) > -(absorption_atr_pct * atr_val)
                        if cheap and delta < -(absorption_threshold * vol) and held:
                            entered = True; sig = "SW_Absorption"
                elif sideways_entry == "bollinger_lower":
                    sma = sma20_s[i]
                    rsi = rsi_s[i]
                    if sma is not None and rsi is not None and i >= 20:
                        window = closes[i - 19: i + 1]
                        std = statistics.stdev(window) if len(window) >= 2 else 0
                        if std > 0:
                            lower_bb = sma - 2 * std
                            if price <= lower_bb and rsi < 40:
                                entered = True; sig = "SW_BB_Lower"

            if entered:
                position = {
                    "entry_date":  date,
                    "entry_price": price,
                    "strategy":    "trend_regime_flow",
                    "signal":      sig,
                    "stop_loss":   stop,
                }

        else:
            stop_hit   = price <= position["stop_loss"]
            entry_sig  = position.get("signal", "")
            exit_trade = False

            rsi    = rsi_s[i]
            rsi_ob = rsi is not None and rsi > rsi_bull_threshold + 20

            if entry_sig.startswith("UT_"):
                # Trend flip: DI- takes control while ADX still confirms trend
                trend_flip = adx_val > adx_trend_threshold and di_minus > di_plus
                exit_trade = stop_hit or trend_flip or rsi_ob
            elif entry_sig == "DT_RVI_Bounce":
                rv = rvi_s[i]
                rvi_ob = rv is not None and rv >= rvi_ob_threshold
                exit_trade = stop_hit or rvi_ob or rsi_ob
            else:
                exit_trade = stop_hit or rsi_ob

            if exit_trade:
                trades.append({**position, "exit_date": date, "exit_price": price})
                position = None

    return trades


_STRATEGY_MAP = {
    "rsi":        _run_rsi,
    "bollinger":  _run_bollinger,
    "ema_cross":  _run_ema_cross,
    "supertrend": _run_supertrend,
    "rvi":        _run_rvi,
    "macd_slope": _run_macd_slope,
    "amt":        _run_amt,
    "amt_rvi":    _run_amt_rvi,
    "amt_bull":        _run_amt_bull,
    "amt_bull_macd":   _run_amt_bull_macd,
    "amt_bull_rvol":   _run_amt_bull_rvol,
    "amt_bull_ema60":  _run_amt_bull_ema60,
    "amt_orderflow":      _run_amt_orderflow,
    "trend_regime_flow":  _run_trend_regime_flow,
}


# ─── Transaction Costs ────────────────────────────────────────────────────────

def _apply_costs(trades: list[dict], commission_pct: float, slippage_pct: float) -> list[dict]:
    total_cost_pct = (commission_pct + slippage_pct) * 2
    result = []
    for t in trades:
        gross = (t["exit_price"] - t["entry_price"]) / t["entry_price"] * 100
        net   = round(gross - total_cost_pct, 3)
        result.append({**t, "return_pct": net, "gross_return_pct": round(gross, 3),
                        "cost_pct": round(-total_cost_pct, 3)})
    return result


# ─── Trade Log & Equity Curve ─────────────────────────────────────────────────

def _build_trade_log(trades: list[dict], initial_capital: float) -> list[dict]:
    """Full per-trade log with holding days, running capital, cumulative return."""
    capital = initial_capital
    log = []
    for i, t in enumerate(trades):
        capital_before = capital
        capital *= (1 + t["return_pct"] / 100)
        cum_return = round((capital - initial_capital) / initial_capital * 100, 2)
        try:
            entry_dt     = datetime.fromisoformat(t["entry_date"].replace(" ", "T"))
            exit_dt      = datetime.fromisoformat(t["exit_date"].replace(" ", "T"))
            holding_days = max(1, (exit_dt - entry_dt).days)
        except Exception:
            holding_days = None
        log.append({
            "trade_no":              i + 1,
            "entry_date":            t["entry_date"],
            "entry_price":           t["entry_price"],
            "exit_date":             t["exit_date"],
            "exit_price":            t["exit_price"],
            "holding_days":          holding_days,
            "return_pct":            t["return_pct"],
            "gross_return_pct":      t.get("gross_return_pct", t["return_pct"]),
            "cost_pct":              t.get("cost_pct", 0),
            "capital_before":        round(capital_before, 2),
            "capital_after":         round(capital, 2),
            "cumulative_return_pct": cum_return,
        })
    return log


def _build_equity_curve(trades: list[dict], initial_capital: float) -> list[dict]:
    """Equity curve: capital + drawdown at each trade exit."""
    capital = initial_capital
    peak    = capital
    curve   = [{"date": "start", "equity": round(capital, 2), "drawdown_pct": 0.0}]
    for t in trades:
        capital *= (1 + t["return_pct"] / 100)
        peak     = max(peak, capital)
        dd       = round((peak - capital) / peak * 100, 2)
        curve.append({
            "date":         t["exit_date"],
            "equity":       round(capital, 2),
            "drawdown_pct": -dd,
        })
    return curve


# ─── Metrics ──────────────────────────────────────────────────────────────────

def _calc_metrics(trades: list[dict], initial_capital: float, interval: str = "1d") -> dict:
    empty = {
        "total_trades": 0, "win_rate_pct": 0, "winning_trades": 0, "losing_trades": 0,
        "total_return_pct": 0, "final_capital": initial_capital,
        "avg_gain_pct": 0, "avg_loss_pct": 0, "max_drawdown_pct": 0,
        "profit_factor": 0, "sharpe_ratio": 0, "calmar_ratio": 0,
        "expectancy_pct": 0, "best_trade": None, "worst_trade": None,
    }
    if not trades:
        return empty

    winners = [t for t in trades if t["return_pct"] > 0]
    losers  = [t for t in trades if t["return_pct"] <= 0]

    capital = initial_capital
    peak    = capital
    max_dd  = 0.0
    returns = []
    for t in trades:
        r = t["return_pct"] / 100
        capital *= (1 + r)
        returns.append(r)
        peak   = max(peak, capital)
        max_dd = max(max_dd, (peak - capital) / peak * 100)

    total_return  = (capital - initial_capital) / initial_capital * 100
    avg_gain      = sum(t["return_pct"] for t in winners) / len(winners) if winners else 0
    avg_loss      = sum(t["return_pct"] for t in losers)  / len(losers)  if losers  else 0
    gp            = sum(t["return_pct"] for t in winners)
    gl            = abs(sum(t["return_pct"] for t in losers))
    profit_factor = round(gp / gl, 2) if gl > 0 else float("inf")

    ann  = _ANNUALIZATION.get(interval, 252)
    sharpe = 0.0
    if len(returns) > 1:
        mean_r = statistics.mean(returns)
        std_r  = statistics.stdev(returns)
        if std_r > 0:
            sharpe = round((mean_r - 0.04 / ann) / std_r * math.sqrt(ann), 2)

    calmar = round(total_return / max_dd, 2) if max_dd > 0 else 0.0

    wr         = len(winners) / len(trades)
    expectancy = round(wr * avg_gain + (1 - wr) * avg_loss, 2)
    best       = max(trades, key=lambda t: t["return_pct"])
    worst      = min(trades, key=lambda t: t["return_pct"])

    return {
        "total_trades":     len(trades),
        "winning_trades":   len(winners),
        "losing_trades":    len(losers),
        "win_rate_pct":     round(wr * 100, 1),
        "final_capital":    round(capital, 2),
        "total_return_pct": round(total_return, 2),
        "avg_gain_pct":     round(avg_gain, 2),
        "avg_loss_pct":     round(avg_loss, 2),
        "max_drawdown_pct": round(-max_dd, 2),
        "profit_factor":    profit_factor,
        "sharpe_ratio":     sharpe,
        "calmar_ratio":     calmar,
        "expectancy_pct":   expectancy,
        "best_trade":       {k: best[k]  for k in ("entry_date", "exit_date", "return_pct")},
        "worst_trade":      {k: worst[k] for k in ("entry_date", "exit_date", "return_pct")},
    }


def _detect_regime(candles: list[dict], adx_period: int = 14, adx_threshold: float = 25.0) -> dict:
    """
    Classify the market regime for a candle series using ADX.

    Returns:
        regime:                 "trending" or "ranging"
        adx:                    Latest ADX value (None if insufficient data)
        recommended_strategies: List of strategy keys suited to this regime
    """
    highs  = [c["high"]  for c in candles]
    lows   = [c["low"]   for c in candles]
    closes = [c["close"] for c in candles]
    adx_series = calc_adx(highs, lows, closes, adx_period)
    adx_val = next((v for v in reversed(adx_series) if v is not None), None)

    if adx_val is not None and adx_val > adx_threshold:
        regime = "trending"
        recommended = ["supertrend", "amt_bull", "amt_bull_macd", "amt_bull_rvol", "amt_bull_ema60", "macd_slope"]
    else:
        regime = "ranging"
        recommended = ["rsi", "bollinger", "rvi", "amt_orderflow"]

    return {
        "regime":                 regime,
        "adx":                    round(adx_val, 2) if adx_val is not None else None,
        "recommended_strategies": recommended,
    }


def _buy_and_hold_return(candles: list[dict]) -> float:
    if len(candles) < 2:
        return 0.0
    return round((candles[-1]["close"] - candles[0]["close"]) / candles[0]["close"] * 100, 2)


# ─── Public API: run_backtest ─────────────────────────────────────────────────

def run_backtest(
    symbol: str,
    strategy: str,
    period: str = "1y",
    initial_capital: float = 10_000.0,
    commission_pct: float = 0.1,
    slippage_pct: float = 0.05,
    interval: str = "1d",
    include_trade_log: bool = False,
    include_equity_curve: bool = False,
) -> dict:
    strategy = strategy.lower().strip()
    period   = period.lower().strip()
    interval = interval.lower().strip()

    if strategy not in _STRATEGY_MAP:
        return {"error": f"Unknown strategy '{strategy}'. Choose: {', '.join(_STRATEGY_MAP)}"}
    if period not in _VALID_PERIODS:
        return {"error": f"Invalid period '{period}'. Choose: {', '.join(_VALID_PERIODS)}"}
    if interval not in _VALID_INTERVALS:
        return {"error": f"Invalid interval '{interval}'. Choose: 1d or 1h"}

    try:
        candles = _fetch_ohlcv(symbol, period, interval)
    except Exception as e:
        return {"error": f"Failed to fetch data for '{symbol}': {e}"}

    min_bars = 30 if interval == "1d" else 100
    if len(candles) < min_bars:
        return {"error": f"Not enough data ({len(candles)} bars). Try a longer period."}

    sym_params = _get_symbol_params(symbol)
    raw_trades = _STRATEGY_MAP[strategy](candles, **sym_params)
    trades     = _apply_costs(raw_trades, commission_pct, slippage_pct)
    metrics    = _calc_metrics(trades, initial_capital, interval)
    bnh        = _buy_and_hold_return(candles)

    result = {
        "symbol":                  symbol.upper(),
        "strategy":                strategy,
        "strategy_label":          _STRATEGY_LABELS[strategy],
        "period":                  period,
        "interval":                interval,
        "timeframe":               "Hourly (1h)" if interval == "1h" else "Daily (1d)",
        "candles_analyzed":        len(candles),
        "date_from":               candles[0]["date"],
        "date_to":                 candles[-1]["date"],
        "initial_capital":         round(initial_capital, 2),
        "commission_pct":          commission_pct,
        "slippage_pct":            slippage_pct,
        **metrics,
        "buy_and_hold_return_pct": bnh,
        "vs_buy_and_hold_pct":     round(metrics["total_return_pct"] - bnh, 2),
        "recent_trades":           trades[-5:],
        "data_source":             "Yahoo Finance",
        "disclaimer":              "Past performance does not guarantee future results. For educational use only.",
        "timestamp":               datetime.now(timezone.utc).isoformat(),
    }

    if include_trade_log:
        result["trade_log"] = _build_trade_log(trades, initial_capital)

    if include_equity_curve:
        result["equity_curve"] = _build_equity_curve(trades, initial_capital)

    return result


# ─── Public API: compare_strategies ──────────────────────────────────────────

def compare_strategies(
    symbol: str,
    period: str = "1y",
    initial_capital: float = 10_000.0,
    commission_pct: float = 0.1,
    slippage_pct: float = 0.05,
    interval: str = "1d",
) -> dict:
    """Run all strategies on one symbol using daily (1d) candles."""
    interval = interval.lower().strip()
    if interval not in _VALID_INTERVALS:
        return {"error": f"Invalid interval '{interval}'. Choose: 1d or 1h"}

    try:
        candles_1d = _fetch_ohlcv(symbol, period, "1d")
    except Exception as e:
        return {"error": f"Failed to fetch data for '{symbol}': {e}"}

    if len(candles_1d) < 30:
        return {"error": f"Not enough data ({len(candles_1d)} bars)."}

    sym_params = _get_symbol_params(symbol)
    results = []
    for strat, fn in _STRATEGY_MAP.items():
        raw    = fn(candles_1d, **sym_params)
        trades = _apply_costs(raw, commission_pct, slippage_pct)
        m      = _calc_metrics(trades, initial_capital, "1d")
        results.append({
            "strategy":         strat,
            "strategy_label":   _STRATEGY_LABELS[strat],
            "total_return_pct": m["total_return_pct"],
            "win_rate_pct":     m["win_rate_pct"],
            "total_trades":     m["total_trades"],
            "profit_factor":    m["profit_factor"],
            "sharpe_ratio":     m["sharpe_ratio"],
            "calmar_ratio":     m["calmar_ratio"],
            "max_drawdown_pct": m["max_drawdown_pct"],
            "expectancy_pct":   m["expectancy_pct"],
        })

    results.sort(key=lambda x: x["total_return_pct"], reverse=True)
    for i, r in enumerate(results):
        r["rank"] = i + 1

    bnh     = _buy_and_hold_return(candles_1d)
    regime  = _detect_regime(candles_1d, adx_threshold=sym_params["adx_trend_threshold"])
    profile = _SYMBOL_PROFILES.get(symbol.upper(), {})

    return {
        "symbol":                  symbol.upper(),
        "period":                  period,
        "interval":                "1d",
        "timeframe":               "Daily (1d)",
        "sector":                  profile.get("sector", "unknown"),
        "cap_tier":                profile.get("cap_tier", "unknown"),
        "vol_tier":                profile.get("vol_tier", "unknown"),
        "atr_mult_used":           sym_params["atr_mult"],
        "rvi_os_threshold":        sym_params["rvi_os_threshold"],
        "rvi_trail_mult":          sym_params["rvi_trail_mult"],
        "candles_analyzed":        len(candles_1d),
        "date_from":               candles_1d[0]["date"],
        "date_to":                 candles_1d[-1]["date"],
        "initial_capital":         round(initial_capital, 2),
        "commission_pct":          commission_pct,
        "slippage_pct":            slippage_pct,
        "buy_and_hold_return_pct": bnh,
        "market_regime":           regime["regime"],
        "adx":                     regime["adx"],
        "recommended_strategies":  regime["recommended_strategies"],
        "winner":                  results[0]["strategy"] if results else None,
        "ranking":                 results,
        "disclaimer":              "Past performance does not guarantee future results.",
        "timestamp":               datetime.now(timezone.utc).isoformat(),
    }


# ─── Public API: walk_forward_backtest ────────────────────────────────────────

def walk_forward_backtest(
    symbol: str,
    strategy: str,
    period: str = "2y",
    initial_capital: float = 10_000.0,
    commission_pct: float = 0.1,
    slippage_pct: float = 0.05,
    n_splits: int = 3,
    train_ratio: float = 0.7,
    interval: str = "1d",
) -> dict:
    """
    Walk-forward backtesting — detect overfitting via train/test splits.

    Splits full history into n_splits folds. Each fold:
      - Train (70%): in-sample strategy simulation
      - Test  (30%): out-of-sample forward validation

    Robustness score (test_return / train_return):
      >= 0.8  → ROBUST    (no overfitting)
      >= 0.5  → MODERATE  (some degradation)
      >= 0.2  → WEAK      (likely overfitted)
      < 0.2   → OVERFITTED (do not trade live)
    """
    strategy = strategy.lower().strip()
    period   = period.lower().strip()
    interval = interval.lower().strip()

    if strategy not in _STRATEGY_MAP:
        return {"error": f"Unknown strategy '{strategy}'. Choose: {', '.join(_STRATEGY_MAP)}"}
    if period not in _VALID_PERIODS:
        return {"error": f"Invalid period '{period}'. Choose: {', '.join(_VALID_PERIODS)}"}
    if interval not in _VALID_INTERVALS:
        return {"error": f"Invalid interval '{interval}'. Choose: 1d or 1h"}
    if not (2 <= n_splits <= 10):
        return {"error": "n_splits must be between 2 and 10"}
    if not (0.5 <= train_ratio <= 0.9):
        return {"error": "train_ratio must be between 0.5 and 0.9"}

    try:
        candles = _fetch_ohlcv(symbol, period, interval)
    except Exception as e:
        return {"error": f"Failed to fetch data for '{symbol}': {e}"}

    min_bars = max(60, n_splits * 20)
    if len(candles) < min_bars:
        return {"error": f"Not enough data ({len(candles)} bars) for {n_splits} splits. Try longer period."}

    fn        = _STRATEGY_MAP[strategy]
    fold_size = len(candles) // n_splits

    folds: list[dict]   = []
    all_test_trades: list[dict] = []

    for fold_i in range(n_splits):
        start  = fold_i * fold_size
        end    = (start + fold_size) if fold_i < n_splits - 1 else len(candles)
        window = candles[start:end]
        split  = int(len(window) * train_ratio)

        train_c = window[:split]
        test_c  = window[split:]

        if len(train_c) < 20 or len(test_c) < 5:
            continue

        train_t = _apply_costs(fn(train_c), commission_pct, slippage_pct)
        test_t  = _apply_costs(fn(test_c),  commission_pct, slippage_pct)
        train_m = _calc_metrics(train_t, initial_capital, interval)
        test_m  = _calc_metrics(test_t,  initial_capital, interval)

        all_test_trades.extend(test_t)

        tr, te = train_m["total_return_pct"], test_m["total_return_pct"]
        if tr == 0:
            fold_rob = 1.0 if te == 0 else 0.0
        elif tr < 0 and te < 0:
            fold_rob = round(min(te / tr, 2.0), 2)
        elif tr < 0:
            fold_rob = 0.0
        else:
            fold_rob = round(max(min(te / tr, 2.0), -1.0), 2)

        folds.append({
            "fold":                  fold_i + 1,
            "train_from":            train_c[0]["date"],
            "train_to":              train_c[-1]["date"],
            "train_candles":         len(train_c),
            "train_return_pct":      train_m["total_return_pct"],
            "train_trades":          train_m["total_trades"],
            "train_sharpe":          train_m["sharpe_ratio"],
            "test_from":             test_c[0]["date"],
            "test_to":               test_c[-1]["date"],
            "test_candles":          len(test_c),
            "test_return_pct":       test_m["total_return_pct"],
            "test_trades":           test_m["total_trades"],
            "test_sharpe":           test_m["sharpe_ratio"],
            "fold_robustness_score": fold_rob,
        })

    if not folds:
        return {"error": "Could not generate any valid folds. Try a longer period or fewer splits."}

    avg_train  = round(statistics.mean(f["train_return_pct"] for f in folds), 2)
    avg_test   = round(statistics.mean(f["test_return_pct"]  for f in folds), 2)
    avg_robust = round(statistics.mean(f["fold_robustness_score"] for f in folds), 2)
    oos_m      = _calc_metrics(all_test_trades, initial_capital, interval)

    if avg_robust >= 0.8:
        verdict = "ROBUST — strategy performs consistently in-sample and out-of-sample"
    elif avg_robust >= 0.5:
        verdict = "MODERATE — some degradation out-of-sample, use with caution"
    elif avg_robust >= 0.2:
        verdict = "WEAK — significant out-of-sample degradation, likely overfitted"
    else:
        verdict = "OVERFITTED — strategy fails out-of-sample, do not trade live"

    return {
        "symbol":                  symbol.upper(),
        "strategy":                strategy,
        "strategy_label":          _STRATEGY_LABELS[strategy],
        "period":                  period,
        "interval":                interval,
        "timeframe":               "Hourly (1h)" if interval == "1h" else "Daily (1d)",
        "total_candles":           len(candles),
        "n_splits":                n_splits,
        "train_ratio":             train_ratio,
        "date_from":               candles[0]["date"],
        "date_to":                 candles[-1]["date"],
        "avg_train_return_pct":    avg_train,
        "avg_test_return_pct":     avg_test,
        "robustness_score":        avg_robust,
        "verdict":                 verdict,
        "oos_total_trades":        oos_m["total_trades"],
        "oos_win_rate_pct":        oos_m["win_rate_pct"],
        "oos_sharpe_ratio":        oos_m["sharpe_ratio"],
        "oos_max_drawdown_pct":    oos_m["max_drawdown_pct"],
        "oos_total_return_pct":    oos_m["total_return_pct"],
        "buy_and_hold_return_pct": _buy_and_hold_return(candles),
        "folds":                   folds,
        "initial_capital":         round(initial_capital, 2),
        "commission_pct":          commission_pct,
        "slippage_pct":            slippage_pct,
        "data_source":             "Yahoo Finance",
        "disclaimer":              "Past performance does not guarantee future results. For educational use only.",
        "timestamp":               datetime.now(timezone.utc).isoformat(),
    }
