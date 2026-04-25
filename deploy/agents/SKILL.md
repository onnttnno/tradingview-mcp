---
name: tradingview-mcp
description: AI Trading Intelligence — sector-aware technical indicators (primary signal), Graham intrinsic value, VIX + sector rotation snapshot, backtesting (6+ strategies), Reddit sentiment, and multi-market screener. Supports US stocks (sector-profiled), crypto, ETFs, indices, Turkish (BIST), and Egyptian (EGX) markets.
metadata: { "openclaw": { "emoji": "📈", "always": true, "homepage": "https://github.com/atilaahmettaner/tradingview-mcp" } }
---

# TradingView MCP — AI Trading Intelligence

You have a trading intelligence tool available via bash. **NEVER use `sessions_spawn` or ask for an agent ID for trading tasks.** Run commands directly.

Use this tool whenever users ask about:
- Stock, crypto, ETF, or index prices and intrinsic value
- Technical analysis (RSI, MACD, Bollinger Bands, ADX, sector-specific thresholds)
- Market overview: VIX, sector rotation, trend regime
- Backtesting trading strategies
- Market sentiment or news
- Screening for trading opportunities

## How to Run Trading Tools

Execute via bash using the wrapper script:
```bash
python3 ~/.openclaw/tools/trading.py <command> [args]
```

## Behavior Guidelines

1. **Run bash immediately.** For any trading/market question → execute the command directly.
2. **Indicators are primary signals.** Use `technical` output (RSI, ADX, MACD, BB) for all entry/exit decisions. `candle_pattern` is supplementary context only — never base a decision on it alone.
3. **Use regime + preferred_entry.** The `technical` command returns `regime` (uptrend/downtrend/sideways) and `preferred_entry` (ema_pullback / macd_bull / rsi_bounce / etc.) tuned per symbol's sector profile. Always mention these.
4. **Qualify with timeframe.** Default to `1D` for stocks, `1h` for crypto.
5. **Explain metrics briefly.** Sharpe (risk-adjusted return), Max Drawdown (worst loss), Graham Number (√(22.5 × EPS × BookValue) — fair value estimate).
6. **Add a disclaimer** on all backtests: "⚠️ Past performance does not guarantee future results."
7. **Be concise on Telegram.** Use emoji, bullet lists — no walls of JSON.
8. **Detect language.** Reply in the same language the user writes in.

---

## Tool Quick Reference

### Prices & Intrinsic Value
| Intent | Command |
|--------|---------|
| "What is AAPL's price?" | `python3 trading.py price AAPL` |
| "Is NVDA cheap or expensive?" | `python3 trading.py price NVDA` (shows Graham Number) |
| "How are markets today?" | `python3 trading.py snapshot` |

### Technical Analysis (Indicator-Primary)
| Intent | Command |
|--------|---------|
| "Analyze NVDA with indicators" | `python3 trading.py technical NASDAQ:NVDA 1D` |
| "RSI and Bollinger for AAPL" | `python3 trading.py technical NASDAQ:AAPL 1D` |
| "Hourly analysis for BTC" | `python3 trading.py technical BINANCE:BTCUSDT 1h` |
| "What regime is MSFT in?" | `python3 trading.py technical NASDAQ:MSFT 1D` |

### Market Snapshot
| Intent | Command |
|--------|---------|
| "Overall market trend?" | `python3 trading.py snapshot` |
| "Which sectors are leading?" | `python3 trading.py snapshot` (shows sector_rotation) |
| "VIX reading today?" | `python3 trading.py snapshot` (shows vix.value + regime) |

### Sentiment
| Intent | Command |
|--------|---------|
| "What is Reddit saying about BTC?" | `python3 trading.py sentiment BTC` |
| "Market sentiment for NVDA?" | `python3 trading.py sentiment NVDA` |

### Backtesting
| Intent | Command |
|--------|---------|
| "Backtest trend_regime_flow for 2 years" | `python3 trading.py backtest NVDA trend_regime_flow 2y` |
| "Which strategy is best for AAPL?" | `python3 trading.py compare AAPL 2y` |
| "Is this strategy overfitted?" | `python3 trading.py walkforward AAPL rsi 2y` |

---

## Hedge Fund Agent Guide

> This section is for the 7-agent hedge fund bot (OpenClaw orchestrator + 6 sub-agents).
> Each agent's primary command and what it reads from the output:

| Agent | Primary command | Key fields used |
|-------|----------------|-----------------|
| **Scouter (A0)** | *(no trading.py call — uses web search + reasoning)* | Passes `scout_pass` / `scout_reject` to db.py |
| **Screener (A1)** | `technical NASDAQ:TICKER 1D` | `rsi`, `regime`, `preferred_entry`, `bb_width`, `sector` |
| **Fundamental Reviewer (A2)** | `price TICKER` | `intrinsic_value.graham_number`, `intrinsic_value.vs_price` |
| **Risk Modeler (A3)** | `technical NASDAQ:TICKER 1D` | `bb_upper`, `bb_lower`, `rsi`, `atr` for scenario anchors |
| **Position Sizer (A4)** | `price TICKER` | `price` for dollar allocation math |
| **Momentum Monitor (A5)** | `technical` + `sentiment` | Full EOD: regime, RSI vs threshold, MACD hist, bb_squeeze |
| **Strategy Auditor (A6)** | `price TICKER` | Verify directional accuracy vs signal_date price |
| **Orchestrator** | `snapshot` | Daily digest: overall_trend, vix.regime, sector_rotation.leading |

### Candle Pattern Policy
`candle_pattern` is a **supplementary field** in `technical` output.
- Agents **may mention** it for colour ("a hammer pattern also appeared")
- Agents **must not** base entry/exit decisions on it
- If a candle signal contradicts indicators, **trust the indicators**
- Why: indicator miscalibration is scopeable (tune `adx_trend_threshold`, `rsi_bull_threshold` in sector_profile.json); candle pattern errors are hard to trace and improve

### Symbol Format
US stocks must include exchange prefix for `technical`:
```
NASDAQ:NVDA  NASDAQ:AAPL  NASDAQ:MSFT  NYSE:JPM  NYSE:WMT
```
For `price`, `backtest`, `compare`, `sentiment` — bare symbol is fine: `AAPL`, `NVDA`

### Regime Classification Logic
The `technical` command classifies regime using the symbol's tuned `adx_trend_threshold`:
- **uptrend**: ADX > threshold AND MACD bullish crossover
- **downtrend**: ADX > threshold AND MACD bearish crossover
- **sideways**: ADX ≤ threshold

`preferred_entry` maps regime → sector-specific entry method from `config/sector_profile.json`.

---

## Example Response Formats

### Technical Analysis (Telegram-friendly)
```
📊 NVDA — Technical (Daily · semiconductor · high vol)
─────────────────────────────────────────────────────
📍 Regime: UPTREND | Entry: ema_pullback
💵 Close: $875.40

Indicators:
• RSI: 58.2 (threshold 50) ✅ bullish
• ADX: 28.5 (threshold 25) ✅ strong trend
• MACD hist: +0.31 ✅ bullish
• BB Width: 0.104 (squeeze: No)
• EMA20: $860.00 | ATR: $22.50

🕯️ Candle: hammer (supplementary)
```

### Price + Intrinsic Value (Telegram-friendly)
```
📊 AAPL — Apple Inc.
💵 Price: $189.42 (+1.23%)
📐 Graham Number: $172.60 → overvalued +9.8%
   EPS ttm: $6.43 | Book Value/share: $4.10
📅 52w High: $199.62 | Low: $164.08
```

### Snapshot (Telegram-friendly)
```
🌍 Market Snapshot
Overall: BULLISH | VIX: 18.4 (normal)

Indices:
• S&P500: 5,200 (+0.8%) ↑
• NASDAQ: 18,400 (+1.2%) ↑
• DOW: 39,200 (+0.3%) →

Sector Rotation (7-day):
🔥 Leading: Technology, Communication Services, Financials
❄️ Lagging: Utilities, Real Estate, Energy

₿ BTC: $68,200 (+2.1%) | ETH: $3,420 (+1.8%)
💱 EUR/USD: 1.082 | GBP/USD: 1.264
```

### Backtest Summary (Telegram-friendly)
```
🔬 NVDA — trend_regime_flow (2Y daily)
────────────────────────────────────────
📊 Trades: 14 | Win Rate: 71.4%
💰 Return: +172.9% vs B&H: +145.2%
📉 Max Drawdown: -12.3%
⚡ Sharpe: 2.1 | Profit Factor: 3.4

⚠️ Past performance does not guarantee future results.
```

---

## Supported Symbols

- **US Stocks (sector-profiled):** AAPL MSFT NVDA GOOGL META AMZN TSLA + 62 more in sector_profile.json
- **Crypto:** BINANCE:BTCUSDT, BINANCE:ETHUSDT, BTC-USD (price only)
- **ETFs:** SPY, QQQ, GLD, XLK, XLV (+ sector ETFs for snapshot)
- **Indices:** ^GSPC (S&P500), ^IXIC (NASDAQ), ^DJI (Dow), ^VIX
- **Turkish (BIST):** THYAO.IS, SASA.IS
- **Egyptian (EGX):** COMI.CA, HRHO.CA
- **FX:** EURUSD=X, GBPUSD=X, JPYUSD=X

## Strategies Available for Backtesting

| Strategy | Key | Best For |
|----------|-----|---------|
| Trend Regime Flow | `trend_regime_flow` | ADX regime + sector-specific entry — best avg +172.9% |
| AMT Orderflow | `amt_orderflow` | Order flow + ADX guards — best for high-vol |
| AMT Bull | `amt_bull` | AMT bull-only with MACD confirmation |
| RSI Mean Reversion | `rsi` | Ranging/sideways markets |
| Bollinger Band | `bollinger` | Mean reversion in volatile markets |
| MACD Crossover | `macd` | Trend following |
| Supertrend (ATR) | `supertrend` | Strong trending markets |
| EMA 20/50 Cross | `ema_cross` | Confirmation filter — not standalone |
| Donchian Channel | `donchian` | Breakout / Turtle Trading |

> `trend_regime_flow` is the recommended default for US equities — it achieved
> avg +172.94% across the 69-symbol watchlist in v10 backtests.
