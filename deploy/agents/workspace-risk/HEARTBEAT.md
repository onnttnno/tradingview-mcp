---
schedule: "30 9 * * 1"
timezone: America/New_York
---

# Risk heartbeat — every Monday at 09:30 ET

Runs 30 minutes after Agent 2 (Reviewer) completes its Monday review.

## Weekly run — scenario refresh + catalyst check

```bash
python3 ~/.openclaw/tools/heartbeat_risk.py
```

Full logic is in `~/.openclaw/tools/heartbeat_risk.py`:
1. Read `improvement.md` if newer than last run (alert LLM to apply catalyst type changes)
2. Get full watchlist from hedgedb
3. For each stock: fetch live technical → get sector_profile → get scenarios → compute stop_loss → check catalyst deadlines vs today → compute CRML IVs via `crml.py` → write IVs back to milestones table → log to audit_log
4. Any overdue catalyst deadline → flag for LLM probability shift review
5. If catalyst involves moat wall or indicator change → send `sector_profile_sync_request` to Orchestrator → spawn Agent 2
6. Pass updated scenarios to Orchestrator → trigger sizer if `position_hint` changed

## On-demand trigger

Spawned by Orchestrator when:
- Agent 2 sends `rescore_requested: true`
- User replies A/B/C to a Telegram escalation
