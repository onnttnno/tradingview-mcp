#!/usr/bin/env python3
"""
SE-5 — Weekly micro-reflection runner.
Install path: ~/.openclaw/tools/heartbeat_weekly_reflection.py

Runs every Monday 08:00 ET. Pulls last 7 days of signals, computes rolling accuracy
per strategy, and writes weekly_alert.json to workspace-momentum/ if any strategy drops
below ALERT_THRESHOLD. heartbeat_momentum.py reads this before improvement.json so
regime shifts are caught in 7 days instead of 90.

Usage:
    python3 heartbeat_weekly_reflection.py              # live run
    python3 heartbeat_weekly_reflection.py --dry-run    # compute + log, no file writes
"""
import sys, json, pathlib, datetime

_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import db  # noqa
from log_config import setup_logging

_log = setup_logging("weekly_reflection")
DRY_RUN       = "--dry-run" in sys.argv
ALERT_THRESHOLD = 0.38   # 7-day strategy accuracy below this triggers an alert
MIN_SIGNALS     = 3      # minimum evaluated signals to fire an alert


def _evaluate_outcome(signal: str, entry: float, later_price) -> bool | None:
    """True=correct, False=wrong, None=undecidable (price didn't move 2%)."""
    if not later_price or not entry:
        return None
    moved_up   = float(later_price) > float(entry) * 1.02
    moved_down = float(later_price) < float(entry) * 0.98
    if (signal == "buy" and moved_up) or (signal == "sell" and moved_down):
        return True
    if moved_up or moved_down:
        return False
    return None


def run():
    signals = db.get_recent_signals(days=7)
    _log.info("weekly reflection: %d signals in last 7 days", len(signals))

    by_strategy: dict[str, dict] = {}
    for s in signals:
        sig_type = (s.get("signal") or "").lower()
        if sig_type not in ("buy", "sell"):
            continue
        strat = s.get("strategy") or "unknown"
        entry = float(s.get("close_price") or 0)

        # Attempt outcome evaluation via get_ticker_recent_accuracy (SE-4 data)
        # For weekly reflection we use the simple entry+later_price approach.
        # If price_history table is absent this returns None — we still count the signal.
        outcome = None
        ticker  = s.get("ticker", "")
        if ticker and entry:
            stats = db.get_ticker_recent_accuracy(ticker, strat, n=1)
            acc   = stats.get("recent_accuracy")
            if acc is not None:
                outcome = acc >= 0.5  # single-signal proxy

        by_strategy.setdefault(strat, {"correct": 0, "evaluated": 0, "total": 0})
        by_strategy[strat]["total"] += 1
        if outcome is not None:
            by_strategy[strat]["evaluated"] += 1
            if outcome:
                by_strategy[strat]["correct"] += 1

    alerts = []
    for strat, stats in by_strategy.items():
        n_eval = stats["evaluated"]
        n_total = stats["total"]
        if n_eval < MIN_SIGNALS:
            _log.info("skipping %s — only %d evaluated signals (need %d)", strat, n_eval, MIN_SIGNALS)
            continue
        acc = stats["correct"] / n_eval
        if acc < ALERT_THRESHOLD:
            alert = {
                "strategy": strat,
                "7day_accuracy": round(acc, 3),
                "signals": n_total,
                "evaluated": n_eval,
                "severity": "warning",
            }
            alerts.append(alert)
            _log.warning("WEEKLY ALERT: %s 7-day accuracy %.0f%% (%d/%d signals evaluated)",
                         strat, acc * 100, n_eval, n_total)

    alert_payload = {
        "week_ending": str(datetime.date.today()),
        "strategies_evaluated": len(by_strategy),
        "alerts": alerts,
        "overall_7d_signal_count": sum(s["total"] for s in by_strategy.values()),
    }

    out = pathlib.Path.home() / ".openclaw/workspace-momentum/weekly_alert.json"
    if not DRY_RUN:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(alert_payload, indent=2))
        _log.info("weekly_alert.json written: %d alert(s)", len(alerts))

        db.log_action(agent_id=5, agent_name="momentum",
                      action="weekly_reflection", status="success",
                      details={"alerts": len(alerts), "strategies": len(by_strategy)})
    else:
        _log.info("dry-run: would write %s with %d alert(s)", out, len(alerts))
        _log.info("payload:\n%s", json.dumps(alert_payload, indent=2))

    return alert_payload


if __name__ == "__main__":
    run()
