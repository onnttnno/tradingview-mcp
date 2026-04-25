---
schedule: "15 16 * * 1-5"
timezone: America/New_York
---

# Daily momentum scan — 4:15 PM ET, Monday–Friday

```bash
python3 ~/.openclaw/tools/heartbeat_momentum.py
```

Full logic is in `~/.openclaw/tools/heartbeat_momentum.py`:
1. Read `improvement.md` if newer than last run (alert LLM to apply changes)
2. Get watchlist from hedgedb
3. For each stock: load sector_profile → get_scenarios (bull/bear targets) → fetch live technical → compute stop_loss → fetch sentiment → compute signal via signal_engine → write to hedgedb
4. If any stop_loss_breached: print 🔴 STOP BREACHED alert for Orchestrator → immediate Telegram
5. Pass all signal JSONs to Orchestrator for daily digest
6. Log agent run to audit_log
7. Ping BetterUptime heartbeat:
   ```bash
   curl -s https://betteruptime.com/api/v1/heartbeat/YOUR_HEARTBEAT_ID > /dev/null
   ```
