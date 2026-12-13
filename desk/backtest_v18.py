# coding=utf-8
"""第十八轮：给持仓加日频趋势止损。

现在的设计是周度换仓：周五出信号，周一执行，中间这一周无论一只 ETF 怎么跌，
都要等到下个周五才可能被换掉。真实亏钱往往就在这一周里发生。

这里加一道日频止损：某只持仓收盘跌破它自己的 N 日均线，第二天就把这只清掉，
钱并入十年国债。指数级风控（52 周线 + 急跌熔断）保持不变。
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
        ("v9 无止损", dict(stop_ma=None)),
        ("止损 10 日线", dict(stop_ma=10)),
        ("止损 20 日线", dict(stop_ma=20)),
        ("止损 30 日线", dict(stop_ma=30)),
        ("止损 40 日线", dict(stop_ma=40)),
        ("止损 60 日线", dict(stop_ma=60)),
    ]

    rows = []
    for name, extra in cases:
        kw = dict(regime="none", graded_band=0.02)
        kw.update(extra)
        full = run2(panel, core, regime_weeks=52, cap=0.85, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, **kw)
        rows.append({"name": name, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "sharpe": round(full["sharpe"], 4), "trades": full["trades"],
                     "is": round(ins["cagr"], 4), "oos": round(oos["cagr"], 4),
                     "oos_mdd": round(oos["mdd"], 4)})
        print("{:<14} 全期 {:>6.1%} 回撤 {:>6.1%} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%} 外回撤 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], full["sharpe"], full["trades"],
            ins["cagr"], oos["cagr"], oos["mdd"]))

    with open(os.path.join(BASE, "backtest_v18.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
