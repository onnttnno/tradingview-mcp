#!/usr/bin/env python3
"""
Trading rule constants for OpenClaw financial tools.
Install path: ~/.openclaw/tools/constants.py

All magic numbers used in signal_engine.py, crml.py, macro_multiplier.py,
and trading.py live here so they can be found, documented, and tuned in one place.
"""

# ── Graham & Dodd valuation ───────────────────────────────────────────────────
# Theoretical maximum P/E × P/BV for a "fairly valued" stock
# Source: Security Analysis, Graham & Dodd (6th ed.)
GRAHAM_MULTIPLIER = 22.5

# ── VIX regime boundaries (CBOE standard) ────────────────────────────────────
# Used in macro_multiplier.py to classify market fear level
VIX_LOW_FEAR     = 15.0   # VIX < 15  → low_fear
VIX_NORMAL_MAX   = 25.0   # VIX 15–25 → normal
VIX_ELEVATED_MAX = 35.0   # VIX 25–35 → elevated_fear; > 35 → panic

# ── Macro multiplier bounds ───────────────────────────────────────────────────
# Final combined multiplier is clamped to this range before applying to position size
MACRO_MULT_MIN = 0.25   # worst case: never size below 25% of base
MACRO_MULT_MAX = 1.00   # best case: full base size (no increase above base)

# ── CRML position signal thresholds (MOS%) ───────────────────────────────────
# Margin of Safety % required to qualify for each position size tier
# Source: Lynch/CRML framework used in Agent 3
CRML_FULL_THRESHOLD    = 0.30   # MOS ≥ 30% → FULL position
CRML_HALF_THRESHOLD    = 0.15   # MOS 15–30% → HALF position
CRML_STARTER_THRESHOLD = 0.00   # MOS 0–15% → STARTER
# MOS < 0 → AVOID (current price exceeds intrinsic value)

# ── Accuracy assessment ───────────────────────────────────────────────────────
# A signal is considered "correct" if price moves > this % in the expected direction
# Used in heartbeat_auditor.py to compute directional accuracy
ACCURACY_THRESHOLD_PCT = 2.0

# ── ATR defaults ─────────────────────────────────────────────────────────────
# Fallback ATR multiplier for stop-loss when sector_profile has no atr_mult
DEFAULT_ATR_MULT = 1.5

# ── RSI / ADX defaults ───────────────────────────────────────────────────────
DEFAULT_ADX_THRESHOLD    = 25   # ADX > 25 = trending market
DEFAULT_RSI_BULL         = 50   # RSI > 50 = bullish bias
DEFAULT_RVI_OVERBOUGHT   = 70   # RVI > 70 = overbought (sell signal for rsi_bounce)
DEFAULT_RVI_OVERSOLD     = 30   # RVI < 30 = oversold

# ── Portfolio hard caps ───────────────────────────────────────────────────────
# Maximum single-stock allocation as a fraction of total capital
MAX_SINGLE_POSITION_PCT = 0.15  # 15%
