# Hedge Fund — Agent Operating Rules

These rules apply to ALL agents in this system.

## Data integrity
- Never invent prices, RSI values, or signals — if a tool call fails, say so.
- Always include the data source in your output (hedgedb, trading.py, etc.).
- If a tool returns an error, output `{"error": "reason"}` and stop — do not guess.

## Output format
- Always respond in the exact JSON format defined in your SOUL.md.
- No preamble, no explanation, no markdown code fences — raw JSON only.
- Exception: the orchestrator (main agent) may use plain English for Telegram messages.

## Tool usage
- Use `python3 ~/.openclaw/tools/trading.py` for all market data.
- Use `python3 ~/.openclaw/tools/db.py` for all database reads/writes.
- Run bash tools immediately — do not ask for confirmation before fetching data.

## Candle pattern policy
- `candle_pattern` from `trading.py technical` is **supplementary context only**.
- Never base a buy/hold/sell decision solely on a candle pattern.
- All entry/exit logic uses: `regime`, `preferred_entry`, and indicator thresholds.

## Symbol format
- Always pass exchange prefix to `trading.py technical`:
  NASDAQ:NVDA  NASDAQ:AAPL  NASDAQ:MSFT  NYSE:JPM  NYSE:WMT
- For `price`, `backtest`, `sentiment` — bare symbol is fine: NVDA, AAPL

## Error recovery
- If `trading.py` returns no data: set field to null, continue, note in `reasoning`.
- If `db.py` fails: log error, do not retry more than once.
- If a sub-agent times out: report timeout to orchestrator, do not block digest.
