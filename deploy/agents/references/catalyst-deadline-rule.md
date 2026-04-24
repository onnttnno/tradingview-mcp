# Catalyst Deadline Rule — Agent 3 (Risk)

Install path: `~/.openclaw/agents/references/catalyst-deadline-rule.md`

## Step 4.0 — Deadline sweep (run before Step 4A on every weekly refresh)

For each catalyst where **today >= deadline + 1 day** AND **catalyst_status = "active"**:

### 1. Do NOT mark as failed automatically

Auto-failing without user confirmation silently shifts probabilities. Deadlines are
often conservative estimates. Always ask first.

### 2. Send Telegram escalation via Orchestrator

```
⏰ [TICKER] — Catalyst deadline passed
Catalyst: <objective>
Deadline was: <deadline>
Status: Still "active" — no confirmation received.

Was this catalyst:
A) Achieved — move to PASSED → apply on_pass probability shift
B) Failed   — move to FAILED → apply on_fail probability shift
C) Extended — update deadline to [ask for new date]

Reply A, B, or C (+ new date if C).
```

### 3. Set `catalyst_sync_status = "PENDING_USER"` in DB

```bash
python3 ~/.openclaw/tools/db.py upsert_milestone \
  '{"ticker":"XXXX","catalyst_sync_status":"PENDING_USER"}'
```

### 4. Log to audit_log

```bash
python3 ~/.openclaw/tools/db.py log_action \
  '{"agent_id":3,"agent_name":"risk","action":"catalyst_deadline_pending_user",
    "ticker":"XXXX","status":"warning",
    "details":{"deadline":"<deadline>","catalyst":"<objective>"}}'
```

### 5. Do NOT update probabilities until user replies

Probabilities remain unchanged. Position hint falls back to `starter` while
`catalyst_sync_status = "PENDING_USER"` (see workspace-risk/SOUL.md Rules section).

## After user replies

| Reply | Action |
|-------|--------|
| A — Achieved | Set status = "PASSED", apply `on_pass` probability shift, proceed to Step 4A |
| B — Failed | Set status = "FAILED", apply `on_fail` probability shift, proceed to Step 4A |
| C — Extended | Update deadline to new date, keep status = "active", set `catalyst_sync_status = "SYNCED"` |

## Parsing deadline formats

| Format | Interpretation |
|--------|---------------|
| `"2025-Q3"` | End of Q3 = 2025-09-30 |
| `"2025-Q4"` | End of Q4 = 2025-12-31 |
| `"2025-12-31"` | Exact ISO date |
| `"2026-H1"` | End of H1 = 2026-06-30 |
