#!/usr/bin/env python3
"""
Strategy-native stop-loss computation.
Install path: ~/.openclaw/tools/stop_loss.py

Usage:
    python3 stop_loss.py compute '{"strategy":"rsi_bounce","close":18.5,"bb_lower":17.2,"atr_mult":1.5}'
    python3 stop_loss.py compute '{"strategy":"ema_pullback","close":52.1,"ema20":51.3,"atr":0.82,"atr_mult":2.0}'
"""
import sys, json


def compute_stop_loss(strategy: str, close: float,
                      atr: float = None, atr_mult: float = 1.5,
                      ema20: float = None, bb_lower: float = None) -> dict:
    """
    Returns {"stop_loss": float, "stop_loss_source": "native"|"atr_fallback",
             "stop_loss_distance_pct": float}

    Native table:
        trend_regime_flow → close − (atr_mult × atr)
        rsi_bounce        → bb_lower
        ema_pullback      → ema20
        bollinger_lower   → bb_lower × 0.97
        amt_absorption    → bb_lower × 0.97
    ATR fallback used when native data is unavailable.
    """
    stop, source = None, "native"
    try:
        if strategy == "trend_regime_flow" and atr is not None:
            stop = close - atr_mult * atr
        elif strategy == "rsi_bounce" and bb_lower is not None:
            stop = bb_lower
        elif strategy == "ema_pullback" and ema20 is not None:
            stop = ema20
        elif strategy in ("bollinger_lower", "amt_absorption") and bb_lower is not None:
            stop = bb_lower * 0.97
    except Exception:
        stop = None

    if stop is None:
        if atr is None:
            return {"error": "insufficient data — need atr for fallback"}
        stop = close - atr_mult * atr
        source = "atr_fallback"

    stop = round(stop, 4)
    distance_pct = round((close - stop) / close * 100, 4) if close else 0.0
    return {"stop_loss": stop, "stop_loss_source": source, "stop_loss_distance_pct": distance_pct}


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "compute":
        print("Usage: stop_loss.py compute '<json>'")
        sys.exit(1)
    print(json.dumps(compute_stop_loss(**json.loads(sys.argv[2])), indent=2))
