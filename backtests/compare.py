"""
Compare two backtest versions.
Usage: python backtests/compare.py v9 v10 [--focus trend_regime_flow]
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent

parser = argparse.ArgumentParser(description="Compare two backtest versions")
parser.add_argument("va", help="First version (e.g. v9)")
parser.add_argument("vb", help="Second version (e.g. v10)")
parser.add_argument("--focus", default="amt_orderflow", help="Strategy to highlight (default: amt_orderflow)")
args = parser.parse_args()


def load(ver):
    for p in [
        ROOT / "backtests" / "results" / f"full_backtest_{ver}.json",
        ROOT / f"full_backtest_{ver}.json",
    ]:
        if p.exists():
            return json.loads(p.read_text())
    raise FileNotFoundError(f"No backtest file found for version {ver!r}")


va = load(args.va)
vb = load(args.vb)

watchlist_path = ROOT / "config" / "backtest_watchlist.json"
if not watchlist_path.exists():
    watchlist_path = ROOT / "backtest_watchlist.json"
watchlist = json.loads(watchlist_path.read_text())


def get_row(entry, strat):
    for r in entry.get("ranking", []):
        if r["strategy"] == strat:
            return r
    return {}


def fmt(v):
    if v is None or v == "":
        return "   n/a"
    return f"{v:+.1f}%".rjust(8)


def delta_str(a, b):
    if a is None or b is None:
        return "    ?"
    d = b - a
    return f"({'+' if d >= 0 else ''}{d:.1f})"


VA, VB = args.va.upper(), args.vb.upper()
FOCUS = args.focus

# ── SECTION 1: overall winner ranking ─────────────────────────────────────────
print("\n" + "=" * 110)
print(f"OVERALL WINNER  (best strategy per symbol, {VA} vs {VB})")
print(f"{'SECTOR / SYM':<22} {VA+' WINNER':<16} {VA+' RET':>8} {VB+' WINNER':<16} {VB+' RET':>8} {'DELTA':>8}  REGIME")
print("=" * 110)

total_va, total_vb = [], []
winner_changed = 0
total_syms = 0

for sector, meta in watchlist.items():
    if sector.startswith("_"):
        continue
    print(f"\n  [{sector.upper()}]")
    for sym in meta["symbols"]:
        ea = va.get(sector, {}).get(sym, {})
        eb = vb.get(sector, {}).get(sym, {})
        if "error" in ea or "error" in eb:
            err = eb.get("error", ea.get("error", "?"))
            print(f"  {'  '+sym:<20} ERROR: {str(err)[:50]}")
            continue
        wa, wb = ea.get("winner", "?"), eb.get("winner", "?")
        ra = get_row(ea, wa).get("total_return_pct")
        rb = get_row(eb, wb).get("total_return_pct")
        reg = eb.get("market_regime", "?")
        changed = "  << NEW" if wa != wb else ""
        print(f"  {'  '+sym:<20} {wa:<16} {fmt(ra)} {wb:<16} {fmt(rb)} {delta_str(ra, rb):>8}  {reg}{changed}")
        if ra is not None:
            total_va.append(ra)
        if rb is not None:
            total_vb.append(rb)
        if wa != wb:
            winner_changed += 1
        total_syms += 1

# ── SECTION 2: focus strategy ─────────────────────────────────────────────────
print("\n" + "=" * 110)
print(f"{FOCUS.upper()}  ({VA} vs {VB}, per symbol)")
print(f"{'SYM':<8} {'SECTOR':<24} {VA+' RET':>8} {VA+' RNK':>6} {VA+' TRD':>6} | {VB+' RET':>8} {VB+' RNK':>6} {VB+' TRD':>6}  DELTA")
print("=" * 110)

f_improved, f_regressed, f_same = 0, 0, 0
fa_returns, fb_returns = [], []

for sector, meta in watchlist.items():
    if sector.startswith("_"):
        continue
    for sym in meta["symbols"]:
        ea = va.get(sector, {}).get(sym, {})
        eb = vb.get(sector, {}).get(sym, {})
        if "error" in ea or "error" in eb:
            continue
        ra = get_row(ea, FOCUS)
        rb = get_row(eb, FOCUS)
        if not ra and not rb:
            continue
        reta = ra.get("total_return_pct")
        retb = rb.get("total_return_pct")
        rka = ra.get("rank", "?")
        rkb = rb.get("rank", "?")
        tra = ra.get("total_trades", "?")
        trb = rb.get("total_trades", "?")
        d = delta_str(reta, retb)
        if reta is not None:
            fa_returns.append(reta)
        if retb is not None:
            fb_returns.append(retb)
        if reta is not None and retb is not None:
            if retb > reta + 1:
                f_improved += 1
            elif retb < reta - 1:
                f_regressed += 1
            else:
                f_same += 1
        print(f"{sym:<8} {sector:<24} {fmt(reta)} #{str(rka):<5} {str(tra):>6} | {fmt(retb)} #{str(rkb):<5} {str(trb):>6}  {d:>8}")

# ── SECTION 3: sector summary ─────────────────────────────────────────────────
print("\n" + "=" * 110)
print(f"SECTOR SUMMARY  (avg {FOCUS} return per sector, {VA} vs {VB})")
print(f"{'SECTOR':<28} {VA+' avg':>8} {VB+' avg':>8}  DELTA")
print("=" * 110)

for sector, meta in watchlist.items():
    if sector.startswith("_"):
        continue
    sa, sb = [], []
    for sym in meta["symbols"]:
        ea = va.get(sector, {}).get(sym, {})
        eb = vb.get(sector, {}).get(sym, {})
        if "error" in ea or "error" in eb:
            continue
        ra = get_row(ea, FOCUS).get("total_return_pct")
        rb = get_row(eb, FOCUS).get("total_return_pct")
        if ra is not None:
            sa.append(ra)
        if rb is not None:
            sb.append(rb)
    avga = sum(sa) / len(sa) if sa else 0
    avgb = sum(sb) / len(sb) if sb else 0
    arrow = "^" if avgb > avga + 1 else ("v" if avgb < avga - 1 else "~")
    print(f"{sector:<28} {avga:>+7.1f}% {avgb:>+7.1f}%  {arrow} ({avgb - avga:+.1f})")

# ── AGGREGATE ─────────────────────────────────────────────────────────────────
avga_all = sum(total_va) / len(total_va) if total_va else 0
avgb_all = sum(total_vb) / len(total_vb) if total_vb else 0
f_avga = sum(fa_returns) / len(fa_returns) if fa_returns else 0
f_avgb = sum(fb_returns) / len(fb_returns) if fb_returns else 0

print("\n" + "=" * 110)
print(f"OVERALL BEST-STRATEGY avg:  {VA}={avga_all:+.2f}%  {VB}={avgb_all:+.2f}%  (delta {avgb_all - avga_all:+.2f}%)")
print(f"{FOCUS} avg:  {VA}={f_avga:+.2f}%  {VB}={f_avgb:+.2f}%  (delta {f_avgb - f_avga:+.2f}%)")
print(f"{FOCUS} outcomes:  improved={f_improved}  regressed={f_regressed}  same={f_same}")
print(f"Overall winners changed:    {winner_changed}/{total_syms} symbols")
print("=" * 110 + "\n")
