"""
Multi-Agent Service — sentiment scoring, risk assessment, and the
multi-agent debate pipeline for technical analysis.

All functions are pure business logic with no MCP coupling.
"""
from __future__ import annotations

from tradingview_mcp.core.services.indicators import compute_metrics
from tradingview_mcp.core.utils.validators import EXCHANGE_SCREENER

try:
    from tradingview_ta import get_multiple_analysis
    _TA_AVAILABLE = True
except ImportError:
    _TA_AVAILABLE = False


# ── Scoring helpers ────────────────────────────────────────────────────────────

def calculate_sentiment_score(
    indicators: dict,
    price_change: float,
    rvi_value: float | None = None,
    macd_slope_signal: str | None = None,
) -> dict:
    """
    Heuristic sentiment score based on price momentum, RVI, and MACD alignment.

    Args:
        indicators:        Raw TradingView indicators dict.
        price_change:      Percentage price change of the current candle.
        rvi_value:         Optional RVI value (0-100). OB=70, OS=30.
                           When provided, replaces RSI for the volatility-momentum signal.
        macd_slope_signal: Optional MACD slope convergence signal string.

    Returns:
        Dict with 'score' (raw), 'normalized' (-4..+4), and 'signals' list.
    """
    macd = indicators.get("MACD.macd", 0.0)
    macd_signal_line = indicators.get("MACD.signal", 0.0)

    score = 0
    signals: list[str] = []

    if price_change > 0:
        score += 1
        signals.append("Positive price momentum")
    elif price_change < 0:
        score -= 1
        signals.append("Negative price momentum")

    # Relative Volatility Index — preferred over RSI when available
    if rvi_value is not None:
        if rvi_value > 70:
            score -= 1
            signals.append(f"RVI overbought ({rvi_value:.1f} > 70)")
        elif rvi_value < 30:
            score += 1
            signals.append(f"RVI oversold ({rvi_value:.1f} < 30)")
        elif rvi_value > 55:
            score += 1
            signals.append(f"RVI bullish momentum ({rvi_value:.1f})")
        elif rvi_value < 45:
            score -= 1
            signals.append(f"RVI bearish momentum ({rvi_value:.1f})")
    else:
        # Fall back to RSI when RVI is unavailable (no historical closes)
        rsi = indicators.get("RSI", 50.0)
        if rsi > 60:
            score += 1
            signals.append("Bullish RSI (>60) [RVI unavailable]")
        elif rsi < 40:
            score -= 1
            signals.append("Bearish RSI (<40) [RVI unavailable]")

    # Custom signal: MACD-primary with RVI/RSI filter
    # Scoring: Strong Buy=+2, Buy=+1, Sell=-1, Strong Sell=-2
    # Falls back to raw MACD crossover when custom signal is unavailable.
    if macd_slope_signal in ("Strong Buy", "Buy", "Buy (Unconfirmed)",
                              "Sell", "Strong Sell", "Strong Sell Flag (watch for bearish crossover)",
                              "No Signal"):
        if macd_slope_signal == "Strong Buy":
            score += 2
            signals.append("Strong Buy: MACD bullish (both lines < 0) + RVI oversold")
        elif macd_slope_signal == "Buy":
            score += 1
            signals.append("Buy: MACD bullish (both lines > 0) + RSI >= 55")
        elif macd_slope_signal == "Buy (Unconfirmed)":
            score += 1
            signals.append("MACD bullish crossover (filter unconfirmed)")
        elif macd_slope_signal == "Strong Sell":
            score -= 2
            signals.append("Strong Sell: MACD bearish crossover + RVI overbought")
        elif macd_slope_signal == "Sell":
            score -= 1
            signals.append("Sell: MACD bearish crossover")
        elif macd_slope_signal == "Strong Sell Flag (watch for bearish crossover)":
            score -= 1
            signals.append("Strong Sell flag active (MACD bullish but RVI overbought — awaiting bearish cross)")
    else:
        # Fallback: raw MACD crossover when custom signal not available
        if macd is not None and macd_signal_line is not None:
            if macd > macd_signal_line:
                score += 1
                signals.append("MACD bullish crossover")
            elif macd < macd_signal_line:
                score -= 1
                signals.append("MACD bearish crossover")

    return {
        "score": score,
        "normalized": max(-4, min(4, score)),
        "signals": signals,
    }


def calculate_risk_score(
    indicators: dict,
    bbw: float,
    rvi_value: float | None = None,
    rvi_trend: str | None = None,
) -> dict:
    """
    Risk assessment based on Bollinger Band volatility, moving average structure,
    and RVI extremes.

    Args:
        indicators: Raw TradingView indicators dict.
        bbw:        Bollinger Band Width value.
        rvi_value:  Optional RVI value (custom indicator, OB=70, OS=30).
        rvi_trend:  Optional RVI trend string from calc_rvi_trend().

    Returns:
        Dict with 'score' (negative = more risk), 'warnings' list, and 'level' label.
    """
    close = indicators.get("close", 0.0)
    sma20 = indicators.get("SMA20", close)
    ema200 = indicators.get("EMA200", close)

    score = 0
    warnings: list[str] = []

    if bbw > 0.1:
        score -= 2
        warnings.append("High volatility (Wide BBW > 0.1)")
    elif bbw < 0.03:
        score += 1
        warnings.append("Low volatility (Squeeze)")

    if ema200 is not None and close < ema200:
        score -= 1
        warnings.append("Price below 200 EMA (Long-term bearish structure)")

    if sma20 and sma20 > 0:
        dist = abs(close - sma20) / sma20
        if dist > 0.05:
            score -= 1
            direction = "above" if close > sma20 else "below"
            warnings.append(f"Extended from 20 SMA (5%+ {direction} mean)")

    # RVI extreme zones add risk (custom indicator)
    if rvi_value is not None:
        if rvi_value > 70:
            score -= 1
            warnings.append(f"RVI overbought ({rvi_value:.1f}) — elevated reversal risk")
        elif rvi_value < 30:
            score -= 1
            warnings.append(f"RVI oversold ({rvi_value:.1f}) — elevated reversal risk")

    # RVI super-trend alerts (custom): strictly monotonic = unusual momentum, needs attention
    if rvi_trend == "Super Uptrend":
        warnings.append("RVI Super Uptrend (strictly rising) — momentum looks extreme, watch for reversal")
    elif rvi_trend == "Super Downtrend":
        warnings.append("RVI Super Downtrend (strictly falling) — momentum looks extreme, watch for reversal")

    return {
        "score": score,
        "warnings": warnings if warnings else ["Normal risk parameters"],
        "level": "High" if score < -1 else "Medium" if score == -1 else "Low",
    }


# ── Multi-agent debate pipeline ────────────────────────────────────────────────

def run_multi_agent_analysis(
    symbol: str,
    exchange: str,
    timeframe: str,
) -> dict:
    """
    Run a three-agent debate (Technical, Sentiment, Risk) and return a consensus.

    Args:
        symbol:    Full symbol string with exchange prefix (e.g. 'KUCOIN:BTCUSDT').
        exchange:  Validated exchange identifier.
        timeframe: Validated timeframe string.

    Returns:
        Structured debate result with per-agent view and final decision.
    """
    screener = EXCHANGE_SCREENER.get(exchange, "crypto")

    analysis = get_multiple_analysis(
        screener=screener,
        interval=timeframe,
        symbols=[symbol],
    )

    if symbol not in analysis or analysis[symbol] is None:
        return {"error": f"No data found for {symbol}"}

    indicators = analysis[symbol].indicators
    metrics = compute_metrics(indicators)
    if not metrics:
        return {"error": f"Could not compute metrics for {symbol}"}

    price = metrics.get("price", 0.0)
    change = metrics.get("change", 0.0)
    bb_rating = metrics.get("rating", 0)
    bbw = metrics.get("bbw", 0.0)

    # --- Custom Indicators: RVI and MACD Slope (require historical closes) ---
    # RVI (Relative Volatility Index): std_period=10, smooth_period=14, OB=70, OS=30
    #   Trend direction computed from last 3 RVI values:
    #   "Super Uptrend"   = RVI[-2] < RVI[-1] < RVI[0]  (attention: nearing OB)
    #   "Super Downtrend" = RVI[-2] > RVI[-1] > RVI[0]  (attention: nearing OS)
    # MACD Slope: linear regression slope of EMA12 vs EMA26 over last 5 bars;
    #   converging slopes filtered by RVI OB/OS zone → turning-point signal.
    rvi_value: float | None = None
    rvi_trend: str | None = None
    macd_slope_signal: str | None = None
    try:
        from tradingview_mcp.core.services.yahoo_finance_service import (
            fetch_historical_closes,
            tv_to_yf_symbol,
        )
        from tradingview_mcp.core.services.indicators_calc import (
            calc_rvi, calc_rvi_trend, calc_ema,
        )

        yf_sym = tv_to_yf_symbol(symbol, exchange)
        if yf_sym:
            closes = fetch_historical_closes(yf_sym)
            if closes and len(closes) >= 24:
                rvi_series = calc_rvi(closes, std_period=10, smooth_period=14)
                rvi_value = next((v for v in reversed(rvi_series) if v is not None), None)
                rvi_trend = calc_rvi_trend(rvi_series, window=3)
            if closes and len(closes) >= 31:
                ema_fast = calc_ema(closes, 12)
                ema_slow = calc_ema(closes, 26)
                fast_w = [v for v in ema_fast if v is not None][-5:]
                slow_w = [v for v in ema_slow if v is not None][-5:]
                if len(fast_w) >= 5 and len(slow_w) >= 5:
                    # MACD-primary + RVI/RSI filter rules (same as indicators.py)
                    macd_line_v = indicators.get("MACD.macd")
                    macd_sig_v  = indicators.get("MACD.signal")
                    rsi_v       = indicators.get("RSI", 50.0)
                    macd_dir = (
                        "Bullish" if macd_line_v is not None and macd_sig_v is not None and macd_line_v > macd_sig_v
                        else "Bearish" if macd_line_v is not None and macd_sig_v is not None and macd_line_v < macd_sig_v
                        else "Neutral"
                    )
                    both_below = macd_line_v is not None and macd_sig_v is not None and macd_line_v < 0 and macd_sig_v < 0
                    both_above = macd_line_v is not None and macd_sig_v is not None and macd_line_v > 0 and macd_sig_v > 0
                    if macd_dir == "Bullish":
                        if both_below and rvi_value is not None and rvi_value < 30:
                            macd_slope_signal = "Strong Buy"
                        elif both_above and rsi_v is not None and rsi_v >= 55:
                            macd_slope_signal = "Buy"
                        elif both_above and rvi_value is not None and rvi_value > 70:
                            macd_slope_signal = "Strong Sell Flag (watch for bearish crossover)"
                        else:
                            macd_slope_signal = "Buy (Unconfirmed)"
                    elif macd_dir == "Bearish":
                        if rvi_value is not None and rvi_value > 70:
                            macd_slope_signal = "Strong Sell"
                        else:
                            macd_slope_signal = "Sell"
                    else:
                        macd_slope_signal = "No Signal"
    except Exception:
        pass

    # Agent 1 — Technical Analyst
    rvi_obs = f"RVI (custom): {rvi_value:.1f} [{rvi_trend}]" if rvi_value is not None else "RVI (custom): N/A (no history)"
    tech_analyst = {
        "role": "Technical Analyst",
        "stance": "Bullish" if bb_rating > 0 else "Bearish" if bb_rating < 0 else "Neutral",
        "score": bb_rating,
        "key_observations": [
            f"Price is {price} ({change:+.2f}%)",
            f"Bollinger Rating: {bb_rating} ({metrics.get('signal', 'Neutral')})",
            rvi_obs,
        ],
    }

    # Agent 2 — Sentiment Analyst
    sentiment_data = calculate_sentiment_score(indicators, change, rvi_value=rvi_value, macd_slope_signal=macd_slope_signal)
    sentiment_analyst = {
        "role": "Sentiment & Momentum Analyst",
        "stance": (
            "Bullish" if sentiment_data["normalized"] > 0
            else "Bearish" if sentiment_data["normalized"] < 0
            else "Neutral"
        ),
        "score": sentiment_data["normalized"],
        "key_observations": sentiment_data["signals"],
    }

    # Agent 3 — Risk Manager
    risk_data = calculate_risk_score(indicators, bbw, rvi_value=rvi_value, rvi_trend=rvi_trend)
    risk_manager = {
        "role": "Risk Manager",
        "risk_level": risk_data["level"],
        "risk_score": risk_data["score"],
        "warnings": risk_data["warnings"],
    }

    # Final consensus
    total_score = (
        tech_analyst["score"]
        + sentiment_analyst["score"]
        + risk_manager["risk_score"]
    )

    if total_score >= 3 and risk_manager["risk_level"] != "High":
        final_decision, confidence = "STRONG BUY", "High"
    elif total_score > 0:
        final_decision, confidence = "BUY", "Medium"
    elif total_score <= -3:
        final_decision, confidence = "STRONG SELL", "High"
    elif total_score < 0:
        final_decision, confidence = "SELL", "Medium"
    else:
        final_decision, confidence = "HOLD", "Low"

    return {
        "framework_name": "TradingAgents-MCP Pipeline",
        "target": symbol,
        "timeframe": timeframe,
        "agents_debate": {
            "technical_analyst": tech_analyst,
            "sentiment_analyst": sentiment_analyst,
            "risk_manager": risk_manager,
        },
        "consensus": {
            "decision": final_decision,
            "confidence": confidence,
            "net_score": total_score,
            "summary": (
                f"Technical score: {tech_analyst['score']}, "
                f"Sentiment score: {sentiment_analyst['score']}, "
                f"Risk adjustment: {risk_manager['risk_score']}"
            ),
            "custom_indicators": {
                "rvi": {
                    "value": round(rvi_value, 2) if rvi_value is not None else None,
                    "trend": rvi_trend,
                },
                "macd_slope_signal": macd_slope_signal,
            },
        },
    }
