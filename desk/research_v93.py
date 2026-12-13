# -*- coding: utf-8 -*-
"""v93：往现役 11 只行业池里加 7 只宽基，是"多几个选择"还是"稀释手艺"？

v92 证明：可声明池里最好的是纯宽基 7 只（10.95% / -12.84%），
但它跟现役 11 只（22.93% / -13.10%）比，少了一半收益——那半是主题的 beta。

这一轮只问一件事：把宽基作为**额外候选**塞进去（不动原 11 只），
动量自己会不会在主题弱的时候躲进宽基？会不会因此拖累收益？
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
BROAD = ["SHSE.510300", "SHSE.510500", "SZSE.512100", "SZSE.159915", "SHSE.588000",
         "SHSE.513050", "SZSE.159920"]


def stat(ret):
    n = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = (1 + ret).prod() ** (1 / n) - 1
    nav = (1 + ret).cumprod()
    mdd = (nav / nav.cummax() - 1).min()
    return cagr, mdd, cagr / abs(mdd)


def main():
    broad = [s for s in BROAD if s not in S.UNIVERSE]
    panel = load_panel(list(dict.fromkeys(list(S.UNIVERSE) + broad
                                         + [S.BENCH, S.RISK, S.BOND, S.GOLD])))
    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=CORE, risk_ma=0, gold_ma=S.GOLD_GATE_MA)

    def run(univ, **kw):
        return bt.run2(panel.loc[START:], univ, **{**base, **kw})["_ret"]

    out = {}
    sets = [("现役11", list(S.UNIVERSE)),
            ("11+宽基7", list(S.UNIVERSE) + broad),
            ("纯宽基7", broad)]
    for tag, univ in sets:
        univ = [s for s in univ if s in panel.columns]
        r = run(univ)
        c, m, k = stat(r)
        a, s2 = core.align(r, join="inner")
        b30 = stat(0.30 * a + 0.70 * s2)
        out[tag] = dict(n=len(univ), cagr=float(c), mdd=float(m), calmar=float(k),
                        blend30=[float(x) for x in b30])
        print("%-9s %2d只  卫星 %6.2f%% / %6.2f%% / %.2f   组合(核心30%%) %6.2f%% / %6.2f%% / %.2f"
              % (tag, len(univ), c * 100, m * 100, k, b30[0] * 100, b30[1] * 100, b30[2]))

    with open(os.path.join(BASE, "research_v93.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v93.json")


if __name__ == "__main__":
    main()
