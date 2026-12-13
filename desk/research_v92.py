# -*- coding: utf-8 -*-
"""v92：卫星池从"行业主题"换成"资产类别"，能不能把 -29% 的回撤压下来？

v91 的结论是：动量排序本身有手艺（三个池子全部 20/20 赢随机），
但行业主题池的 beta 太差——71 只可声明池年化只有 7.17%、回撤 -29.34%。

那就换一个问题：如果候选池不是"哪个行业"，而是"股票/债券/黄金/海外"，
同一套动量引擎会不会既保住收益又砍掉回撤？
"""
import json
import os
import random
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import backtest_v10 as bt
import strategy_v51 as S
from backtest_v3 import load_panel

START = pd.Timestamp("2019-01-21")
CORE = (0.60, 0.25, 0.15)

ASSET = ["SHSE.510300", "SHSE.510500", "SZSE.512100", "SZSE.159915", "SHSE.588000",
         "SHSE.512890", "SHSE.511260", "SHSE.518880", "SHSE.513050", "SZSE.159920"]
PURE = ["SHSE.510300", "SHSE.510500", "SZSE.512100", "SZSE.159915", "SHSE.588000",
        "SHSE.513050", "SZSE.159920"]          # 只有权益，去掉债/金/红利
EQUITY_BOND = ["SHSE.510300", "SHSE.510500", "SZSE.512100", "SZSE.159915",
               "SHSE.511260"]                 # 股 + 债 两态


def stat(ret):
    n = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = (1 + ret).prod() ** (1 / n) - 1
    nav = (1 + ret).cumprod()
    mdd = (nav / nav.cummax() - 1).min()
    return cagr, mdd, cagr / abs(mdd)


def main():
    panel = load_panel(list(dict.fromkeys(ASSET + list(S.UNIVERSE) + [S.BENCH, S.RISK])))
    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=CORE, risk_ma=0, gold_ma=S.GOLD_GATE_MA)

    def run(univ, **kw):
        return bt.run2(panel.loc[START:], univ, **{**base, **kw})["_ret"]

    out = {}
    for tag, univ in (("现役行业11", list(S.UNIVERSE)), ("资产类别10", ASSET),
                      ("纯权益7", PURE), ("股债5", EQUITY_BOND)):
        univ = [s for s in univ if s in panel.columns and panel[s].notna().sum() > 400]
        r = run(univ)
        c, m, k = stat(r)
        random.seed(20261208)
        np.random.seed(20261208)
        draws = [stat(run(univ, rand_seed=8100 + i))[0] for i in range(10)]
        out[tag] = dict(n=len(univ), cagr=float(c), mdd=float(m), calmar=float(k),
                        rand_med=float(np.median(draws)))
        print("%-9s %2d只  年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f   随机中位 %5.2f%%  超额 %+5.2f"
              % (tag, len(univ), c * 100, m * 100, k, np.median(draws) * 100,
                 (c - np.median(draws)) * 100))

    print("-" * 76)
    for tag, univ in (("资产类别10", ASSET), ("股债5", EQUITY_BOND)):
        univ = [s for s in univ if s in panel.columns]
        r = run(univ)
        a, s = core.align(r, join="inner")
        for cw in (0.30, 0.45):
            c, m, k = stat(cw * a + (1 - cw) * s)
            out.setdefault("blend", {})["%s_cw%.2f" % (tag, cw)] = dict(
                cagr=float(c), mdd=float(m), calmar=float(k))
            print("%-8s 核心 %2.0f%%  年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f"
                  % (tag, cw * 100, c * 100, m * 100, k))

    with open(os.path.join(BASE, "research_v92.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v92.json")


if __name__ == "__main__":
    main()
