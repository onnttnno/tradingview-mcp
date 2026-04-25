---
schedule: "0 9 * * 1"
timezone: America/New_York
---

# Reviewer heartbeat — every Monday at 09:00 ET

## Weekly run — full watchlist review

```bash
python3 ~/.openclaw/tools/heartbeat_reviewer.py
```

Full logic is in `~/.openclaw/tools/heartbeat_reviewer.py`:
1. Read `improvement.md` if newer than last run (alert LLM to apply classification changes)
2. Get full watchlist from hedgedb
3. For each stock: check sector_profile → run backtest gate (`trading.py compare`) → check milestone ratio integrity → upsert sector_profile with gate result → log to audit_log
4. Flag any gate FAIL or milestone ratio warnings for LLM review (Phase A fundamental review)
5. Pass `rescore_requested: true` results to Orchestrator → Telegram summary

## On-demand run — new ticker after Agent 1

Triggered by Orchestrator when Agent 1 adds a new ticker:
```
Message: "Review [TICKER] — new watchlist addition"
```
After Phase C PASS → Orchestrator passes output JSON to Agent 3 (Risk Modeler).
After Phase C FAIL → Orchestrator notifies user via Telegram, halts pipeline.
