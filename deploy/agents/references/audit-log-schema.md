# Audit Log Schema — All Agents

Install path: `~/.openclaw/agents/references/audit-log-schema.md`

All `log_action` calls must include exactly these 6 fields. The schema is validated in
`db.py log_action()` — missing or invalid fields raise a ValueError that will appear in
the agent's error output.

## Required fields

| Field | Type | Valid values | Notes |
|-------|------|-------------|-------|
| `agent_id` | int ≥ 0 | 0–6 | 0=scouter, 1=screener, 2=reviewer, 3=risk, 4=sizer, 5=momentum, 6=auditor |
| `agent_name` | str | scouter, screener, reviewer, risk, sizer, momentum, auditor, orchestrator | Must match set exactly |
| `action` | str (non-empty) | Any descriptive string | e.g. "eod_scan", "tool_call_failed", "applied_improvement_md" |
| `ticker` | str or null | XXXX or null | Required for per-stock actions; null for system-level actions |
| `details` | dict or null | Any JSON object | Additional context; null is acceptable |
| `status` | str | success, warning, error | Default: "success" |

## Call syntax

```bash
python3 ~/.openclaw/tools/db.py log_action \
  '{"agent_id":5,"agent_name":"momentum","action":"eod_scan",
    "ticker":"AAPL","status":"success","details":{"signal":"buy"}}'
```

## Common action names (non-exhaustive)

| action | Who uses it |
|--------|-------------|
| `eod_scan` | momentum (Agent 5) |
| `weekly_review` | reviewer (Agent 2) |
| `weekly_scenario_refresh` | risk (Agent 3) |
| `quarterly_audit` | auditor (Agent 6) |
| `tool_call_failed` | all agents |
| `applied_improvement_md` | all agents |
| `catalyst_deadline_pending_user` | risk (Agent 3) |
| `backtest_gate_fail` | reviewer (Agent 2) |
| `milestone_ratio_warning` | reviewer (Agent 2) |

## Validation errors

If you receive `ValueError: log_action: agent_name must be one of ...` — check spelling.
All valid agent names are lowercase with no spaces.
