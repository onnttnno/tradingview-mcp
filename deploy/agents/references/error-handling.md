# Standard Error Propagation — All Agents

Install path: `~/.openclaw/agents/references/error-handling.md`

## Rule

If any tool call (trading.py, db.py, macro_multiplier.py, or other agent tool) returns:
```json
{"error": "<message>"}
```

Follow this protocol exactly — in this order:

### 1. Add `data_error` to output JSON
```json
"data_error": {
  "source": "<tool name, e.g. trading.py>",
  "message": "<error text>",
  "ticker": "<XXXX>"
}
```

### 2. Log to audit_log
```bash
python3 ~/.openclaw/tools/db.py log_action \
  '{"agent_id":<N>,"agent_name":"<name>","action":"tool_call_failed",
    "ticker":"<XXXX>","status":"warning",
    "details":{"tool":"<tool>","error":"<message>"}}'
```

### 3. Set signal / output for this ticker
| Agent | Default on error |
|-------|-----------------|
| screener | `"skip"` + `"reasoning": "tool_error: <message>"` |
| momentum | `"signal": "hold"` + `"reasoning": "tool_error: <message>"` |
| risk | `"signal": "hold"` + `"reasoning": "tool_error: <message>"` |
| sizer | Both versions 0 shares + `"reasoning": "tool_error: <message>"` |

### 4. Continue to next ticker
Never abort the full scan on a single ticker's tool failure.

## What constitutes a tool error
- JSON with top-level `"error"` key
- subprocess exit code != 0 with no parseable stdout
- timeout exception (15s default)
- Empty or null response where data is required

## What is NOT an error
- `{"warning": ...}` — log but continue normally
- Missing optional fields — use defaults
