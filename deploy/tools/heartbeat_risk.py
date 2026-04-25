#!/usr/bin/env python3
"""
Agent 3 — Weekly scenario data-prep + CRML IV update runner.
Install path: ~/.openclaw/tools/heartbeat_risk.py

Handles: watchlist fetch, technical data, catalyst deadline check, stop_loss computation,
CRML IV interpolation + DB write. LLM (probability shifts, catalyst narrative) still runs
via SOUL.md when catalyst events fire.

Called by OpenClaw HEARTBEAT every Monday 09:30 ET.
Usage:
    python3 heartbeat_risk.py              # live run
    python3 heartbeat_risk.py --dry-run    # compute only, no DB writes
"""
import sys, json, pathlib, subprocess, datetime
_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
sys.path.insert(0, _TOOLS)
import db, stop_loss, crml  # noqa
from log_config import setup_logging

_log = setup_logging("risk")
DRY_RUN = "--dry-run" in sys.argv
TODAY   = datetime.date.today()
TRADING  = str(pathlib.Path.home() / ".openclaw/tools/trading.py")


def _technical(exchange_ticker):
    try:
        r = subprocess.run(["python3", TRADING, "technical", exchange_ticker, "1D"],
                           capture_output=True, text=True, timeout=30)
        return json.loads(r.stdout)
    except Exception:
        return {}


def _load_improvement() -> dict:
    """SE-1: Load improvement.json written by quarterly auditor."""
    path = pathlib.Path.home() / ".openclaw/workspace-risk/improvement.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    md = pathlib.Path.home() / ".openclaw/workspace-risk/improvement.md"
    if md.exists():
        _log.info("improvement.md found (no JSON) — LLM should apply recommendations at startup")
    return {}


def _check_catalyst_deadlines(scenarios: list) -> list:
    """Return list of scenarios whose deadline has passed and are still 'active'."""
    overdue = []
    for s in scenarios:
        dl  = s.get("deadline") or ""
        status = s.get("catalyst_status") or "active"
        if status != "active" or not dl:
            continue
        # Parse simple formats: "2025-Q3" → end of Q3, "2025-12-31" → exact date
        try:
            if "-Q" in dl:
                year, qstr = dl.split("-Q")
                q_end_month = int(qstr) * 3
                deadline_date = datetime.date(int(year), q_end_month,
                                              {3:31,6:30,9:30,12:31}[q_end_month])
            else:
                deadline_date = datetime.date.fromisoformat(dl)
            if deadline_date < TODAY:
                overdue.append({**s, "_overdue_since": str(deadline_date)})
        except Exception:
            continue
    return overdue


def run():
    improvement = _load_improvement()
    if improvement:
        changes = improvement.get("changes", {})
        _log.info("improvement.json loaded: quarter=%s prob_review=%s",
                  improvement.get("quarter"), changes.get("probability_split_review"))

    watchlist = db.get_watchlist(status="watchlist")
    _log.info("%d stocks to refresh", len(watchlist))

    results = []
    for stock in watchlist:
        ticker   = stock["ticker"]
        profile  = db.get_sector_profile(ticker)
        strategy = profile.get("best_strategy") or "trend_regime_flow"
        atr_mult = float(profile.get("atr_mult") or 1.5)
        exchange = profile.get("exchange") or "NASDAQ"

        # Live technical data
        tech = _technical(f"{exchange}:{ticker}")
        ind  = tech.get("indicators", {})
        close   = float(tech.get("close") or ind.get("close") or 0)
        atr     = float(ind.get("atr") or 0)
        ema20   = float(ind.get("ema20") or 0) or None
        bb_lower = float(ind.get("bb_lower") or 0) or None

        # Stop-loss (strategy-native)
        sl = stop_loss.compute_stop_loss(
            strategy=strategy, close=close, atr=atr, atr_mult=atr_mult,
            ema20=ema20, bb_lower=bb_lower,
        )

        # Scenarios
        scenarios = db.get_scenarios(ticker)
        bear_row  = next((s for s in scenarios if s["scenario_type"] == "bear"), {})
        base_row  = next((s for s in scenarios if s["scenario_type"] == "base"), {})
        bull_row  = next((s for s in scenarios if s["scenario_type"] == "bull"), {})
        bear_target = float(bear_row.get("target") or sl["stop_loss"])
        base_target = float(base_row.get("target") or close * 1.15)
        bull_target = float(bull_row.get("target") or close * 1.30)

        # Catalyst deadline check
        overdue = _check_catalyst_deadlines(scenarios)
        if overdue:
            _log.warning("%s: %d catalyst deadline(s) passed — LLM review needed", ticker, len(overdue))

        # CRML: load milestones, compute IVs, write back
        milestones = db.get_milestones(ticker)
        crml_result = None
        if milestones and close:
            crml_result = crml.compute_crml(
                milestones=milestones, close=close,
                bear_target=bear_target, base_target=base_target, bull_target=bull_target,
            )
            if not DRY_RUN:
                for m in crml_result["milestones_computed"]:
                    db.upsert_milestone(
                        ticker=ticker,
                        milestone_num=m["num"],
                        iv_bear=m["iv_bear"],
                        iv_base=m["iv_base"],
                        iv_bull=m["iv_bull"],
                        created_by_agent=3,
                    )

        if not DRY_RUN:
            db.log_action(agent_id=3, agent_name="risk",
                          action="weekly_scenario_refresh", ticker=ticker, status="success")

        row = {
            "ticker": ticker, "close": close,
            "stop_loss": sl, "overdue_catalysts": len(overdue),
            "crml": {"price_at_current_state": crml_result.get("price_at_current_state"),
                     "mos_pct": crml_result.get("mos_pct"),
                     "crml_signal": crml_result.get("crml_signal")} if crml_result else None,
        }
        results.append(row)
        crml_str = (f"CRML ${crml_result['price_at_current_state']:.2f} "
                    f"({crml_result['crml_signal']})" if crml_result else "no milestones")
        overdue_str = f" | {len(overdue)} overdue catalyst(s)" if overdue else ""
        _log.info("%s: stop=$%s (%s) | %s%s",
                  ticker, sl["stop_loss"], sl["stop_loss_source"], crml_str, overdue_str)

    _log.info("done — %d stocks refreshed", len(results))
    return results


if __name__ == "__main__":
    run()
