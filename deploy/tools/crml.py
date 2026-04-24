#!/usr/bin/env python3
"""
CRML (Compound Rate Milestone Ladder) — price at current state computation.
Install path: ~/.openclaw/tools/crml.py

Usage:
    python3 crml.py compute '{
      "close":22.0,"bear_target":15.0,"base_target":28.0,"bull_target":42.0,
      "milestones":[{"milestone_num":1,"label":"M1","ratio":0.40},
                    {"milestone_num":2,"label":"M2","ratio":0.60}]}'
"""
import sys, json, pathlib

_tools_dir = str(pathlib.Path(__file__).parent)
if _tools_dir not in sys.path:
    sys.path.insert(0, _tools_dir)

try:
    from validators import require_positive
    from constants import CRML_FULL_THRESHOLD, CRML_HALF_THRESHOLD, CRML_STARTER_THRESHOLD
except ImportError:
    def require_positive(val, name):
        return float(val)
    CRML_FULL_THRESHOLD    = 0.30
    CRML_HALF_THRESHOLD    = 0.15
    CRML_STARTER_THRESHOLD = 0.00


def _interpolate(close: float, target: float, frac: float) -> float:
    return round(close + (target - close) * frac, 4)


def compute_crml(milestones: list, close: float,
                 bear_target: float, base_target: float, bull_target: float) -> dict:
    """
    For each milestone:
      - If iv_bear/iv_base/iv_bull are set (by Agent 3): use them directly.
      - Otherwise interpolate from (close → target) by sequential position.

    Returns:
      {sum_bear, sum_base, sum_bull, price_at_current_state, mos_pct, crml_signal,
       ratio_sum_ok, milestones_computed: [...]}
    """
    if not milestones:
        return {"error": "no milestones — Agent 2 must run Phase B Step 3 first"}

    close        = require_positive(close, "close")
    bear_target  = require_positive(bear_target, "bear_target")
    base_target  = require_positive(base_target, "base_target")
    bull_target  = require_positive(bull_target, "bull_target")

    n = len(milestones)
    ratio_sum = round(sum(m.get("ratio") or 0 for m in milestones), 4)
    ratio_ok  = abs(ratio_sum - 1.0) <= 0.01

    computed = []
    sum_bear = sum_base = sum_bull = 0.0

    for i, m in enumerate(milestones):
        ratio = m.get("ratio") or 0
        frac  = (i + 1) / n  # sequential position fraction

        iv_bear = m.get("iv_bear") if m.get("iv_bear") is not None else _interpolate(close, bear_target, frac)
        iv_base = m.get("iv_base") if m.get("iv_base") is not None else _interpolate(close, base_target, frac)
        iv_bull = m.get("iv_bull") if m.get("iv_bull") is not None else _interpolate(close, bull_target, frac)

        w_bear = round(ratio * iv_bear, 4)
        w_base = round(ratio * iv_base, 4)
        w_bull = round(ratio * iv_bull, 4)

        sum_bear += w_bear
        sum_base += w_base
        sum_bull += w_bull

        computed.append({
            "num":    m.get("milestone_num", i + 1),
            "label":  m.get("label", f"M{i+1}"),
            "ratio":  ratio,
            "iv_bear": round(iv_bear, 4),
            "iv_base": round(iv_base, 4),
            "iv_bull": round(iv_bull, 4),
            "w_bear":  w_bear,
            "w_base":  w_base,
            "w_bull":  w_bull,
        })

    sum_bear = round(sum_bear, 4)
    sum_base = round(sum_base, 4)
    sum_bull = round(sum_bull, 4)
    price_cs = round((sum_bear + sum_base + sum_bull) / 3, 4)
    mos_pct  = round((price_cs - close) / price_cs * 100, 2) if price_cs else 0.0

    if mos_pct > CRML_FULL_THRESHOLD * 100:
        signal = "FULL"
    elif mos_pct > CRML_HALF_THRESHOLD * 100:
        signal = "HALF"
    elif mos_pct > CRML_STARTER_THRESHOLD * 100:
        signal = "STARTER"
    else:
        signal = "AVOID"

    return {
        "sum_bear": sum_bear,
        "sum_base": sum_base,
        "sum_bull": sum_bull,
        "price_at_current_state": price_cs,
        "current_price":  close,
        "mos_pct":        mos_pct,
        "crml_signal":    signal,
        "ratio_sum":      ratio_sum,
        "ratio_sum_ok":   ratio_ok,
        "milestones_computed": computed,
    }


def format_crml_table(result: dict) -> str:
    """Returns the ASCII box table for plain-text output."""
    if "error" in result:
        return f"[CRML ERROR] {result['error']}"

    ms   = result["milestones_computed"]
    rows = ""
    for m in ms:
        rows += (f"│ {m['label'][:20]:<20} │ {m['ratio']:>6.2f}   │"
                 f"  ${m['iv_bear']:>7.2f}  │  ${m['iv_base']:>7.2f}  │  ${m['iv_bull']:>7.2f}  │\n")

    cs    = result["price_at_current_state"]
    cp    = result["current_price"]
    mos   = result["mos_pct"]
    sig   = result["crml_signal"]
    sb, sm, sl = result["sum_bear"], result["sum_base"], result["sum_bull"]

    return (
        "┌──────────────────────────────────────────────────────┐\n"
        "│              PRICE AT CURRENT STATE                  │\n"
        "├──────────────────────┬─────────┬──────────┬──────────┬──────────┤\n"
        "│ Milestone            │  Ratio  │ IV Bear  │ IV Base  │ IV Bull  │\n"
        "├──────────────────────┼─────────┼──────────┼──────────┼──────────┤\n"
        f"{rows}"
        "├──────────────────────┼─────────┼──────────┼──────────┼──────────┤\n"
        f"│ WEIGHTED SUMS        │ Σ={result['ratio_sum']:.2f}  │ ${sb:>7.2f}  │ ${sm:>7.2f}  │ ${sl:>7.2f}  │\n"
        "├──────────────────────┴─────────┴──────────┴──────────┴──────────┤\n"
        f"│  price_at_current_state = (${sb:.2f} + ${sm:.2f} + ${sl:.2f}) ÷ 3     │\n"
        f"│                         = ${cs:.2f}                              │\n"
        f"│  Current Market Price   = ${cp:.2f}                              │\n"
        f"│  MOS% (to current state)= {mos:.1f}%                             │\n"
        f"│  Signal: {sig:<45}│\n"
        "└──────────────────────────────────────────────────────────────────┘"
    )


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "compute":
        print("Usage: crml.py compute '<json>'")
        sys.exit(1)
    args   = json.loads(sys.argv[2])
    result = compute_crml(**args)
    print(format_crml_table(result))
    print(json.dumps(result, indent=2))
