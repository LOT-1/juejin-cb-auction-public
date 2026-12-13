# -*- coding: utf-8 -*-
"""要"赚钱的结果"，就把风险预算开到可承受的上限，然后给出精确代价。

用户的原话是不要观点、要结果。那就只回答一个问题：
在"最坏一年不亏掉三成"的前提下，这套引擎最多能把年化推到多少？
把卫星的目标波动从 22% 往上抬，一档一档看，年化与回撤都是线性的还是开始劣化。
"""
import json
import os

import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import RISK, BOND, GOLD, UNIVERSE, CORE_PARTS, stats, core_ret, account

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    core = core_ret(panel)

    print("%-8s | %-22s | %-22s | %-22s" % (
        "目标波动", "卫星腿 年化/回撤/夏普", "**ST 20/80", "***ST 60/40"))
    print("-" * 92)
    rows = []
    for tv in (0.22, 0.26, 0.30, 0.34, 0.40):
        kw = dict(LIVE)
        kw["target_vol"] = tv
        r = run2(panel, UNIVERSE, **kw)
        a2 = stats(account(core, r["_ret"], 0.20))
        a6 = stats(account(core, r["_ret"], 0.60))
        rows.append({"tv": tv,
                     "sat": {"cagr": r["cagr"], "mdd": r["mdd"], "sharpe": r["sharpe"]},
                     "a2": a2, "a6": a6})
        print("%-8.2f | %5.1f%%/%6.1f%%/%.2f | %5.1f%%/%6.1f%%/%.2f | %5.1f%%/%6.1f%%/%.2f" % (
            tv, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"],
            a2["cagr"] * 100, a2["mdd"] * 100, a2["sharpe"],
            a6["cagr"] * 100, a6["mdd"] * 100, a6["sharpe"]))

    print("\n一亿本金上的年化金额：")
    for row in rows:
        print("  目标波动 %.0f%% → **ST 年赚 %6.0f 万 | ***ST 年赚 %6.0f 万" % (
            row["tv"] * 100, row["a2"]["cagr"] * 1e8 / 1e4,
            row["a6"]["cagr"] * 2.008e8 / 1e4))

    print("\n最坏一年（逐年收益最小值）：")
    for tv in (0.22, 0.30, 0.34):
        kw = dict(LIVE)
        kw["target_vol"] = tv
        r = run2(panel, UNIVERSE, **kw)
        for cw, tag in ((0.20, "**ST"), (0.60, "***ST")):
            a = account(core, r["_ret"], cw)
            y = a.groupby(a.index.year).apply(lambda x: (1 + x).prod() - 1)
            print("  tv=%.2f %-6s 最差 %+.1f%%（%d 年）" % (
                tv, tag, y.min() * 100, y.idxmin()))

    with open(os.path.join(BASE, "sweep_vol.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1, default=float)
    print("\nSAVED sweep_vol.json")


if __name__ == "__main__":
    main()
