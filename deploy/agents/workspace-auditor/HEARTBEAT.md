---
schedule: "0 9 1-7 1,4,7,10 6"
timezone: America/New_York
condition: "weekday == Saturday"
---

# Quarterly strategy audit — first Saturday of Jan, Apr, Jul, Oct at 9:00 AM ET

```bash
python3 ~/.openclaw/tools/heartbeat_auditor.py
```

Full logic is in `~/.openclaw/tools/heartbeat_auditor.py`:
1. Pull 90 days of signals from hedgedb
2. Pull all open positions from hedgedb
3. For each ticker: fetch current price via `trading.py price` → compute directional accuracy
4. Compute accuracy by best_strategy, vol_tier, stop_loss_source (pure math)
5. Write `improvement.md` to workspace-momentum, workspace-reviewer, workspace-risk
6. Append quarterly summary to `MEMORY.md` in each of those dirs
7. Log audit to audit_log
8. Send full audit report to Telegram via Orchestrator
