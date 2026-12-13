# -*- coding: utf-8 -*-
"""第九十轮：把"挑池"换成一条能事先写下来的规则。

审计说的是：11 只手工池里有 9 个点是回头挑出来的。那正确的修法不是继续用手工池，
而是给"池子怎么来"写一条规则，并且在写之前不知道答案的样本上验。

规则候选：动量赚的是横截面差异，宽基之间没有差异。
  所以在全部可买 ETF 里，每周只留"近 N 周波动最大"的前 K 只，再按动量选两只。
这条规则时点上干净（只用当日之前的波动），可以事先声明。
分批看：2019-2022 定规则，2023-2026 才验。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import backtest_v10 as bt
import strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats

BAD = ("债", "货币", "黄金", "白银", "豆粕", "原油", "能源化工", "有色期货")
BROAD = ("沪深300", "上证50", "中证500", "中证1000", "上证180", "中证800", "深证100",
         "中证100", "全指", "综指", "A50", "创业板", "科创50", "上证综指", "中证A",
         "180", "380", "MSCI", "标普")
START = pd.Timestamp("2019-01-21")
SPLIT = pd.Timestamp("2023-01-01")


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
        amt[s] = float((pd.to_numeric(df.volume, errors="coerce")
                        * pd.to_numeric(df.close, errors="coerce")).tail(250).mean())
    a = pd.Series(amt)
    pool = [s for s in syms if a.get(s, 0) >= 1e7
            and not any(k in str(nm.get(s, "")) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    narrow = [s for s in pool if not any(k in str(nm.get(s, "")) for k in BROAD)]
    print("全池 %d / 窄基 %d" % (len(pool), len(narrow)))

    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=(0.60, 0.25, 0.15), risk_ma=0,
                      gold_ma=S.GOLD_GATE_MA)

    def go(univ, tag, **kw):
        r = bt.run2(panel.loc[START:], univ, **{**base, **kw})
        s = stats(blend_multi([core, r["_ret"]], [0.20, 0.80], COST))
        h1 = r["_ret"].loc[:SPLIT]
        h2 = r["_ret"].loc[SPLIT:]
        def cg(x):
            if len(x) < 100:
                return np.nan
            n = (x.index[-1] - x.index[0]).days / 365.25
            return (1 + x).prod() ** (1 / n) - 1
        print("%-34s 年化 %6.2f%% 回撤 %6.2f%% 卡玛 %5.2f | 19-22 %6.2f%%  23-26 %6.2f%%"
              % (tag, s["cagr"] * 100, s["mdd"] * 100, s["cagr"] / abs(s["mdd"]),
                 cg(h1) * 100, cg(h2) * 100))
        return s

    print("\n=== 基线对照 ===")
    go(list(S.UNIVERSE), "现役 11 只（手工·对照）")
    go(pool, "全池 %d 只不筛" % len(pool))

    print("\n=== 波动池：每周只留近 N 周波动最大的前 K 只 ===")
    rows = []
    for win in (8, 12, 26):
        for k in (8, 11, 15, 20, 30):
            for tag, univ in (("窄基", narrow), ("全池", pool)):
                s = go(univ, "%s win=%d K=%d" % (tag, win, k), vol_pool=k, vol_win=win)
                rows.append(dict(univ=tag, win=win, k=k, cagr=s["cagr"], mdd=s["mdd"]))
    with open(os.path.join(BASE, "research_v90.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("OUT research_v90.json")


if __name__ == "__main__":
    main()
