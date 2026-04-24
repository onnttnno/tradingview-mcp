#!/usr/bin/env python3
"""
Agent 6 — Quarterly strategy audit runner.
Install path: ~/.openclaw/tools/heartbeat_auditor.py

Computes signal accuracy, writes improvement.md + improvement.json + MEMORY.md to each
agent workspace. The JSON file enables deterministic programmatic auto-apply of threshold
changes (SE-1). MEMORY.md is parsed for multi-quarter trend detection (SE-3).

Called by OpenClaw HEARTBEAT first Saturday of Jan/Apr/Jul/Oct at 09:00 ET.

Usage:
    python3 heartbeat_auditor.py              # live run
    python3 heartbeat_auditor.py --dry-run    # compute only, no file writes
"""
import sys, json, pathlib, re, subprocess, datetime
_TOOLS = str(pathlib.Path.home() / ".openclaw/tools")
sys.path.insert(0, _TOOLS)
import db  # noqa
from log_config import setup_logging

_log = setup_logging("auditor")
DRY_RUN = "--dry-run" in sys.argv
TODAY   = datetime.date.today()
TRADING = str(pathlib.Path.home() / ".openclaw/tools/trading.py")


def _price(ticker):
    try:
        r = subprocess.run(["python3", TRADING, "price", ticker],
                           capture_output=True, text=True, timeout=20)
        data = json.loads(r.stdout)
        return float(data.get("price") or data.get("close") or 0)
    except Exception:
        return None


def _quarter_label():
    m = TODAY.month
    q = (m - 1) // 3 + 1
    return f"Q{q} {TODAY.year}"


def _write_file(path: pathlib.Path, content: str):
    if DRY_RUN:
        _log.info("dry-run: would write %s:\n%s...", path, content[:300])
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    _log.info("wrote %s", path)


def _append_file(path: pathlib.Path, content: str):
    if DRY_RUN:
        _log.info("dry-run: would append %s:\n%s...", path, content[:200])
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        agent_num = {"momentum": 5, "reviewer": 2, "risk": 3}.get(
            path.parent.name.replace("workspace-", ""), "?")
        path.write_text(f"# Agent {agent_num} — Improvement history (written by Agent 6 Auditor)\n\n")
    with path.open("a") as f:
        f.write("\n" + content)
    _log.info("appended %s", path)


def compute_accuracy(signals):
    """Compute directional accuracy per strategy, vol_tier, stop_source."""
    by_strategy, by_vol, by_stop = {}, {}, {}
    correct = total = 0

    for s in signals:
        sig_type = s.get("signal", "").lower()
        if sig_type == "hold":
            continue

        ticker = s.get("ticker")
        entry  = float(s.get("close_price") or 0)
        current = _price(ticker)
        if not current or not entry:
            continue

        is_correct = (sig_type == "buy"  and current > entry * 1.02) or \
                     (sig_type == "sell" and current < entry * 0.98)

        strategy   = s.get("strategy") or "unknown"
        vol_tier   = (s.get("strategy_indicators") or {}).get("vol_tier") or "unknown"
        stop_source = s.get("stop_loss_source") or "unknown"

        for bucket, key in [(by_strategy, strategy), (by_vol, vol_tier), (by_stop, stop_source)]:
            bucket.setdefault(key, {"correct": 0, "total": 0})
            bucket[key]["total"] += 1
            if is_correct:
                bucket[key]["correct"] += 1

        total += 1
        if is_correct:
            correct += 1

    def _rates(d):
        return {k: round(v["correct"] / v["total"], 4) if v["total"] else 0.0
                for k, v in d.items()}

    return {
        "accuracy_rate":      round(correct / total, 4) if total else 0.0,
        "buy_sell_count":     total,
        "strategy_accuracy":  _rates(by_strategy),
        "vol_tier_accuracy":  _rates(by_vol),
        "stop_source_accuracy": _rates(by_stop),
    }


def _read_memory_trends(agent: str) -> dict:
    """Parse MEMORY.md to detect multi-quarter performance trends (SE-3)."""
    path = pathlib.Path.home() / f".openclaw/workspace-{agent}/MEMORY.md"
    if not path.exists():
        return {}

    text = path.read_text()
    entries = re.findall(
        r"## (Q\d \d{4}).*?accuracy: (\d+)%.*?Best strategy: (\w+).*?Worst strategy: (\w+)",
        text, re.DOTALL
    )
    if len(entries) < 2:
        return {}

    worst_counts = {}
    for _quarter, _acc, _best, worst in entries[-4:]:
        worst_counts[worst] = worst_counts.get(worst, 0) + 1

    persistent_worst = [s for s, count in worst_counts.items() if count >= 2]
    recent_accuracies = [int(acc) for _, acc, _, _ in entries[-3:]]
    trend = (
        "declining"
        if len(recent_accuracies) >= 2 and recent_accuracies[-1] < recent_accuracies[0] - 5
        else "stable"
    )

    return {
        "persistent_worst_strategies": persistent_worst,
        "accuracy_trend": trend,
        "quarters_analyzed": len(entries),
        "recent_accuracies": recent_accuracies,
    }


def build_improvement_json(accuracy: dict, agent: str, quarter: str) -> dict:
    """Build machine-readable improvement.json for programmatic auto-apply (SE-1)."""
    strat_acc  = accuracy["strategy_accuracy"]
    stop_acc   = accuracy["stop_source_accuracy"]
    worst_strat = min(strat_acc, key=strat_acc.get) if strat_acc else None
    best_strat  = max(strat_acc, key=strat_acc.get) if strat_acc else None

    if agent == "momentum":
        atr_acc    = stop_acc.get("atr_fallback", 1.0)
        adx_delta  = +2 if atr_acc < 0.55 else 0
        changes = {
            "threshold_nudges": {"adx_trend_threshold_delta": adx_delta},
            "strategy_deprioritize": worst_strat if strat_acc.get(worst_strat, 1) < 0.50 else None,
            "strategy_promote": best_strat,
        }
    elif agent == "reviewer":
        changes = {
            "vol_tier_boundary_review": accuracy["vol_tier_accuracy"],
        }
    else:  # risk
        changes = {
            "probability_split_review": worst_strat,
            "catalyst_calibration": accuracy.get("catalyst_accuracy", "unknown"),
        }

    return {
        "quarter": quarter,
        "generated": str(TODAY),
        "agent": agent,
        "overall_accuracy": accuracy["accuracy_rate"],
        "changes": changes,
        "raw_metrics": {
            "strategy_accuracy":    accuracy["strategy_accuracy"],
            "vol_tier_accuracy":    accuracy["vol_tier_accuracy"],
            "stop_source_accuracy": accuracy["stop_source_accuracy"],
        },
    }


def build_improvement(accuracy, agent: str, trends: dict | None = None) -> str:
    ql = _quarter_label()
    strat_acc = accuracy["strategy_accuracy"]
    worst_strat = min(strat_acc, key=strat_acc.get) if strat_acc else "n/a"
    best_strat  = max(strat_acc, key=strat_acc.get) if strat_acc else "n/a"

    if agent == "momentum":
        changes = (
            f"1. Review signal conditions for `{worst_strat}` — lowest accuracy "
            f"({strat_acc.get(worst_strat, 0):.0%}) this quarter.\n"
            f"2. Verify adx_trend_threshold calibration for stocks with stop_source=atr_fallback "
            f"(accuracy: {accuracy['stop_source_accuracy'].get('atr_fallback', 0):.0%} "
            f"vs native: {accuracy['stop_source_accuracy'].get('native', 0):.0%}).\n"
            f"3. Best-performing strategy this quarter: `{best_strat}` "
            f"({strat_acc.get(best_strat, 0):.0%}) — review conditions for replication."
        )
    elif agent == "reviewer":
        changes = (
            f"1. Re-examine sector_profile defaults for stocks using `{worst_strat}` "
            f"— backtest gate thresholds may need adjustment.\n"
            f"2. Vol_tier accuracy spread: {accuracy['vol_tier_accuracy']}. "
            f"Review vol_tier classification criteria for outliers.\n"
            f"3. Confirm adx_trend_threshold norms are still valid for each sector class."
        )
    else:  # risk
        changes = (
            f"1. Catalyst accuracy review: compare scenario deadlines vs actual outcomes "
            f"for {accuracy['buy_sell_count']} signals this quarter.\n"
            f"2. Probability split calibration: check bear/base/bull splits for `{worst_strat}` stocks "
            f"(worst accuracy {strat_acc.get(worst_strat, 0):.0%}).\n"
            f"3. Review catalyst types — ensure milestone vs moat_wall vs financial split is accurate."
        )

    trend_warning = ""
    if trends and trends.get("persistent_worst_strategies"):
        persistent = trends["persistent_worst_strategies"]
        n_quarters  = trends.get("quarters_analyzed", "?")
        trend_warning = (
            f"\n\n### Multi-quarter trend warning\n"
            f"PERSISTENT_UNDERPERFORMER: {persistent} has been the worst strategy "
            f"for 2+ of the last {n_quarters} quarters. "
            f"Consider removing from best_strategy rotation or reworking signal conditions fundamentally.\n"
        )
    if trends and trends.get("accuracy_trend") == "declining":
        trend_warning += (
            f"\nSYSTEMIC_DECLINE: Overall accuracy has declined 3+ quarters in a row "
            f"({trends.get('recent_accuracies')}). "
            f"Review core strategy assumptions.\n"
        )

    agent_num = {"momentum": 5, "reviewer": 2, "risk": 3}[agent]
    return (
        f"# Improvement recommendations — {ql}\n"
        f"Generated by Agent 6 (Auditor) on {TODAY}\n\n"
        f"## Agent {agent_num} — {agent}\n\n"
        f"### Recommended changes\n{changes}\n\n"
        f"### Reasoning\n"
        f"Overall signal accuracy: {accuracy['accuracy_rate']:.0%} across "
        f"{accuracy['buy_sell_count']} buy/sell signals (90-day window).\n"
        f"Strategy breakdown: {json.dumps(accuracy['strategy_accuracy'])}\n"
        f"{trend_warning}"
    )


def run():
    ql   = _quarter_label()
    base = pathlib.Path.home() / ".openclaw"

    _log.info("%s audit starting — pulling 90 days of signals...", ql)
    signals   = db.get_recent_signals(days=90)
    positions = db.get_open_positions()
    _log.info("%d signals, %d open positions", len(signals), len(positions))

    _log.info("computing directional accuracy...")
    accuracy = compute_accuracy(signals)
    _log.info("accuracy rate: %.0f%% (%d buy/sell signals evaluated)",
              accuracy["accuracy_rate"] * 100, accuracy["buy_sell_count"])

    for agent in ("momentum", "reviewer", "risk"):
        ws = f"workspace-{agent}"
        improvement_path = base / ws / "improvement.md"
        improvement_json_path = base / ws / "improvement.json"
        memory_path      = base / ws / "MEMORY.md"

        trends = _read_memory_trends(agent)
        if trends.get("persistent_worst_strategies"):
            _log.warning("SE-3 trend detected for %s: persistent underperformers=%s, trend=%s",
                         agent, trends["persistent_worst_strategies"], trends.get("accuracy_trend"))

        body = build_improvement(accuracy, agent, trends=trends)
        _write_file(improvement_path, body)

        imp_json = build_improvement_json(accuracy, agent, quarter=ql)
        if not DRY_RUN:
            improvement_json_path.parent.mkdir(parents=True, exist_ok=True)
            improvement_json_path.write_text(json.dumps(imp_json, indent=2))
            _log.info("wrote %s", improvement_json_path)
        else:
            _log.info("dry-run: would write %s", improvement_json_path)

        strat_acc = accuracy["strategy_accuracy"]
        mem_entry = (
            f"## {ql} — {TODAY}\n"
            f"- Overall signal accuracy: {accuracy['accuracy_rate']:.0%}\n"
            f"- Best strategy: {max(strat_acc, key=strat_acc.get, default='n/a')}\n"
            f"- Worst strategy: {min(strat_acc, key=strat_acc.get, default='n/a')}\n"
        )
        _append_file(memory_path, mem_entry)

    if not DRY_RUN:
        db.log_action(agent_id=6, agent_name="auditor",
                      action="quarterly_audit", status="success",
                      details={"period": ql, "signals_reviewed": len(signals),
                               "accuracy_rate": accuracy["accuracy_rate"]})

    _log.info("done — improvement.md + MEMORY.md written for momentum, reviewer, risk")
    return accuracy


if __name__ == "__main__":
    run()
