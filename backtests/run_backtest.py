"""
Consolidated backtest runner.
Usage: python backtests/run_backtest.py --version v11 [--out path.json] [--period 2y]
"""
import argparse
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tradingview_mcp.core.services.backtest_service import compare_strategies

parser = argparse.ArgumentParser(description="Batch backtest runner")
parser.add_argument("--version", required=True, help="Version tag, e.g. v11")
parser.add_argument("--out", default=None, help="Output JSON path (default: backtests/results/full_backtest_<version>.json)")
parser.add_argument("--period", default="2y", help="Data period (default: 2y)")
args = parser.parse_args()

WATCHLIST = ROOT / "config" / "backtest_watchlist.json"
out_path = Path(args.out) if args.out else ROOT / "backtests" / "results" / f"full_backtest_{args.version}.json"

watchlist = json.loads(WATCHLIST.read_text())

results = {}
total_symbols = sum(len(v["symbols"]) for k, v in watchlist.items() if not k.startswith("_"))
done = 0

for sector, meta in watchlist.items():
    if sector.startswith("_"):
        continue
    results[sector] = {}
    for sym in meta["symbols"]:
        done += 1
        print(f"[{done}/{total_symbols}] {sym} ({sector}) ...", end=" ", flush=True)
        try:
            r = compare_strategies(sym, period=args.period)
            if "error" in r:
                print(f"ERROR: {r['error']}")
                results[sector][sym] = {"symbol": sym, "error": r["error"]}
            else:
                results[sector][sym] = r
                winner = r.get("winner", "?")
                ret = next((x["total_return_pct"] for x in r.get("ranking", []) if x["strategy"] == winner), "?")
                print(f"winner={winner}  return={ret}%  regime={r.get('market_regime','?')}")
        except Exception as e:
            print(f"EXCEPTION: {e}")
            traceback.print_exc()
            results[sector][sym] = {"symbol": sym, "error": str(e)}
        time.sleep(0.3)

out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(results, indent=2))
print(f"\nDone. Saved to {out_path}")
