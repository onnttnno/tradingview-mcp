#!/usr/bin/env python3
"""
Deterministic signal engine for Agent 5 (Momentum Monitor).
Install path: ~/.openclaw/tools/signal_engine.py

Usage:
    python3 signal_engine.py compute_signal '{
      "strategy":"trend_regime_flow","adx":28.4,"threshold":25,
      "macd_crossover":"Bullish","macd_hist":0.32,
      "close":22.0,"stop_loss":19.5,"bull_target":28.0,
      "vol_tier":"high","sentiment":"neutral"}'
"""
import sys, json, pathlib

_tools_dir = str(pathlib.Path(__file__).parent)
if _tools_dir not in sys.path:
    sys.path.insert(0, _tools_dir)

try:
    from validators import require_non_negative
    from constants import ACCURACY_THRESHOLD_PCT
except ImportError:
    def require_non_negative(val, name):
        return float(val)
    ACCURACY_THRESHOLD_PCT = 2.0


# ── Universal breach / target checks ─────────────────────────────────────────

def _breach_check(close, stop_loss, bull_target):
    """Returns a result dict if a universal rule fires, else None."""
    if stop_loss is not None and close < stop_loss:
        return {"signal": "sell", "strength": "strong",
                "stop_loss_breached": True,
                "triggered_condition": f"close {close} < stop_loss {stop_loss} — breach override"}
    if bull_target is not None and close >= bull_target:
        return {"signal": "sell", "strength": "moderate",
                "stop_loss_breached": False,
                "triggered_condition": f"close {close} >= bull_target {bull_target} — target reached"}
    return None


# ── Strategy signal functions ─────────────────────────────────────────────────

def signal_trend_regime_flow(adx, threshold, macd_crossover, macd_hist, **_):
    adx, threshold, macd_hist = float(adx), float(threshold), float(macd_hist)
    crossover = str(macd_crossover).strip().lower()
    if adx > threshold:
        if crossover == "bullish" and macd_hist > 0:
            return "buy", "strong",  f"ADX {adx:.1f} > {threshold} + Bullish crossover + hist {macd_hist:+.3f}"
        if macd_hist > 0:
            return "buy", "moderate", f"ADX {adx:.1f} > {threshold} + hist {macd_hist:+.3f} (no crossover)"
        if crossover == "bearish" and macd_hist < 0:
            return "sell", "strong",  f"ADX {adx:.1f} > {threshold} + Bearish crossover + hist {macd_hist:+.3f}"
        if macd_hist < 0:
            return "sell", "moderate", f"ADX {adx:.1f} > {threshold} + hist {macd_hist:+.3f} weakening"
    return "hold", None, f"ADX {adx:.1f} ≤ {threshold} — no trend"


def signal_rsi_bounce(rsi, rsi_bull_threshold, rvi_ob_threshold, macd_hist,
                      adx=None, threshold=None, **_):
    rsi, bull, ob = float(rsi), float(rsi_bull_threshold), float(rvi_ob_threshold)
    macd_hist = float(macd_hist) if macd_hist is not None else 0.0
    if rsi < bull:
        if macd_hist > 0:
            return "buy", "strong",  f"RSI {rsi:.1f} < {bull} + MACD hist {macd_hist:+.3f}"
        return     "buy", "moderate", f"RSI {rsi:.1f} < {bull} (no MACD confirmation)"
    if rsi > ob:
        return "sell", "strong",  f"RSI {rsi:.1f} > overbought {ob}"
    if adx is not None and threshold is not None and rsi > ob - 5 and float(adx) > float(threshold):
        return "sell", "moderate", f"RSI {rsi:.1f} near overbought + ADX trending down"
    return "hold", None, f"RSI {rsi:.1f} between {bull} and {ob}"


def signal_ema_pullback(close, ema20, atr, adx, threshold, macd_hist, **_):
    close, ema20, atr = float(close), float(ema20), float(atr)
    adx, threshold, macd_hist = float(adx), float(threshold), float(macd_hist)
    if adx > threshold:
        if ema20 <= close <= ema20 + atr and macd_hist > 0:
            return "buy", "strong",  f"close {close} within 1×ATR of EMA20 {ema20:.2f}, ADX {adx:.1f}, hist {macd_hist:+.3f}"
        if close > ema20 and macd_hist > 0:
            return "buy", "moderate", f"close {close} crossed above EMA20 {ema20:.2f}"
        if close < ema20:
            return "sell", "strong",  f"close {close} < EMA20 {ema20:.2f} — violated"
        if close > ema20 + 2 * atr:
            return "hold", None, f"close {close} far above EMA20 {ema20:.2f} — wait for pullback"
    return "hold", None, f"ADX {adx:.1f} ≤ {threshold} — no trend"


def signal_bollinger_lower(close, bb_lower, bb_upper, atr, **_):
    close, bb_lower, bb_upper, atr = float(close), float(bb_lower), float(bb_upper), float(atr)
    if close <= bb_lower:
        return "buy", "strong",  f"close {close} ≤ bb_lower {bb_lower}"
    if close <= bb_lower + atr:
        return "buy", "moderate", f"close {close} within 1×ATR above bb_lower {bb_lower}"
    if close >= bb_upper:
        return "sell", "strong",  f"close {close} ≥ bb_upper {bb_upper}"
    if close >= bb_upper - atr:
        return "sell", "moderate", f"close {close} within 1×ATR below bb_upper {bb_upper}"
    return "hold", None, f"close {close} between bands"


def signal_amt_absorption(bb_squeeze, macd_hist, macd_hist_prev_sign,
                          close, bb_lower, bb_upper, **_):
    squeeze   = bool(bb_squeeze)
    hist      = float(macd_hist)
    prev_neg  = str(macd_hist_prev_sign).lower() in ("negative", "-", "neg")
    close, bb_lower, bb_upper = float(close), float(bb_lower), float(bb_upper)

    if not squeeze:
        if close > bb_upper and hist > 0:
            return "buy", "strong",  f"squeeze resolved bullish: close {close} > bb_upper {bb_upper}"
        if close < bb_lower and hist < 0:
            return "sell", "strong",  f"squeeze resolved bearish: close {close} < bb_lower {bb_lower}"
    if squeeze and hist > 0 and prev_neg:
        return "buy", "moderate", f"squeeze active + MACD hist turned positive ({hist:+.3f})"
    return "hold", None, "squeeze active — no direction signal"


# ── Strength modifiers ────────────────────────────────────────────────────────

_STRENGTH_ORDER = ["strong", "moderate", "weak"]

def _upgrade(s):
    i = _STRENGTH_ORDER.index(s) if s in _STRENGTH_ORDER else 1
    return _STRENGTH_ORDER[max(0, i - 1)]

def _downgrade(s):
    i = _STRENGTH_ORDER.index(s) if s in _STRENGTH_ORDER else 1
    return _STRENGTH_ORDER[min(len(_STRENGTH_ORDER) - 1, i + 1)]


def apply_strength_modifiers(signal: str, strength: str,
                              vol_tier: str = None,
                              sentiment: str = None) -> dict:
    """Returns {"signal": str, "strength": str, "modifiers_applied": list}"""
    mods = []
    if strength is None:
        return {"signal": signal, "strength": strength, "modifiers_applied": []}

    vol = (vol_tier or "").lower()
    sent = (sentiment or "").lower()

    if vol == "extreme":
        strength = _downgrade(strength)
        mods.append("vol_tier=extreme → strength downgraded")
    elif vol == "low" and signal == "buy":
        strength = _upgrade(strength)
        mods.append("vol_tier=low + BUY → strength upgraded")

    if sent in ("strongly_bearish", "bearish") and signal == "buy":
        if strength != "moderate":
            strength = "moderate"
            mods.append("bearish sentiment + BUY → capped at moderate")
    elif sent in ("strongly_bullish", "bullish") and signal == "sell":
        if strength != "moderate":
            strength = "moderate"
            mods.append("bullish sentiment + SELL → capped at moderate")

    return {"signal": signal, "strength": strength, "modifiers_applied": mods}


# ── Main dispatcher ───────────────────────────────────────────────────────────

_STRATEGIES = {
    "trend_regime_flow": signal_trend_regime_flow,
    "rsi_bounce":        signal_rsi_bounce,
    "ema_pullback":      signal_ema_pullback,
    "bollinger_lower":   signal_bollinger_lower,
    "amt_absorption":    signal_amt_absorption,
}


def compute_signal(strategy: str, indicators: dict = None, sector_profile: dict = None,
                   **flat_kwargs) -> dict:
    """
    Dispatcher: merges flat kwargs with indicators/sector_profile dicts, runs breach
    check, then calls the matching strategy function, then applies modifiers.

    Accepts either flat JSON args or nested {"indicators":{...},"sector_profile":{...}}.
    """
    params = {}
    if sector_profile:
        params.update(sector_profile)
    if indicators:
        params.update(indicators)
    params.update(flat_kwargs)

    try:
        close = require_non_negative(params.get("close", 0), "close")
    except ValueError as exc:
        return {"signal": "hold", "strength": None,
                "triggered_condition": f"validation error: {exc}"}

    stop_loss   = params.get("stop_loss")
    bull_target = params.get("bull_target")

    breach = _breach_check(close, stop_loss, bull_target)
    if breach:
        return breach

    fn = _STRATEGIES.get(strategy)
    if fn is None:
        return {"signal": "hold", "strength": None,
                "triggered_condition": f"unknown strategy '{strategy}' — defaulting to hold"}

    try:
        sig, strength, condition = fn(**params)
    except TypeError as e:
        return {"signal": "hold", "strength": None,
                "triggered_condition": f"missing indicator for {strategy}: {e}"}

    mod = apply_strength_modifiers(sig, strength,
                                   vol_tier=params.get("vol_tier"),
                                   sentiment=params.get("sentiment"))
    return {
        "signal":            mod["signal"],
        "strength":          mod["strength"],
        "stop_loss_breached": False,
        "triggered_condition": condition,
        "modifiers_applied": mod["modifiers_applied"],
    }


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "compute_signal":
        print("Usage: signal_engine.py compute_signal '<json>'")
        sys.exit(1)
    args = json.loads(sys.argv[2])
    strategy = args.pop("strategy")
    print(json.dumps(compute_signal(strategy, **args), indent=2))
