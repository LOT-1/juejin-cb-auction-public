# coding=utf-8
"""第七十三轮：两个盘合起来是什么样——用户真正持有的是一百万 + 一百万。

01 和 02 共用同一套卫星信号，区别只在核心比例（20% vs 60%）与核心成分。
所以它们不是两个独立策略，是同一个引擎的两个档位。这一轮算清：
1. 两盘各 100 万、合起来（等权）的年化/回撤/夏普/卡玛；
2. 两盘日收益的相关性——分散效果到底有多少；
3. 逐年，看两盘是不是在同一年的同一件事上赚钱。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd

from backtest_v3 import load_panel
import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S

PARTS = {"01": ((0.60, 0.25, 0.15), 0, 0.20, "01进攻"),
         "02": ((0.85, 0.00, 0.15), 200, 0.60, "02稳健")}


def acct_ret(panel, tag):
    core = S.core_ret(panel, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params(PARTS[tag][3]))
    return blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2], ], COST)


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    a1 = acct_ret(panel, "01")
    a2 = acct_ret(panel, "02")
    both = pd.concat([a1, a2], axis=1).dropna()
    comb = both.mean(axis=1)

    out = {}
    for nm, r in (("01 进攻", a1), ("02 稳健", a2), ("两盘合并（各 100 万）", comb)):
        s = stats(r)
        c = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
        print("%-22s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f"
              % (nm, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], c))
        out[nm] = dict(full=s)

    corr = both.corr().iloc[0, 1]
    print("\n两盘日收益相关：%.2f" % corr)
    print("合并波动 %.2f%% / 01 单独 %.2f%%" % (comb.std() * (252 ** 0.5) * 100,
                                            a1.std() * (252 ** 0.5) * 100))

    y = comb.groupby(comb.index.year).apply(lambda x: (1 + x).prod() - 1)
    print("合并逐年:", " ".join("%d:%+.1f%%" % (i, y[i] * 100) for i in y.index))
    out["corr"] = float(corr)
    out["yearly"] = {str(i): float(x) for i, x in y.items()}

    with open(os.path.join(BASE, "research_v73.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v73.json")


if __name__ == "__main__":
    main()
