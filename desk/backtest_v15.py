# coding=utf-8
"""第十五轮：给"旋钮"再加一道宽度确认。

v14 已经让仓位随偏离度连续变化，但还有一个盲点——指数刚从 52 周线下方爬上来时，
可能只是个别品种在反弹，池子里多数 ETF 还趴在 60 日线下。这种"假转多"最容易
在震荡市里吃套。这里用候选池宽度（站上 60 日线的比例）再压一层仓位。

breadth_weight=0 就是纯 v14；=1 表示完全由宽度决定二次系数。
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

    cases = [
        ("v9 基准（无宽度）", dict(regime="none", graded_band=0.02)),
        ("宽度 30%", dict(regime="none", graded_band=0.02,
                         breadth_weight=0.30)),
        ("宽度 50%", dict(regime="none", graded_band=0.02,
                         breadth_weight=0.50)),
        ("宽度 70%", dict(regime="none", graded_band=0.02,
                         breadth_weight=0.70)),
        ("宽度 100%", dict(regime="none", graded_band=0.02,
                          breadth_weight=1.00)),
        ("宽度 50%（宽区间 15-70%）", dict(regime="none", graded_band=0.02,
                                  breadth_weight=0.50, breadth_lo=0.15, breadth_hi=0.70)),
    ]

    rows = []
    for name, kw in cases:
        full = run2(panel, core, regime_weeks=52, cap=0.85, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, **kw)
        rows.append({"name": name, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "sharpe": round(full["sharpe"], 4), "trades": full["trades"],
                     "is": round(ins["cagr"], 4), "is_mdd": round(ins["mdd"], 4),
                     "oos": round(oos["cagr"], 4), "oos_mdd": round(oos["mdd"], 4)})
        print("{:<26} 全期 {:>6.1%} 回撤 {:>6.1%} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], full["sharpe"], full["trades"], ins["cagr"], oos["cagr"]))

    with open(os.path.join(BASE, "backtest_v15.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
