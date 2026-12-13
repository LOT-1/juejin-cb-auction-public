# coding=utf-8
"""第十九轮：确认止损参数附近是不是平台。

30 日线明显更差、40 日线明显更好，这种相邻格子的反差要先排除是孤点。
把 35/40/45/50/55 铺开看一遍。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    rows = []
    for n in (35, 40, 45, 50, 55):
        kw = dict(regime="none", graded_band=0.02, stop_ma=n)
        full = run2(panel, core, regime_weeks=52, cap=0.85, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, **kw)
        rows.append({"n": n, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "sharpe": round(full["sharpe"], 4), "trades": full["trades"],
                     "is": round(ins["cagr"], 4), "oos": round(oos["cagr"], 4),
                     "oos_mdd": round(oos["mdd"], 4)})
        print("止损 {:>3} 日线  全期 {:>6.1%} 回撤 {:>6.1%} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%} 外回撤 {:>6.1%}".format(
            n, full["cagr"], full["mdd"], full["sharpe"], full["trades"],
            ins["cagr"], oos["cagr"], oos["mdd"]))

    with open(os.path.join(BASE, "backtest_v19.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
