#!/usr/bin/env python3
"""
Agent 2 — Weekly data-prep runner (deterministic steps only).
Install path: ~/.openclaw/tools/heartbeat_reviewer.py

Handles: watchlist fetch, sector_profile check, backtest gate math, milestone ratio
integrity check, DB writes. LLM (Phase A fundamental review) still runs via SOUL.md.

Called by OpenClaw HEARTBEAT every Monday 09:00 ET.
Usage:
    python3 heartbeat_reviewer.py              # live run
    python3 heartbeat_reviewer.py --dry-run    # fetch + check, no DB writes
"""
import sys, json, pathlib, subprocess
_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
sys.path.insert(0, _TOOLS)
import db  # noqa
from log_config import setup_logging

_log = setup_logging("reviewer")
DRY_RUN = "--dry-run" in sys.argv
TRADING  = str(pathlib.Path.home() / ".openclaw/tools/trading.py")
PASS_THRESHOLDS = {"win_rate": 0.50, "sharpe": 0.80, "profit_factor": 1.50}


def _load_improvement() -> dict:
    """SE-1: Load improvement.json written by quarterly auditor."""
    path = pathlib.Path.home() / ".openclaw/workspace-reviewer/improvement.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    md = pathlib.Path.home() / ".openclaw/workspace-reviewer/improvement.md"
    if md.exists():
        _log.info("improvement.md found (no JSON) — LLM should apply recommendations at startup")
    return {}


def _apply_improvement_to_thresholds(improvement: dict) -> dict:
    """SE-1: Extract vol_tier boundary review hints from improvement.json."""
    changes = improvement.get("changes", {})
    return changes.get("vol_tier_boundary_review", {})


def _compare(exchange_ticker):
    try:
        r = subprocess.run(["python3", TRADING, "compare", exchange_ticker, "1y"],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout)
    except Exception:
        return {}


def _check_backtest_gate(compare_data: dict) -> tuple:
    """Returns (gate: str, best_strategy: str, metrics: dict)."""
    strategies = compare_data.get("strategies") or compare_data.get("results") or []
    if not strategies:
        return "FAIL", None, {}

    best = None
    for s in (strategies if isinstance(strategies, list) else strategies.values()):
        wr = float(s.get("win_rate") or 0)
        sh = float(s.get("sharpe") or 0)
        pf = float(s.get("profit_factor") or 0)
        dd = float(s.get("max_drawdown") or 0)
        passes = (wr >= PASS_THRESHOLDS["win_rate"] and sh >= PASS_THRESHOLDS["sharpe"]) \
                 or pf >= PASS_THRESHOLDS["profit_factor"]
        if passes:
            if best is None or wr > float(best.get("win_rate") or 0):
                best = s
    if best is None:
        return "FAIL", None, {}

    return "PASS", best.get("name") or best.get("strategy"), best


def _check_milestone_ratios(ticker: str) -> dict:
    milestones = db.get_milestones(ticker)
    if not milestones:
        return {"ok": True, "count": 0, "sum": 0.0}
    ratio_sum = round(sum(float(m.get("ratio") or 0) for m in milestones), 4)
    ok = abs(ratio_sum - 1.0) <= 0.01
    return {"ok": ok, "count": len(milestones), "sum": ratio_sum}


def run():
    improvement = _load_improvement()
    if improvement:
        vol_hints = _apply_improvement_to_thresholds(improvement)
        if vol_hints:
            _log.info("improvement.json: vol_tier boundary hints loaded for review: %s", vol_hints)

    watchlist = db.get_watchlist(status="watchlist")
    _log.info("%d stocks to review", len(watchlist))

    results = []
    for stock in watchlist:
        ticker   = stock["ticker"]
        exchange = "NASDAQ"  # default; sector_profile may override
        profile  = db.get_sector_profile(ticker)
        if profile:
            exchange = profile.get("exchange") or exchange

        _log.info("%s — running backtest gate...", ticker)
        compare_data = _compare(f"{exchange}:{ticker}")
        gate, best_strat, metrics = _check_backtest_gate(compare_data)

        milestone_check = _check_milestone_ratios(ticker)
        if not milestone_check["ok"] and milestone_check["count"] > 0:
            _log.warning("milestone ratio sum = %.4f (expected 1.00) — logging warning", milestone_check["sum"])
            if not DRY_RUN:
                db.log_action(agent_id=2, agent_name="reviewer",
                              action="milestone_ratio_warning", ticker=ticker,
                              details={"sum_ratio": milestone_check["sum"]}, status="warning")

        if gate == "PASS" and not DRY_RUN:
            db.upsert_sector_profile(
                ticker=ticker,
                best_strategy=best_strat,
                best_win_rate=float(metrics.get("win_rate") or 0),
                best_sharpe=float(metrics.get("sharpe") or 0),
                best_profit_factor=float(metrics.get("profit_factor") or 0),
                best_max_drawdown=float(metrics.get("max_drawdown") or 0),
                model_gate="PASS",
                model_note=f"Revalidated {__import__('datetime').date.today()} · {best_strat} · 1y backtest",
            )
        elif gate == "FAIL" and not DRY_RUN:
            db.upsert_sector_profile(ticker=ticker, model_gate="FAIL")
            db.log_action(agent_id=2, agent_name="reviewer",
                          action="backtest_gate_fail", ticker=ticker,
                          details={"reason": "no strategy meets win_rate>=0.50 AND sharpe>=0.80 or PF>=1.50"},
                          status="warning")
            _log.warning("gate FAIL — no reliable indicator model for %s", ticker)

        if not DRY_RUN:
            db.log_action(agent_id=2, agent_name="reviewer",
                          action="weekly_review", ticker=ticker, status="success")

        row = {"ticker": ticker, "gate": gate, "best_strategy": best_strat,
               "milestones": milestone_check}
        results.append(row)
        _log.info("→ gate=%s  strategy=%s  milestones=%s", gate, best_strat, milestone_check)

    _log.info("done — %d stocks processed", len(results))
    return results


if __name__ == "__main__":
    run()
