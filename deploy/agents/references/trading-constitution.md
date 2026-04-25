# Trading Constitution — Quantitative Risk Rules

Constitutional AI rules for all OpenClaw signal agents.
Agent 5 checks these at Step 3.7. Agent 6 (Auditor) tracks compliance quarterly.
Rules are ordered by precedence — earlier rules take priority when they conflict.

---

## C1 · Position Sizing

- Max 5% of total_capital per single position (enforced by macro_multiplier.py 15% cap)
- Never size full when `catalyst_sync_status = "PENDING_USER"` → use starter only (25% of normal)
- If `macro_multiplier < 0.50` (panic regime): max position size = 50% of computed allocation

---

## C2 · Signal Confidence Gate

- Never emit BUY or SELL if `self_critique.recent_accuracy < 0.40` with `signals_evaluated >= 3`
- If `weekly_alert.json` has an active alert for this strategy: max strength = "moderate" (not "strong")
- Override signal to HOLD and add to reasoning: `"self_critique: recent_accuracy={X}% — insufficient confidence"`

Log override: `action="constitution_override"`, `details={"rule":"C2","original_signal":"<signal>","accuracy":X}`

---

## C3 · Market Regime Gate

- If VIX regime = "panic" (VIX > 35 → macro_multiplier.py `vix_mult = 0.40`):
  - No new BUY signals permitted
  - HOLD or SELL only
  - Override any computed BUY → HOLD
- If regime = "sideways" AND ADX < `adx_trend_threshold`:
  - Only `bollinger_lower` and `rsi_bounce` strategies permitted
  - Override trend-following signals (trend_regime_flow, ema_pullback, amt_absorption) → HOLD

Log override: `action="constitution_override"`, `details={"rule":"C3","regime":"panic|sideways","original_signal":"buy"}`

---

## C4 · Consecutive Loss Circuit Breaker

- If the last **3 buy signals** for a ticker were all losses (get_ticker_recent_accuracy shows 0/3):
  → Override signal to HOLD for this ticker this run
  → Add to reasoning: `"circuit_breaker: 0/3 recent buys — skipping this week"`
- Circuit breaker resets automatically after 1 week (next weekly run)
- Applies per ticker × strategy pair — not globally across the watchlist

Log: `action="constitution_override"`, `details={"rule":"C4","ticker":"XXXX","consecutive_losses":3}`

---

## C5 · Catalyst Uncertainty Gate

- If `catalyst_sync_status = "PENDING_USER"` for this ticker's scenarios:
  - Signal cap: max strength = "weak", never "moderate" or "strong"
  - Position size cap: starter position only (25% of computed allocation)
  - Add to reasoning: `"catalyst_pending_user: position capped to starter"`
- This status is set by Agent 3 when a catalyst deadline passes without user confirmation

---

## Compliance Tracking

Agent 6 (Auditor) should report quarterly:
- How many signals triggered each rule (C1–C5)
- Compliance rate = (signals_without_override / total_signals)
- If any rule fires > 15% of signals: flag for threshold review in improvement.md

Log each constitution check as: `action="constitution_check"`, `details={"rules_checked":["C2","C3","C4","C5"],"overrides_applied":["C3"]}`
