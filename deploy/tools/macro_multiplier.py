#!/usr/bin/env python3
"""
Macro-environment multiplier for Agent 4 (Sizer).
Install path: ~/.openclaw/tools/macro_multiplier.py

Multiplier tables are stored in the hedgedb macro_params table so agents can tune
values without code changes. Hardcoded dicts are the fallback if DB is unavailable.

Usage:
    python3 macro_multiplier.py compute_macro_mult \
        '{"vix_regime":"elevated_fear","overall_trend":"bearish","sector_position":"lagging","macro_events":["yen_carry"]}'
    python3 macro_multiplier.py compute_allocation \
        '{"base_dollar":5000,"macro_mult":0.65,"price":22.0}'
"""
import sys, json, math, pathlib, subprocess

_tools_dir = str(pathlib.Path(__file__).parent)
if _tools_dir not in sys.path:
    sys.path.insert(0, _tools_dir)

try:
    from validators import require_positive, require_range
    from constants import MACRO_MULT_MIN, MACRO_MULT_MAX
except ImportError:
    def require_positive(val, name):
        return float(val)
    def require_range(val, name, lo, hi):
        return float(val)
    MACRO_MULT_MIN = 0.25
    MACRO_MULT_MAX = 1.00

_VIX_DEFAULT    = {"low_fear": 1.00, "normal": 0.85, "elevated_fear": 0.65, "panic": 0.40}
_TREND_DEFAULT  = {"bullish": 1.00, "neutral": 0.85, "bearish": 0.70}
_SECTOR_DEFAULT = {"leading": 1.00, "neutral": 0.90, "lagging": 0.75}
_EVENT_DEFAULT  = {"none": 1.00, "geopolitical": 0.80, "major_war": 0.65,
                   "yen_carry": 0.60, "recession": 0.50}


def _load_mult_tables():
    """Load multiplier tables from DB. Returns (vix, trend, sector, event) dicts.
    Falls back to hardcoded defaults on any DB error."""
    try:
        db_py = str(pathlib.Path.home() / ".openclaw" / "tools" / "db.py")
        r = subprocess.run(
            ["python3", db_py, "get_macro_params", "{}"],
            capture_output=True, text=True, timeout=5,
        )
        rows = json.loads(r.stdout)
        if not rows:
            raise ValueError("empty")
        tables: dict = {"vix_mult": {}, "trend_mult": {}, "sector_mult": {}, "event_mult": {}}
        for row in rows:
            pt = row.get("param_type")
            if pt in tables:
                tables[pt][row["regime_key"]] = float(row["multiplier"])
        return (
            tables["vix_mult"]    or _VIX_DEFAULT,
            tables["trend_mult"]  or _TREND_DEFAULT,
            tables["sector_mult"] or _SECTOR_DEFAULT,
            tables["event_mult"]  or _EVENT_DEFAULT,
        )
    except Exception:
        return _VIX_DEFAULT, _TREND_DEFAULT, _SECTOR_DEFAULT, _EVENT_DEFAULT


def compute_macro_mult(vix_regime: str, overall_trend: str,
                       sector_position: str, macro_events: list) -> dict:
    """
    Returns {"combined": float (clamped 0.25–1.0), "breakdown": {...}}
    If multiple events: use lowest single multiplier × 0.85.
    """
    vix_m_t, trend_m_t, sector_m_t, event_m_t = _load_mult_tables()
    vix_m    = vix_m_t.get(vix_regime, 0.85)
    trend_m  = trend_m_t.get(overall_trend, 0.85)
    sector_m = sector_m_t.get(sector_position, 0.90)

    events = [e for e in (macro_events or []) if e != "none"]
    if not events:
        event_m = 1.00
        event_label = "none"
    elif len(events) == 1:
        event_m = event_m_t.get(events[0], 1.00)
        event_label = events[0]
    else:
        lowest = min(event_m_t.get(e, 1.00) for e in events)
        event_m = round(lowest * 0.85, 4)
        event_label = f"multiple:{'+'.join(events)}"

    raw = vix_m * trend_m * sector_m * event_m
    combined = round(max(MACRO_MULT_MIN, min(MACRO_MULT_MAX, raw)), 4)

    return {
        "combined": combined,
        "breakdown": {
            "vix_regime":    vix_regime,  "vix_mult":    vix_m,
            "overall_trend": overall_trend, "trend_mult":  trend_m,
            "sector_position": sector_position, "sector_mult": sector_m,
            "macro_event":   event_label, "event_mult":  event_m,
            "combined_raw":  round(raw, 4),
            "combined_clamped": combined,
        },
    }


def compute_allocation(base_dollar: float, macro_mult: float, price: float,
                       total_capital: float = None, available_capital: float = None) -> dict:
    """
    Returns version_a (macro-adjusted) and version_b (thesis-only) allocation dicts.
    Hard cap: single position never > 15% of total_capital.
    """
    base_dollar = require_positive(base_dollar, "base_dollar")
    price       = require_positive(price, "price")
    macro_mult  = require_range(macro_mult, "macro_mult", 0.0, 1.0)

    cap = min(base_dollar, (total_capital * 0.15 if total_capital else float("inf")),
              (available_capital if available_capital else float("inf")))

    adj_dollar = round(cap * macro_mult, 2)
    shares_a   = math.floor(adj_dollar / price) if price else 0
    shares_b   = math.floor(cap / price) if price else 0

    pct_a = round(shares_a * price / total_capital * 100, 2) if total_capital else None
    pct_b = round(shares_b * price / total_capital * 100, 2) if total_capital else None

    return {
        "version_a": {"label": "Macro-adjusted size", "shares": shares_a,
                      "dollar_amount": round(shares_a * price, 2), "pct_of_portfolio": pct_a,
                      "macro_multiplier": macro_mult},
        "version_b": {"label": "Thesis-only size",    "shares": shares_b,
                      "dollar_amount": round(shares_b * price, 2), "pct_of_portfolio": pct_b,
                      "macro_multiplier": 1.0},
    }


_DISPATCH = {"compute_macro_mult": compute_macro_mult, "compute_allocation": compute_allocation}

if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in _DISPATCH:
        print(f"Usage: macro_multiplier.py <{'|'.join(_DISPATCH)}> '<json>'")
        sys.exit(1)
    print(json.dumps(_DISPATCH[sys.argv[1]](**json.loads(sys.argv[2])), indent=2))
