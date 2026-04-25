#!/usr/bin/env python3
"""
CLI wrapper for tradingview-mcp — called by OpenClaw agent via bash.

Usage:
    python3 trading.py price AAPL
    python3 trading.py technical NASDAQ:NVDA [timeframe]
    python3 trading.py technical NASDAQ:NVDA [timeframe] --live
    python3 trading.py snapshot
    python3 trading.py backtest NASDAQ:AAPL rsi 1y
    python3 trading.py compare AAPL 2y
    python3 trading.py walkforward AAPL rsi 2y
    python3 trading.py sentiment BTC

Flags:
    --live   Bypass daily OHLCV cache and fetch fresh data from Yahoo Finance.
             Required for live user interactions. Omit for scheduled batch scans.

Install path: ~/.openclaw/tools/trading.py
"""
import sys
import json
import os
import pathlib
import math

# ── CLI flag: --live bypasses the daily OHLCV cache ───────────────────────────
_LIVE = "--live" in sys.argv
if _LIVE:
    sys.argv.remove("--live")

# Auto-discover site-packages for tradingview-mcp-server
SITE_PACKAGES = "/root/.local/share/uv/tools/tradingview-mcp-server/lib/python3.12/site-packages"
if os.path.exists(SITE_PACKAGES):
    sys.path.insert(0, SITE_PACKAGES)
else:
    import glob as _glob
    candidates = _glob.glob(
        os.path.expanduser(
            "~/.local/share/uv/tools/tradingview-mcp-server/lib/python*/site-packages"
        )
    )
    if candidates:
        sys.path.insert(0, candidates[0])

try:
    from tradingview_mcp.core.services.yahoo_finance_service import get_price, get_market_snapshot
    from tradingview_mcp.core.services.backtest_service import run_backtest, compare_strategies, walk_forward_backtest
    from tradingview_mcp.core.services.sentiment_service import analyze_sentiment
    from tradingview_mcp.core.services.screener_service import analyze_coin
except ImportError as e:
    print(json.dumps({"error": str(e), "fix": "Run: uv tool install tradingview-mcp-server"}))
    sys.exit(1)

# ── Local utility modules ──────────────────────────────────────────────────────
_tools_dir = pathlib.Path(__file__).parent
if str(_tools_dir) not in sys.path:
    sys.path.insert(0, str(_tools_dir))

try:
    from data_cache import cached_yf_history
    _CACHE_AVAILABLE = True
except ImportError:
    _CACHE_AVAILABLE = False

try:
    from constants import (
        GRAHAM_MULTIPLIER,
        VIX_LOW_FEAR, VIX_NORMAL_MAX, VIX_ELEVATED_MAX,
    )
except ImportError:
    GRAHAM_MULTIPLIER = 22.5
    VIX_LOW_FEAR = 15.0
    VIX_NORMAL_MAX = 25.0
    VIX_ELEVATED_MAX = 35.0


def _yf_history(symbol: str, period: str = "3mo"):
    """Fetch OHLCV history, using daily cache unless --live flag is set."""
    if _CACHE_AVAILABLE:
        return cached_yf_history(symbol, period=period, force_refresh=_LIVE)
    import yfinance as yf
    return yf.Ticker(symbol).history(period=period)


# ── helpers ────────────────────────────────────────────────────────────────────

def _parse_symbol(raw: str) -> tuple:
    """'NASDAQ:NVDA' → ('NVDA', 'NASDAQ'). Bare 'AAPL' → ('AAPL', 'NASDAQ')."""
    if ":" in raw:
        exchange, symbol = raw.split(":", 1)
        return symbol.upper(), exchange.upper()
    return raw.upper(), "NASDAQ"


def _load_sector_profile() -> dict:
    """Load config/sector_profile.json — checks project root and cwd."""
    candidates = [
        pathlib.Path(__file__).parent.parent / "config" / "sector_profile.json",
        pathlib.Path.cwd() / "config" / "sector_profile.json",
        pathlib.Path.home() / "hedge_fund" / "config" / "sector_profile.json",
    ]
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _get_symbol_profile(symbol: str, profile: dict) -> dict:
    return profile.get("symbols", {}).get(symbol.upper(), {})


def _classify_regime(adx_value, macd_crossover, adx_threshold: int) -> str:
    if adx_value is None:
        return "unknown"
    if adx_value > adx_threshold:
        return "uptrend" if macd_crossover == "Bullish" else "downtrend"
    return "sideways"


def _preferred_entry(regime: str, sym_profile: dict) -> str:
    if regime == "uptrend":
        return sym_profile.get("uptrend_entry", "ema_pullback")
    if regime == "downtrend":
        return sym_profile.get("downtrend_entry", "rsi_bounce")
    if regime == "sideways":
        return sym_profile.get("sideways_entry", "bollinger_lower")
    return "unknown"


def _intrinsic_value(symbol: str) -> dict | None:
    """Graham Number = sqrt(GRAHAM_MULTIPLIER × EPS_ttm × BookValue/share). Null for crypto/ETFs."""
    try:
        import yfinance as yf
        info = yf.Ticker(symbol).info
        eps = info.get("trailingEps")
        bv = info.get("bookValue")
        price = info.get("regularMarketPrice") or info.get("currentPrice")
        if eps and bv and eps > 0 and bv > 0:
            graham = round(math.sqrt(GRAHAM_MULTIPLIER * eps * bv), 2)
            vs = None
            if price and price > 0:
                diff_pct = round((price - graham) / graham * 100, 1)
                sign = "+" if diff_pct > 0 else ""
                vs = f"{'overvalued' if diff_pct > 0 else 'undervalued'} {sign}{diff_pct}%"
            return {
                "graham_number": graham,
                "eps_ttm": round(eps, 2),
                "book_value_per_share": round(bv, 2),
                "vs_price": vs,
            }
    except Exception:
        pass
    return None


def _vix_regime(vix: float) -> str:
    if vix < VIX_LOW_FEAR:
        return "low_fear"
    if vix < VIX_NORMAL_MAX:
        return "normal"
    if vix < VIX_ELEVATED_MAX:
        return "elevated_fear"
    return "panic"


def _7d_return(ticker: str) -> float | None:
    try:
        hist = _yf_history(ticker, period="1mo")
        if hist is not None and len(hist) >= 7:
            ret = (hist["Close"].iloc[-1] / hist["Close"].iloc[-8] - 1) * 100
            return round(ret, 2)
    except Exception:
        pass
    return None


# ── commands ───────────────────────────────────────────────────────────────────

cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
args = sys.argv[2:]

try:
    # ── price ──────────────────────────────────────────────────────────────────
    if cmd == "price":
        symbol = args[0]
        data = get_price(symbol)
        # Intrinsic value for stocks only (skip crypto BTC-USD, indices ^GSPC, FX)
        if "-" not in symbol and "^" not in symbol and "=" not in symbol:
            data["intrinsic_value"] = _intrinsic_value(symbol)
        else:
            data["intrinsic_value"] = None
        print(json.dumps(data, indent=2))

    # ── technical ──────────────────────────────────────────────────────────────
    elif cmd == "technical":
        raw = args[0]
        timeframe = (args[1].upper() if len(args) > 1 else "1D").replace("1D", "1D")

        symbol, exchange = _parse_symbol(raw)
        profile = _load_sector_profile()
        sym_profile = _get_symbol_profile(symbol, profile)

        result = analyze_coin(symbol, exchange, timeframe)
        if "error" in result:
            print(json.dumps(result))
        else:
            adx_data   = result.get("adx")              or {}
            macd_data  = result.get("macd")              or {}
            bb_data    = result.get("bollinger_bands")   or {}
            ema_data   = result.get("ema")               or {}
            atr_data   = result.get("atr")               or {}
            rsi_data   = result.get("rsi")               or {}
            vol_data   = result.get("volume_analysis")   or {}
            stoch_data = result.get("stochastic")        or {}
            sr_data    = result.get("support_resistance") or {}
            ms_data    = result.get("market_structure")  or {}
            rvi_data   = result.get("rvi")
            macd_slope = result.get("macd_slope")
            vwap_data  = result.get("vwap")

            adx_val       = adx_data.get("value")
            macd_cross    = macd_data.get("crossover", "Neutral")
            adx_threshold = sym_profile.get("adx_trend_threshold", 25)
            rsi_threshold = sym_profile.get("rsi_bull_threshold", 50)
            regime        = _classify_regime(adx_val, macd_cross, adx_threshold)

            # Fetch OHLCV history for backtest-parity indicators
            # (AMT, Orderflow Delta, EMA60, Supertrend — not available in TV snapshot)
            # Uses daily cache unless --live flag passed.
            amt_data = of_data = ema60_val = supertrend_sig = None
            try:
                from tradingview_mcp.core.services.indicators_calc import (
                    calc_amt, calc_orderflow_delta, calc_ema, calc_supertrend,
                )
                hist = _yf_history(symbol, period="3mo")
                if hist is not None and len(hist) >= 20:
                    cl  = list(hist["Close"])
                    hi  = list(hist["High"])
                    lo  = list(hist["Low"])
                    vol = [float(v) for v in hist["Volume"]]
                    amt    = calc_amt(cl, hi, lo, vol, period=20,
                                     vah_mult=sym_profile.get("vah_mult", 1.0))
                    of     = calc_orderflow_delta(hi, lo, cl, vol)
                    ema60s = calc_ema(cl, 60)
                    st     = calc_supertrend(hi, lo, cl)
                    n = -1
                    amt_data = {
                        "poc":   round(amt["poc"][n], 4)   if amt["poc"][n]   else None,
                        "vah":   round(amt["vah"][n], 4)   if amt["vah"][n]   else None,
                        "val":   round(amt["val"][n], 4)   if amt["val"][n]   else None,
                        "state": amt["state"][n],
                    }
                    of_data = {
                        "delta":     round(of["delta"][n], 2)     if of["delta"][n]     else None,
                        "cum_delta": round(of["cum_delta"][n], 2) if of["cum_delta"][n] else None,
                    }
                    ema60_val     = round(ema60s[n], 4) if ema60s[n] else None
                    st_dir        = st["direction"][n]
                    supertrend_sig = "bullish" if st_dir == 1 else "bearish" if st_dir == -1 else None
            except Exception:
                pass

            output = {
                "symbol": symbol,
                "exchange": exchange,
                "timeframe": timeframe,
                "sector":   sym_profile.get("sector"),
                "vol_tier": sym_profile.get("vol_tier"),
                "close": (result.get("price_data") or {}).get("close"),
                "regime": regime,
                "preferred_entry": _preferred_entry(regime, sym_profile),
                "candle_pattern": None,
                "indicators": {
                    # RSI
                    "rsi":                rsi_data.get("value"),
                    "rsi_signal":         rsi_data.get("signal"),
                    "rsi_direction":      rsi_data.get("direction"),
                    "rsi_bull_threshold": rsi_threshold,
                    # ADX + directional movement
                    "adx":                adx_val,
                    "adx_trend_threshold": adx_threshold,
                    "adx_plus_di":        adx_data.get("plus_di"),
                    "adx_minus_di":       adx_data.get("minus_di"),
                    "adx_di_signal":      adx_data.get("di_signal"),
                    # MACD
                    "macd":               macd_data.get("macd_line"),
                    "macd_signal_line":   macd_data.get("signal_line"),
                    "macd_hist":          macd_data.get("histogram"),
                    "macd_crossover":     macd_cross,
                    "macd_slope_signal":  macd_slope.get("signal") if macd_slope else None,
                    # Bollinger Bands
                    "bb_upper":    bb_data.get("upper"),
                    "bb_lower":    bb_data.get("lower"),
                    "bb_middle":   bb_data.get("middle"),
                    "bb_width":    bb_data.get("width"),
                    "bb_squeeze":  bb_data.get("squeeze"),
                    "bb_position": bb_data.get("position"),
                    # EMA suite (matches backtest: ema20 for pullback, ema60 for trend filter)
                    "ema9":   ema_data.get("ema9"),
                    "ema20":  ema_data.get("ema20"),
                    "ema50":  ema_data.get("ema50"),
                    "ema60":  ema60_val,
                    "ema200": ema_data.get("ema200"),
                    # ATR
                    "atr":     atr_data.get("value"),
                    "atr_pct": atr_data.get("percent_of_price"),
                    # Volume
                    "volume":        vol_data.get("current"),
                    "volume_avg20":  vol_data.get("average_20"),
                    "volume_ratio":  vol_data.get("ratio"),
                    "volume_signal": vol_data.get("signal"),
                    # AMT — Auction Market Theory (Yahoo Finance OHLCV, period=20)
                    "amt_poc":   amt_data["poc"]   if amt_data else None,
                    "amt_vah":   amt_data["vah"]   if amt_data else None,
                    "amt_val":   amt_data["val"]   if amt_data else None,
                    "amt_state": amt_data["state"] if amt_data else None,
                    # Orderflow delta
                    "orderflow_delta":     of_data["delta"]     if of_data else None,
                    "orderflow_cum_delta": of_data["cum_delta"] if of_data else None,
                    # RVI (Relative Volatility Index) — custom: std=10, smooth=14
                    "rvi":              rvi_data.get("value")  if rvi_data else None,
                    "rvi_signal":       rvi_data.get("signal") if rvi_data else None,
                    "rvi_trend":        rvi_data.get("trend")  if rvi_data else None,
                    "rvi_ob_threshold": sym_profile.get("rvi_ob_threshold", 70),
                    "rvi_os_threshold": sym_profile.get("rvi_os_threshold", 30),
                    # Supertrend (ATR-based, period=10, mult=3.0)
                    "supertrend": supertrend_sig,
                    # Stochastic
                    "stoch_k":      stoch_data.get("k"),
                    "stoch_d":      stoch_data.get("d"),
                    "stoch_signal": stoch_data.get("signal"),
                    # VWAP
                    "vwap": vwap_data.get("value") if vwap_data else None,
                    # Support / Resistance (Classic pivot-point levels)
                    "support_1":              sr_data.get("support_1"),
                    "support_2":              sr_data.get("support_2"),
                    "resistance_1":           sr_data.get("resistance_1"),
                    "resistance_2":           sr_data.get("resistance_2"),
                    "nearest_support":        sr_data.get("nearest_support"),
                    "nearest_resistance":     sr_data.get("nearest_resistance"),
                    "dist_to_support_pct":    sr_data.get("distance_to_support_pct"),
                    "dist_to_resistance_pct": sr_data.get("distance_to_resistance_pct"),
                },
                "market_structure": {
                    "trend":            ms_data.get("trend"),
                    "trend_score":      ms_data.get("trend_score"),
                    "trend_strength":   ms_data.get("trend_strength"),
                    "momentum_aligned": ms_data.get("momentum_aligned"),
                },
                **({"stock_score": result.get("stock_score"),
                    "grade":       result.get("grade"),
                    "trend_state": result.get("trend_state"),
                    "trade_setup": result.get("trade_setup")}
                   if result.get("stock_score") is not None else {}),
            }
            print(json.dumps(output, indent=2))

    # ── snapshot ───────────────────────────────────────────────────────────────
    elif cmd == "snapshot":
        SECTOR_ETFS = {
            "Technology": "XLK",
            "Health Care": "XLV",
            "Financials": "XLF",
            "Energy": "XLE",
            "Consumer Discretionary": "XLY",
            "Consumer Staples": "XLP",
            "Industrials": "XLI",
            "Materials": "XLB",
            "Real Estate": "XLRE",
            "Utilities": "XLU",
            "Communication Services": "XLC",
        }

        def _trend(chg):
            if chg is None:
                return "unknown"
            return "uptrend" if chg > 0.5 else "downtrend" if chg < -0.5 else "sideways"

        vix_data = get_price("^VIX")
        vix_val = vix_data.get("price")

        indices = {}
        for name, ticker in {"SP500": "^GSPC", "NASDAQ": "^IXIC", "DOW": "^DJI"}.items():
            d = get_price(ticker)
            indices[name] = {
                "price": d.get("price"),
                "change_pct": d.get("change_pct"),
                "trend": _trend(d.get("change_pct")),
            }

        sector_returns = {}
        for sector, etf in SECTOR_ETFS.items():
            ret = _7d_return(etf)
            if ret is not None:
                sector_returns[sector] = ret
        sorted_sectors = sorted(sector_returns.items(), key=lambda x: x[1], reverse=True)

        sp_chg = indices["SP500"].get("change_pct") or 0
        nq_chg = indices["NASDAQ"].get("change_pct") or 0
        avg_chg = (sp_chg + nq_chg) / 2
        overall = "bullish" if avg_chg > 0.3 else "bearish" if avg_chg < -0.3 else "neutral"

        btc = get_price("BTC-USD")
        eth = get_price("ETH-USD")

        output = {
            "overall_trend": overall,
            "vix": {
                "value": vix_val,
                "regime": _vix_regime(vix_val) if vix_val else None,
            },
            "indices": indices,
            "sector_rotation": {
                "leading": [s for s, _ in sorted_sectors[:3]],
                "lagging": [s for s, _ in sorted_sectors[-3:]],
                "all_7d_returns": {s: r for s, r in sorted_sectors},
                "method": "7-day relative performance (SPDR ETFs)",
            },
            "crypto": {
                "BTC": {"price": btc.get("price"), "change_pct": btc.get("change_pct")},
                "ETH": {"price": eth.get("price"), "change_pct": eth.get("change_pct")},
            },
            "fx": {
                "EURUSD": get_price("EURUSD=X").get("price"),
                "JPYUSD": get_price("JPYUSD=X").get("price"),
                "GBPUSD": get_price("GBPUSD=X").get("price"),
            },
        }
        print(json.dumps(output, indent=2))

    # ── backtest ───────────────────────────────────────────────────────────────
    elif cmd == "backtest":
        sym, _ = _parse_symbol(args[0])
        strategy = args[1] if len(args) > 1 else "rsi"
        period   = args[2] if len(args) > 2 else "1y"
        interval = args[3] if len(args) > 3 else "1d"
        print(json.dumps(run_backtest(sym, strategy, period, interval=interval), indent=2))

    elif cmd == "compare":
        sym, _ = _parse_symbol(args[0])
        period = args[1] if len(args) > 1 else "1y"
        print(json.dumps(compare_strategies(sym, period), indent=2))

    elif cmd == "walkforward":
        sym, _ = _parse_symbol(args[0])
        strategy = args[1] if len(args) > 1 else "rsi"
        period   = args[2] if len(args) > 2 else "2y"
        print(json.dumps(walk_forward_backtest(sym, strategy, period), indent=2))

    elif cmd == "sentiment":
        print(json.dumps(analyze_sentiment(args[0]), indent=2))

    elif cmd == "help":
        print("Commands:")
        print("  price <sym>                                   — live price + Graham intrinsic value")
        print("  technical <EXCHANGE:SYM> [timeframe] [--live] — sector-aware indicators + regime")
        print("  snapshot [--live]                             — VIX + market trend + sector rotation + crypto + FX")
        print("  backtest <sym> <strategy> <period>            — backtest a strategy")
        print("  compare <sym> [period]                        — compare all strategies")
        print("  walkforward <sym> [strategy] [period]         — walk-forward overfitting test")
        print("  sentiment <sym>                               — Reddit sentiment analysis")
        print("Flags:")
        print("  --live   Bypass daily cache; fetch fresh OHLCV from Yahoo Finance (use for live user requests)")
        print("Strategies: rsi | bollinger | macd | supertrend | donchian | amt | amt_rvi | amt_bull | amt_orderflow | trend_regime_flow")

    else:
        print(json.dumps({"error": f"Unknown command: {cmd}"}))

except Exception as e:
    print(json.dumps({"error": str(e)}))
