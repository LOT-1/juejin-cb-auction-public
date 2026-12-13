# coding=utf-8
"""v9 的逐年收益，与 v8（二值开关）、沪深300 对照。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))


def yearly(ret):
    by = {}
    for dt, r in ret.items():
        by.setdefault(dt.year, 1.0)
        by[dt.year] *= (1 + r)
    return {y: round(v - 1, 4) for y, v in sorted(by.items())}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    v9 = run2(panel, core, regime="none", regime_weeks=52, cap=0.85, graded_band=0.02)
    v8 = run2(panel, core, regime="index", regime_weeks=52, cap=0.85, mom_weeks=12)

    bench = panel["SHSE.510300"].pct_change()
    out = {"v9": yearly(v9["_ret"]), "v8": yearly(v8["_ret"]),
           "bench": yearly(bench.dropna()),
           "v9_metrics": {k: round(v, 4) if isinstance(v, float) else v
                          for k, v in v9.items() if not k.startswith("_")},
           "v8_metrics": {k: round(v, 4) if isinstance(v, float) else v
                          for k, v in v8.items() if not k.startswith("_")}}
    print("年份    v9      v8    沪深300")
    for y in sorted(out["v9"]):
        print("{}  {:>7.1%} {:>7.1%} {:>7.1%}".format(
            y, out["v9"][y], out["v8"].get(y, 0), out["bench"].get(y, 0)))
    with open(os.path.join(BASE, "yearly_v9.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
