# -*- coding: utf-8 -*-
"""v91：卫星引擎在"可声明池"上到底还有没有超额？

前面几轮证明了 22.75% 里的 9 个点来自手工挑池。现在只剩一个问题：
把池子换成能事先声明的（71 只 / 窄基 35 只），动量排序还比随机排序强吗？

- 若强：卫星引擎有可迁移的手艺，9.45% 这个真实预期站得住。
- 若不强：卫星就是换手版的 beta，01 的 70% 卫星仓应该砍。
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

BAD = ("债", "货币", "黄金", "白银", "豆粕", "原油", "能源化工", "有色期货")
BROAD = ("沪深300", "上证50", "中证500", "中证1000", "上证180", "中证800", "深证100",
         "中证100", "全指", "综指", "A50", "创业板", "科创50", "上证综指", "中证A",
         "180", "380", "MSCI", "标普")
START = pd.Timestamp("2019-01-21")
DRAWS = 20


def stat(ret):
    n = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = (1 + ret).prod() ** (1 / n) - 1
    nav = (1 + ret).cumprod()
    mdd = (nav / nav.cummax() - 1).min()
    return cagr, mdd, cagr / abs(mdd)


def main():
    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    nm = dict(zip(d.symbol, d.sec_name))
    syms = [s for s in d.symbol if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    panel = load_panel(list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK])))
    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p).rename(columns={"date": "eob"}).set_index("eob").sort_index()
        amt[s] = float((pd.to_numeric(df["volume"], errors="coerce")
                        * pd.to_numeric(df["close"], errors="coerce")).tail(250).mean())
    am = pd.Series(amt)
    pool = [s for s in syms if am.get(s, 0) >= 1e7
            and not any(k in str(nm.get(s, "")) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    narrow = [s for s in pool if not any(k in str(nm.get(s, "")) for k in BROAD)]

    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=(0.60, 0.25, 0.15), risk_ma=0,
                      gold_ma=S.GOLD_GATE_MA)

    def run(univ, **kw):
        return bt.run2(panel.loc[START:], univ, **{**base, **kw})["_ret"]

    out = {}
    for tag, univ in (("手工11只", list(S.UNIVERSE)), ("全池71只", pool), ("窄基35只", narrow)):
        r = run(univ)
        c, m, k = stat(r)
        random.seed(20261207)
        np.random.seed(20261207)
        draws = []
        for i in range(DRAWS):
            rr = run(univ, rand_seed=7000 + i)
            draws.append(stat(rr)[0])
        med = float(np.median(draws))
        best = float(max(draws))
        worst = float(min(draws))
        win = sum(1 for x in draws if x < c)
        out[tag] = dict(n=len(univ), cagr=float(c), mdd=float(m), calmar=float(k),
                        rand_med=med, rand_best=best, rand_worst=worst,
                        win=win, draws=DRAWS)
        print("%-9s %3d只  卫星年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f | 随机排序中位 %5.2f%% "
              "最好 %5.2f%% 最差 %5.2f%% | 动量赢 %d/%d"
              % (tag, len(univ), c * 100, m * 100, k, med * 100, best * 100, worst * 100,
                 win, DRAWS))

    cc = stat(core)
    print("-" * 78)
    print("核心腿单独  年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f" % (cc[0] * 100, cc[1] * 100, cc[2]))
    with open(os.path.join(BASE, "research_v91.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v91.json")


if __name__ == "__main__":
    main()
