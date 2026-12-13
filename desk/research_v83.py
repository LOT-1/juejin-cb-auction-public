# -*- coding: utf-8 -*-
"""第八十三轮：先验合理性——把"手工挑出来的 11 只"换成"当时能买到的所有 ETF"。

这是整套回测最大的一个疑点：11 只池是 2026 年挑的，天然带着后见之明。
如果同样的规则、同样的参数，换成"2018 年前上市的全部 152 只 ETF"就崩了，
那 25% 就不是策略的，是挑池的。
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


def main():
    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    syms = [s for s in d["symbol"] if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    print("可用 ETF %d 只" % len(syms))

    need = list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK]))
    panel = load_panel(need)
    print("面板 %d 列 × %d 行" % (panel.shape[0], panel.shape[1]))

    # 流动性：全样本日均成交额（元）= 量 × 收盘
    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p)
        df = df.rename(columns={"date": "eob"}).set_index("eob").sort_index()
        v = pd.to_numeric(df["volume"], errors="coerce")
        c = pd.to_numeric(df["close"], errors="coerce")
        amt[s] = float((v * c).tail(250).mean()) if len(df) else 0.0
    a = pd.Series(amt)

    name_map = dict(zip(d["symbol"], d["sec_name"]))
    all_eq = [s for s in syms if s not in (S.BENCH, S.RISK)]
    liquid = [s for s in all_eq if a.get(s, 0) >= 1e7]
    equity = [s for s in liquid if not any(k in str(name_map.get(s, "")) for k in BAD)]
    print("全部候选 %d / 日均≥1000万 %d / 再去掉债金商 %d" % (len(all_eq), len(liquid), len(equity)))

    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)

    def show(tag, univ):
        r = bt.run2(panel, univ, **base)
        acct = blend_multi([core, r["_ret"]], [0.20, 0.80], COST)
        s = stats(acct)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        print("%-26s 卫星 %6.2f%% / %6.2f%% | 合成 %6.2f%% 回撤 %6.2f%% 卡玛 %.2f | %s"
              % (tag, r["cagr"] * 100, r["mdd"] * 100, s["cagr"] * 100, s["mdd"] * 100,
                 s["cagr"] / abs(s["mdd"]),
                 " ".join("%d:%+.0f" % (i, y[i] * 100) for i in sorted(y.index))))
        return r

    print("\n=== 同规则同参数，只换候选池 ===")
    r0 = show("A 现役 11 只（手工池）", list(S.UNIVERSE))
    r1 = show("B 全部 152 只", all_eq)
    r2 = show("C 152 只·日均≥1000万", liquid)
    r3 = show("D C 再去掉债金商", equity)

    # 现役池里那 11 只，在全市场池子里的名次分布
    other = [s for s in equity if s not in S.UNIVERSE]
    print("\n现役 11 只中，落在 D 池里的 %d 只" % len([s for s in S.UNIVERSE if s in equity]))

    out = dict(n_all=len(all_eq), n_liquid=len(liquid), n_equity=len(equity),
               A=dict(cagr=r0["cagr"], mdd=r0["mdd"]),
               B=dict(cagr=r1["cagr"], mdd=r1["mdd"]),
               C=dict(cagr=r2["cagr"], mdd=r2["mdd"]),
               D=dict(cagr=r3["cagr"], mdd=r3["mdd"]))
    with open(os.path.join(BASE, "research_v83.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v83.json")


if __name__ == "__main__":
    main()
