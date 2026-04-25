"""
Technical Indicators Calculator — pure Python stdlib, zero dependencies.

All functions take a list of float closing prices (or OHLCV dicts)
and return computed indicator values.

Indicators:
  - EMA, SMA
  - RSI (Wilder's smoothing)
  - Bollinger Bands
  - MACD
  - ATR (Average True Range)
  - Supertrend
  - Donchian Channel
  - ADX (Average Directional Index)
  - RVI (Relative Volatility Index)
  - Slope (linear regression slope)
"""
from __future__ import annotations

import math
from typing import Optional


# ─── EMA ──────────────────────────────────────────────────────────────────────

def calc_ema(closes: list[float], period: int) -> list[Optional[float]]:
    """Exponential Moving Average. First (period-1) values are None."""
    result: list[Optional[float]] = [None] * len(closes)
    if len(closes) < period:
        return result
    k = 2 / (period + 1)
    # seed with SMA
    sma = sum(closes[:period]) / period
    result[period - 1] = sma
    for i in range(period, len(closes)):
        result[i] = closes[i] * k + result[i - 1] * (1 - k)
    return result


# ─── SMA ──────────────────────────────────────────────────────────────────────

def calc_sma(closes: list[float], period: int) -> list[Optional[float]]:
    """Simple Moving Average."""
    result: list[Optional[float]] = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        result[i] = sum(closes[i - period + 1 : i + 1]) / period
    return result


# ─── RSI ──────────────────────────────────────────────────────────────────────

def calc_rsi(closes: list[float], period: int = 14) -> list[Optional[float]]:
    """
    Relative Strength Index (Wilder's smoothing).
    First (period) values are None.
    """
    result: list[Optional[float]] = [None] * len(closes)
    if len(closes) < period + 1:
        return result

    gains, losses = [], []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    if avg_loss == 0:
        result[period] = 100.0
    else:
        rs = avg_gain / avg_loss
        result[period] = 100 - (100 / (1 + rs))

    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0)
        loss = max(-diff, 0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            result[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            result[i] = 100 - (100 / (1 + rs))

    return result


# ─── Bollinger Bands ──────────────────────────────────────────────────────────

def calc_bollinger(
    closes: list[float], period: int = 20, std_mult: float = 2.0
) -> dict[str, list[Optional[float]]]:
    """
    Bollinger Bands.
    Returns dict with 'upper', 'middle' (SMA), 'lower' lists.
    """
    middle = calc_sma(closes, period)
    upper: list[Optional[float]] = [None] * len(closes)
    lower: list[Optional[float]] = [None] * len(closes)

    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1 : i + 1]
        mean = middle[i]
        variance = sum((x - mean) ** 2 for x in window) / period
        std = math.sqrt(variance)
        upper[i] = mean + std_mult * std
        lower[i] = mean - std_mult * std

    return {"upper": upper, "middle": middle, "lower": lower}


# ─── MACD ─────────────────────────────────────────────────────────────────────

def calc_macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> dict[str, list[Optional[float]]]:
    """
    MACD = EMA(fast) - EMA(slow).
    Signal = EMA(MACD, signal_period).
    Histogram = MACD - Signal.
    """
    ema_fast = calc_ema(closes, fast)
    ema_slow = calc_ema(closes, slow)

    n = len(closes)
    macd_line: list[Optional[float]] = [None] * n
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line[i] = ema_fast[i] - ema_slow[i]

    # Signal line = EMA of MACD line (only over non-None values)
    signal_line: list[Optional[float]] = [None] * n
    histogram: list[Optional[float]] = [None] * n

    # Find first valid macd index
    macd_values = [(i, v) for i, v in enumerate(macd_line) if v is not None]
    if len(macd_values) >= signal:
        # Compute EMA of macd values
        start_idx = macd_values[0][0]
        macd_only = [v for _, v in macd_values]
        sig_ema = calc_ema(macd_only, signal)
        for j, (orig_i, _) in enumerate(macd_values):
            if sig_ema[j] is not None:
                signal_line[orig_i] = sig_ema[j]
                histogram[orig_i] = macd_line[orig_i] - sig_ema[j]

    return {"macd": macd_line, "signal": signal_line, "histogram": histogram}


# ─── ATR (Average True Range) ─────────────────────────────────────────────────

def calc_atr(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> list[Optional[float]]:
    """
    Average True Range — measures market volatility.
    True Range = max(H-L, |H-prevC|, |L-prevC|)
    ATR = Wilder's smoothed average of TR.
    """
    n = len(closes)
    result: list[Optional[float]] = [None] * n
    if n < period + 1:
        return result

    trs = []
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)

    # Seed with simple average
    atr = sum(trs[:period]) / period
    result[period] = atr
    for i in range(period + 1, n):
        atr = (atr * (period - 1) + trs[i - 1]) / period
        result[i] = atr

    return result


# ─── Supertrend ───────────────────────────────────────────────────────────────

def calc_supertrend(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    atr_period: int = 10,
    multiplier: float = 3.0,
) -> dict[str, list]:
    """
    Supertrend indicator.
    Returns dict with:
      'direction': 1 (bullish) or -1 (bearish) per candle (None before warmup)
      'upper': upper band values
      'lower': lower band values
    """
    n = len(closes)
    atr = calc_atr(highs, lows, closes, atr_period)

    direction: list[Optional[int]] = [None] * n
    upper: list[Optional[float]] = [None] * n
    lower: list[Optional[float]] = [None] * n

    # prev values for smoothing
    prev_upper = None
    prev_lower = None
    prev_dir   = None

    for i in range(1, n):
        if atr[i] is None:
            continue

        hl2  = (highs[i] + lows[i]) / 2.0
        u    = hl2 + multiplier * atr[i]
        l    = hl2 - multiplier * atr[i]

        # Adjust bands to avoid widening
        if prev_upper is not None:
            u = min(u, prev_upper) if closes[i - 1] < prev_upper else u
            l = max(l, prev_lower) if closes[i - 1] > prev_lower else l

        upper[i] = u
        lower[i] = l

        # Determine direction
        if prev_dir is None:
            direction[i] = 1 if closes[i] > u else -1
        elif prev_dir == 1:
            direction[i] = 1 if closes[i] >= l else -1
        else:
            direction[i] = -1 if closes[i] <= u else 1

        prev_upper = u
        prev_lower = l
        prev_dir   = direction[i]

    return {"direction": direction, "upper": upper, "lower": lower}


# ─── Donchian Channel ─────────────────────────────────────────────────────────

def calc_donchian(
    highs: list[float], lows: list[float], period: int = 20
) -> dict[str, list[Optional[float]]]:
    """
    Donchian Channel.
    Returns dict with 'upper' (highest high), 'lower' (lowest low), 'middle'.
    """
    n = len(highs)
    upper: list[Optional[float]] = [None] * n
    lower: list[Optional[float]] = [None] * n
    middle: list[Optional[float]] = [None] * n

    for i in range(period - 1, n):
        u = max(highs[i - period + 1 : i + 1])
        l = min(lows[i - period + 1 : i + 1])
        upper[i]  = u
        lower[i]  = l
        middle[i] = (u + l) / 2

    return {"upper": upper, "lower": lower, "middle": middle}


# ─── Relative Volatility Index (RVI) ─────────────────────────────────────────

def calc_rvi(
    closes: list[float],
    std_period: int = 10,
    smooth_period: int = 14,
) -> list[Optional[float]]:
    """
    Relative Volatility Index (Donald Dorsey) — full series.

    Like RSI but uses standard deviation of price changes instead of
    absolute price changes as the momentum measure.

    Steps:
      1. Compute rolling StdDev of closes over std_period.
      2. If close > prev_close: up_vol = std, down_vol = 0; else reversed.
      3. Smooth up/down vols with EMA(smooth_period).
      4. RVI = 100 * ema_up / (ema_up + ema_down)

    Returns a list aligned with `closes` (None for warmup bars).
    The list length equals len(closes).
    """
    n = len(closes)
    result: list[Optional[float]] = [None] * n
    min_required = std_period + smooth_period
    if n < min_required:
        return result

    # Step 1 & 2: compute up/down volatility series starting at index std_period
    up_vols: list[float] = []
    down_vols: list[float] = []

    for i in range(std_period, n):
        window = closes[i - std_period : i]
        mean = sum(window) / std_period
        variance = sum((x - mean) ** 2 for x in window) / std_period
        std = math.sqrt(variance)

        if closes[i] > closes[i - 1]:
            up_vols.append(std)
            down_vols.append(0.0)
        else:
            up_vols.append(0.0)
            down_vols.append(std)

    if len(up_vols) < smooth_period:
        return result

    # Step 3: smooth with EMA
    ema_up_series = calc_ema(up_vols, smooth_period)
    ema_down_series = calc_ema(down_vols, smooth_period)

    # Step 4: map back to original index space
    # up_vols[0] corresponds to closes[std_period], so offset = std_period
    for j in range(len(ema_up_series)):
        eu = ema_up_series[j]
        ed = ema_down_series[j]
        if eu is not None and ed is not None:
            denom = eu + ed
            orig_idx = std_period + j
            if orig_idx < n:
                result[orig_idx] = 50.0 if denom == 0 else 100.0 * eu / denom

    return result


def calc_rvi_trend(rvi_series: list[Optional[float]], window: int = 3) -> str:
    """
    Classify the recent RVI trend using the last `window` valid values.

    Returns one of:
      "Super Uptrend"   — RVI consistently rising  (attention: approaching OB)
      "Super Downtrend" — RVI consistently falling (attention: approaching OS)
      "Rising"          — generally rising but not strictly monotonic
      "Falling"         — generally falling but not strictly monotonic
      "Flat"            — no clear direction
      "Insufficient data"
    """
    vals = [v for v in rvi_series if v is not None]
    if len(vals) < window:
        return "Insufficient data"

    recent = vals[-window:]

    # Strict monotonic check
    strictly_up = all(recent[i] < recent[i + 1] for i in range(len(recent) - 1))
    strictly_down = all(recent[i] > recent[i + 1] for i in range(len(recent) - 1))

    if strictly_up:
        return "Super Uptrend"
    if strictly_down:
        return "Super Downtrend"

    # Soft direction via first vs last
    slope = recent[-1] - recent[0]
    if slope > 2:
        return "Rising"
    if slope < -2:
        return "Falling"
    return "Flat"


# ─── Linear Regression Slope ─────────────────────────────────────────────────

def calc_slope(values: list[float]) -> float:
    """
    Compute the linear regression slope (m) for a short series of values.

    Uses the least-squares formula:
      m = (n*Σ(x*y) - Σx*Σy) / (n*Σ(x²) - (Σx)²)

    where x = [0, 1, 2, ...] (time index) and y = values.

    Returns 0.0 if fewer than 2 values or denominator is zero.
    """
    n = len(values)
    if n < 2:
        return 0.0

    sum_x = n * (n - 1) / 2          # Σ x
    sum_x2 = n * (n - 1) * (2 * n - 1) / 6  # Σ x²
    sum_y = sum(values)
    sum_xy = sum(i * v for i, v in enumerate(values))

    denom = n * sum_x2 - sum_x ** 2
    if denom == 0:
        return 0.0
    return (n * sum_xy - sum_x * sum_y) / denom


def calc_adx(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 14,
) -> list[Optional[float]]:
    """
    Average Directional Index (Wilder's) — measures trend strength, not direction.

    ADX > 25: trending market (favour trend-following strategies)
    ADX <= 25: ranging market (favour mean-reversion strategies)

    Returns a list aligned with `closes` (None for warmup bars).
    """
    n = len(closes)
    result: list[Optional[float]] = [None] * n
    if n < period * 2 + 1:
        return result

    plus_dm_s:  list[float] = []
    minus_dm_s: list[float] = []
    tr_s:       list[float] = []

    for i in range(1, n):
        up   = highs[i]  - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm_s.append(up   if up > down and up > 0   else 0.0)
        minus_dm_s.append(down if down > up and down > 0 else 0.0)
        tr_s.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i]  - closes[i - 1]),
        ))

    # Wilder's smoothing (same as ATR)
    def _wilder(series: list[float], p: int) -> list[float]:
        out = [None] * len(series)
        out[p - 1] = sum(series[:p])
        for j in range(p, len(series)):
            out[j] = out[j - 1] - out[j - 1] / p + series[j]
        return out

    s_plus  = _wilder(plus_dm_s,  period)
    s_minus = _wilder(minus_dm_s, period)
    s_tr    = _wilder(tr_s,       period)

    dx_s: list[Optional[float]] = [None] * len(tr_s)
    for j in range(period - 1, len(tr_s)):
        if s_tr[j] is None or s_tr[j] == 0:
            continue
        pdi = 100 * s_plus[j]  / s_tr[j]
        mdi = 100 * s_minus[j] / s_tr[j]
        denom = pdi + mdi
        dx_s[j] = 100 * abs(pdi - mdi) / denom if denom != 0 else 0.0

    # ADX = Wilder's EMA of DX
    dx_valid = [(j, v) for j, v in enumerate(dx_s) if v is not None]
    if len(dx_valid) < period:
        return result

    # Seed ADX with simple mean of first `period` DX values
    adx_val = sum(v for _, v in dx_valid[:period]) / period
    orig_start = dx_valid[period - 1][0]
    result[orig_start + 1] = adx_val  # +1 because tr_s is offset by 1 vs closes
    for k in range(period, len(dx_valid)):
        j, dx = dx_valid[k]
        adx_val = (adx_val * (period - 1) + dx) / period
        orig_idx = j + 1  # offset back to closes index space
        if orig_idx < n:
            result[orig_idx] = adx_val

    return result


def calc_adx_with_di(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 14,
) -> dict[str, list]:
    """
    ADX + DI+/DI- (Wilder's).  Returns dict with keys:
      "adx"      — trend strength (same values as calc_adx)
      "plus_di"  — positive directional indicator (DI+)
      "minus_di" — negative directional indicator (DI-)
    All three lists are aligned with closes; None for warmup bars.
    Regime: ADX > threshold AND DI+ > DI- → uptrend
            ADX > threshold AND DI- > DI+ → downtrend
            ADX <= threshold              → sideways
    """
    n = len(closes)
    empty = [None] * n
    if n < period * 2 + 1:
        return {"adx": empty, "plus_di": list(empty), "minus_di": list(empty)}

    plus_dm_s:  list[float] = []
    minus_dm_s: list[float] = []
    tr_s:       list[float] = []

    for i in range(1, n):
        up   = highs[i]  - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm_s.append(up   if up > down and up > 0   else 0.0)
        minus_dm_s.append(down if down > up and down > 0 else 0.0)
        tr_s.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i]  - closes[i - 1]),
        ))

    def _wilder(series: list[float], p: int) -> list[float]:
        out = [None] * len(series)
        out[p - 1] = sum(series[:p])
        for j in range(p, len(series)):
            out[j] = out[j - 1] - out[j - 1] / p + series[j]
        return out

    s_plus  = _wilder(plus_dm_s,  period)
    s_minus = _wilder(minus_dm_s, period)
    s_tr    = _wilder(tr_s,       period)

    adx_out:  list = [None] * n
    pdi_out:  list = [None] * n
    mdi_out:  list = [None] * n
    dx_s: list = [None] * len(tr_s)
    pdi_s: list = [None] * len(tr_s)
    mdi_s: list = [None] * len(tr_s)

    for j in range(period - 1, len(tr_s)):
        if s_tr[j] is None or s_tr[j] == 0:
            continue
        pdi = 100 * s_plus[j]  / s_tr[j]
        mdi = 100 * s_minus[j] / s_tr[j]
        pdi_s[j] = pdi
        mdi_s[j] = mdi
        denom = pdi + mdi
        dx_s[j] = 100 * abs(pdi - mdi) / denom if denom != 0 else 0.0

    dx_valid = [(j, v) for j, v in enumerate(dx_s) if v is not None]
    if len(dx_valid) < period:
        return {"adx": adx_out, "plus_di": pdi_out, "minus_di": mdi_out}

    adx_val = sum(v for _, v in dx_valid[:period]) / period
    orig_start = dx_valid[period - 1][0]
    adx_out[orig_start + 1] = adx_val
    pdi_out[orig_start + 1] = pdi_s[orig_start]
    mdi_out[orig_start + 1] = mdi_s[orig_start]

    for k in range(period, len(dx_valid)):
        j, dx = dx_valid[k]
        adx_val = (adx_val * (period - 1) + dx) / period
        orig_idx = j + 1
        if orig_idx < n:
            adx_out[orig_idx] = adx_val
            pdi_out[orig_idx] = pdi_s[j]
            mdi_out[orig_idx] = mdi_s[j]

    return {"adx": adx_out, "plus_di": pdi_out, "minus_di": mdi_out}


def calc_amt(
    closes: list[float],
    highs: list[float],
    lows: list[float],
    volumes: list[float],
    period: int = 20,
    vah_mult: float = 1.0,
) -> dict[str, list]:
    """
    Auction Market Theory — rolling value area approximation.

    For each bar, looks back `period` bars and computes:
      POC   = volume-weighted average typical price  (Point of Control)
      VAH   = POC + volume-weighted std dev          (Value Area High, ~68% of volume)
      VAL   = POC − volume-weighted std dev          (Value Area Low)
      state = "bullish_imbalance" | "bearish_imbalance" | "balanced"

    Typical price = (high + low + close) / 3
    Volume-weighted std dev: sqrt( Σ vol*(tp − poc)² / Σ vol )

    Returns a dict with four lists of length len(closes), None for warmup bars.
    """
    n = len(closes)
    poc_s:   list = [None] * n
    vah_s:   list = [None] * n
    val_s:   list = [None] * n
    state_s: list = [None] * n

    for i in range(period - 1, n):
        win = range(i - period + 1, i + 1)
        total_vol = sum(volumes[j] for j in win)
        if total_vol <= 0:
            continue
        tp   = [(highs[j] + lows[j] + closes[j]) / 3 for j in win]
        vols = [volumes[j] for j in win]
        poc  = sum(tp[k] * vols[k] for k in range(period)) / total_vol
        var  = sum(vols[k] * (tp[k] - poc) ** 2 for k in range(period)) / total_vol
        std  = math.sqrt(var) if var > 0 else 0.0
        vah  = poc + vah_mult * std
        val  = poc - vah_mult * std

        poc_s[i]  = poc
        vah_s[i]  = vah
        val_s[i]  = val
        c = closes[i]
        if c > vah:
            state_s[i] = "bullish_imbalance"
        elif c < val:
            state_s[i] = "bearish_imbalance"
        else:
            state_s[i] = "balanced"

    return {"poc": poc_s, "vah": vah_s, "val": val_s, "state": state_s}


# ─── Orderflow Delta ──────────────────────────────────────────────────────────

def calc_orderflow_delta(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    cum_period: int = 20,
) -> dict[str, list]:
    """
    Orderflow delta approximation — Kanters body-based method.

    up_vol    = volume × (close − low)  / (high − low)   [buying pressure]
    down_vol  = volume × (high − close) / (high − low)   [selling pressure]
    delta     = up_vol − down_vol
    cum_delta = rolling sum of delta over cum_period bars

    Returns dict with 'delta' and 'cum_delta' lists aligned to len(closes).
    Index 0 and doji candles (H==L) are set to 0.0; warmup bars for cum_delta are None.
    """
    n = len(closes)
    delta_s: list[Optional[float]] = [None] * n
    cum_s:   list[Optional[float]] = [None] * n

    for i in range(1, n):
        hl = highs[i] - lows[i]
        if hl == 0:
            delta_s[i] = 0.0
        else:
            up_vol   = volumes[i] * (closes[i] - lows[i])  / hl
            down_vol = volumes[i] * (highs[i]  - closes[i]) / hl
            delta_s[i] = up_vol - down_vol

    for i in range(cum_period, n):
        window = [delta_s[j] for j in range(i - cum_period + 1, i + 1)
                  if delta_s[j] is not None]
        cum_s[i] = sum(window) if window else None

    return {"delta": delta_s, "cum_delta": cum_s}
