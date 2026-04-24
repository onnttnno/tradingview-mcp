#!/usr/bin/env python3
"""
Agent 5 — Full EOD momentum scan runner.
Install path: ~/.openclaw/tools/heartbeat_momentum.py

Runs the complete signal loop without LLM. Called by OpenClaw HEARTBEAT at 4:15 PM ET.
Usage:
    python3 heartbeat_momentum.py              # live run
    python3 heartbeat_momentum.py --dry-run    # print signals without DB writes
"""
import sys, json, pathlib, subprocess, datetime
_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
sys.path.insert(0, _TOOLS)

import db                   # noqa
import stop_loss            # noqa
import signal_engine        # noqa
from log_config import setup_logging

_log = setup_logging("momentum")
DRY_RUN = "--dry-run" in sys.argv
TRADING  = str(pathlib.Path.home() / ".openclaw/tools/trading.py")


def _trading(*args):
    r = subprocess.run(["python3", TRADING, *args], capture_output=True, text=True, timeout=30)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {}


def _load_improvement() -> dict:
    """SE-1: Load machine-readable improvement.json from quarterly auditor."""
    path = pathlib.Path.home() / ".openclaw/workspace-momentum/improvement.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    # Fall back to noting markdown exists (human-readable only)
    md = pathlib.Path.home() / ".openclaw/workspace-momentum/improvement.md"
    if md.exists():
        _log.info("improvement.md found (no JSON) — LLM should apply recommendations at startup")
    return {}


def _apply_improvement(improvement: dict, profile: dict) -> dict:
    """SE-1: Deterministically mutate profile thresholds from improvement.json."""
    changes = improvement.get("changes", {})
    delta = changes.get("threshold_nudges", {}).get("adx_trend_threshold_delta", 0)
    if delta != 0:
        current = float(profile.get("adx_trend_threshold") or 25)
        profile["adx_trend_threshold"] = current + delta
        _log.info("improvement.json applied: adx_trend_threshold %+d → %g",
                  delta, profile["adx_trend_threshold"])
    return profile


def _load_weekly_alert() -> dict:
    """SE-5: Load weekly micro-reflection alert if < 7 days old."""
    path = pathlib.Path.home() / ".openclaw/workspace-momentum/weekly_alert.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        week = data.get("week_ending", "")
        cutoff = str(datetime.date.today() - datetime.timedelta(days=7))
        if week >= cutoff:
            return data
    except Exception:
        pass
    return {}


def _self_critique(ticker: str, strategy: str) -> dict:
    """SE-4: Reflexion — check own recent track record before confirming a signal."""
    stats = db.get_ticker_recent_accuracy(ticker, strategy, n=10)
    acc   = stats.get("recent_accuracy")
    n_eval = stats.get("signals_evaluated", 0)

    if acc is None or n_eval < 3:
        return {"confidence": "normal", "recent_accuracy": acc, "note": None}

    if acc < 0.40:
        note = f"self-critique: recent accuracy {acc:.0%} on {ticker}/{strategy} — LOW confidence"
        _log.warning("SELF-CRITIQUE LOW: %s %s acc=%.0f%% (n=%d)", ticker, strategy, acc * 100, n_eval)
        return {"confidence": "low", "recent_accuracy": acc, "note": note}

    if acc >= 0.70:
        note = f"self-critique: recent accuracy {acc:.0%} — high confidence"
        return {"confidence": "high", "recent_accuracy": acc, "note": note}

    return {"confidence": "normal", "recent_accuracy": acc, "note": None}


def run():
    improvement = _load_improvement()
    if improvement:
        _log.info("improvement.json loaded: quarter=%s overall_accuracy=%.0f%%",
                  improvement.get("quarter"), improvement.get("overall_accuracy", 0) * 100)

    weekly_alert = _load_weekly_alert()
    if weekly_alert.get("alerts"):
        for alert in weekly_alert["alerts"]:
            _log.warning("weekly alert active: %s 7-day accuracy=%.0f%% (%d signals)",
                         alert["strategy"], alert.get("7day_accuracy", 0) * 100, alert.get("signals", 0))
    alerted_strategies = {a["strategy"] for a in weekly_alert.get("alerts", [])}

    watchlist = db.get_watchlist(status="watchlist")
    if not watchlist:
        _log.info("watchlist empty — nothing to scan")
        return

    breaches = []
    signals  = []

    for stock in watchlist:
        ticker = stock["ticker"]
        _log.info("processing %s...", ticker)

        # 1 — sector_profile + SE-1 improvement apply + SE-2 persistent threshold load
        profile = db.get_sector_profile(ticker)
        profile = _apply_improvement(improvement, profile)

        # SE-2: override with accumulated DB thresholds if available
        learned = db.get_strategy_thresholds(ticker=ticker, strategy=profile.get("best_strategy"))
        if "adx_trend_threshold" in learned:
            profile["adx_trend_threshold"] = learned["adx_trend_threshold"]
            _log.info("%s: adx_trend_threshold loaded from DB (%.4g) via SE-2", ticker, learned["adx_trend_threshold"])

        strategy   = profile.get("best_strategy") or "trend_regime_flow"
        threshold  = float(profile.get("adx_trend_threshold") or 25)
        rsi_bull   = float(profile.get("rsi_bull_threshold") or 50)
        rvi_ob     = float(profile.get("rvi_ob_threshold") or 70)
        atr_mult   = float(profile.get("atr_mult") or 1.5)
        vol_tier   = profile.get("vol_tier") or "medium"
        exchange   = profile.get("exchange") or "NASDAQ"

        # 2 — scenarios: bull/bear targets
        scenarios  = db.get_scenarios(ticker)
        bull_target = next((float(s["target"]) for s in scenarios if s["scenario_type"] == "bull"), None)
        bear_target = next((float(s["target"]) for s in scenarios if s["scenario_type"] == "bear"), None)

        # 3 — live technical indicators
        tech = _trading("technical", f"{exchange}:{ticker}", "1D")
        if not tech or "error" in tech:
            result = {"signal": "hold", "strength": None, "triggered_condition": "no data returned"}
            if not DRY_RUN:
                db.upsert_signal(ticker=ticker, signal="hold", close_price=0,
                                 reasoning="no data returned")
            signals.append({"ticker": ticker, **result})
            continue

        ind   = tech.get("indicators", {})
        close = float(tech.get("close") or ind.get("close") or 0)
        atr   = float(ind.get("atr") or 0)
        adx   = float(ind.get("adx") or 0)
        macd_hist      = float(ind.get("macd_hist") or 0)
        macd_crossover = ind.get("macd_crossover") or "Neutral"
        rsi     = float(ind.get("rsi") or 50)
        ema20   = float(ind.get("ema20") or 0) or None
        bb_upper = float(ind.get("bb_upper") or 0) or None
        bb_lower = float(ind.get("bb_lower") or 0) or None
        bb_squeeze = bool(ind.get("bb_squeeze") or False)
        candle  = tech.get("candle_pattern") or "none"
        regime  = tech.get("regime") or "sideways"

        # 4 — stop_loss
        sl_result = stop_loss.compute_stop_loss(
            strategy=strategy, close=close, atr=atr, atr_mult=atr_mult,
            ema20=ema20, bb_lower=bb_lower,
        )
        sl_price  = sl_result["stop_loss"]
        sl_source = sl_result["stop_loss_source"]
        sl_pct    = sl_result["stop_loss_distance_pct"]

        # 5 — sentiment (supplementary)
        sent_data  = _trading("sentiment", ticker)
        sentiment  = sent_data.get("sentiment") or "unavailable"

        # 6 — signal
        sig_params = dict(
            adx=adx, threshold=threshold, macd_crossover=macd_crossover,
            macd_hist=macd_hist, rsi=rsi, rsi_bull_threshold=rsi_bull,
            rvi_ob_threshold=rvi_ob, close=close, ema20=ema20, atr=atr,
            bb_lower=bb_lower, bb_upper=bb_upper, bb_squeeze=bb_squeeze,
            macd_hist_prev_sign="negative",  # default; Agent 3 sets real value
            stop_loss=sl_price, bull_target=bull_target,
            vol_tier=vol_tier, sentiment=sentiment,
        )
        sig_result = signal_engine.compute_signal(strategy, **sig_params)
        signal   = sig_result["signal"]
        strength = sig_result.get("strength")
        breached = sig_result.get("stop_loss_breached", False)
        condition = sig_result.get("triggered_condition", "")

        # SE-4: Reflexion self-critique
        critique = _self_critique(ticker, strategy)
        if critique["confidence"] == "low" and signal != "hold":
            signal = "hold"
            condition += f" | OVERRIDDEN: {critique['note']}"
            _log.info("signal overridden to HOLD by self-critique for %s", ticker)

        # SE-5: Weekly alert strategy downgrade
        if strategy in alerted_strategies and strength == "strong":
            strength = "moderate"
            condition += " | DOWNGRADED: weekly_alert caution"
            _log.info("signal strength downgraded for %s — weekly alert active for %s", ticker, strategy)

        reasoning = f"{strategy}: {condition}. Stop ${sl_price} ({sl_source})"

        strategy_indicators = {}
        if strategy == "trend_regime_flow":
            strategy_indicators = {"adx": adx, "adx_trend_threshold": threshold,
                                    "macd_hist": macd_hist, "macd_crossover": macd_crossover,
                                    "regime": regime, "atr": atr, "atr_mult": atr_mult}
        elif strategy == "rsi_bounce":
            strategy_indicators = {"rsi": rsi, "rsi_bull_threshold": rsi_bull,
                                    "rvi_ob_threshold": rvi_ob, "macd_hist": macd_hist,
                                    "bb_lower": bb_lower}
        elif strategy == "ema_pullback":
            strategy_indicators = {"ema20": ema20, "adx": adx, "adx_trend_threshold": threshold,
                                    "macd_hist": macd_hist, "atr": atr}
        elif strategy == "bollinger_lower":
            strategy_indicators = {"bb_lower": bb_lower, "bb_upper": bb_upper,
                                    "close_vs_bb_lower": round(close - (bb_lower or 0), 4)}
        elif strategy == "amt_absorption":
            strategy_indicators = {"bb_squeeze": bb_squeeze, "bb_lower": bb_lower,
                                    "bb_upper": bb_upper, "macd_hist": macd_hist}

        row = {"ticker": ticker, "signal": signal, "strength": strength,
               "close": close, "stop_loss": sl_price, "stop_loss_source": sl_source,
               "stop_loss_distance_pct": sl_pct, "bull_target": bull_target,
               "bear_target": bear_target, "strategy": strategy, "regime": regime,
               "sentiment": sentiment, "candle_pattern": candle,
               "triggered_condition": condition, "stop_loss_breached": breached}

        if breached:
            breaches.append(row)
            _log.warning("STOP BREACHED — %s close=%s stop=%s", ticker, close, sl_price)

        if not DRY_RUN:
            db.upsert_signal(
                ticker=ticker, signal=signal, strength=strength, close_price=close,
                stop_loss=sl_price, stop_loss_source=sl_source,
                stop_loss_distance_pct=sl_pct, strategy=strategy,
                strategy_indicators=strategy_indicators, pattern=candle,
                reasoning=reasoning, regime=regime,
                bull_target=bull_target, bear_target=bear_target,
            )

            # SE-2: persist any improvement.json threshold delta back to DB
            delta = (improvement.get("changes", {})
                                .get("threshold_nudges", {})
                                .get("adx_trend_threshold_delta", 0))
            if delta != 0:
                db.upsert_strategy_threshold(
                    ticker=None,  # global for this strategy
                    strategy=strategy,
                    param_name="adx_trend_threshold",
                    param_value=threshold,
                    source_quarter=improvement.get("quarter"),
                )

        signals.append(row)
        _log.info("→ %s %s | stop $%s (%s)", signal.upper(), strength or "", sl_price, sl_source)

    if not DRY_RUN:
        db.log_action(agent_id=5, agent_name="momentum", action="eod_scan", status="success")

    _log.info("scan complete — %d stocks, %d breach(es)", len(signals), len(breaches))
    if DRY_RUN:
        _log.info("dry-run signals:\n%s", json.dumps(signals, indent=2, default=str))

    return signals


if __name__ == "__main__":
    run()
