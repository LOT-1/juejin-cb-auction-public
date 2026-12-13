# -*- coding: utf-8 -*-
"""第四十七轮：进攻盘太保守了？

问题拆成两半：
A. 现状量化——52 周线急跌闸下，01 平均有多少时间其实是"一堆债券"？
B. 底仓系数——闸关时卫星不再归零，留 e_floor（15/25/35%），
   能不能把"进攻"这个身份还回来，同时不毁掉可声明池的收益。

判据仍是那三条：全期 / 可声明池（窄基、全池）/ 拿掉 2020+2025。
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
from audit_backtest import BAD, BROAD, START, LUCKY

import random


def cagr_ex(r, years_span):
    y = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
    keep = [i for i in y.index if i not in LUCKY]
    p = 1.0
    for i in keep:
        p *= 1 + y[i]
    return p ** (1 / years_span) - 1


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

    # ---------- A. 闸门占空比 ----------
    wk = panel.loc[START:, S.BENCH].resample("W-FRI").last().dropna(how="all")
    ma = wk.rolling(S.REGIME_WEEKS).mean()
    dev = (wk / ma - 1).dropna()
    e = ((dev + S.GRADED_BAND) / (2 * S.GRADED_BAND)).clip(0, 1)
    print("=" * 66)
    print("A. 急跌闸占空比（2019-01-21 起，周频 %d 个观测）" % len(e))
    print("   卫星系数 e=0 的周数：%d（%.1f%%）" % (int((e <= 1e-9).sum()),
                                             100.0 * (e <= 1e-9).mean()))
    print("   e<0.3 的周数：%d（%.1f%%）" % (int((e < 0.3).sum()), 100.0 * (e < 0.3).mean()))
    print("   平均 e：%.3f   → 01 的实际平均股票暴露 ≈ %.1f%%"
          % (e.mean(), 100 * (0.70 * e.mean() + 0.30 * 0.60)))
    print("   当前偏离 %.2f%%   e=%.2f" % (float(dev.iloc[-1]) * 100, float(e.iloc[-1])))

    # ---------- B. 底仓系数 ----------
    prof = S.PROFILES["01进攻"]
    cw = prof["core_w"]
    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=prof["parts"], risk_ma=prof["risk_ma"],
                      gold_ma=S.GOLD_GATE_MA)
    span = (panel.loc[START:].index[-1] - panel.loc[START:].index[0]).days / 365.25 - 2.0

    def one(univ, floor):
        r = bt.run2(panel.loc[START:], univ, **{**base, "e_floor": floor})
        return r["_ret"]

    rows = []
    for floor in (0.0, 0.25, 0.50, 0.75, 1.00):
        r_u = one(list(S.UNIVERSE), floor)
        s_u = stats(blend_multi([core, r_u], [cw, 1 - cw], COST))
        r_n = one(narrow, floor)
        s_n = stats(blend_multi([core, r_n], [cw, 1 - cw], COST))
        r_a = one(pool, floor)
        s_a = stats(blend_multi([core, r_a], [cw, 1 - cw], COST))
        rows.append(dict(floor=floor,
                         uni=s_u["cagr"], uni_dd=s_u["mdd"],
                         ex=cagr_ex(r_u, span),
                         narrow=s_n["cagr"], narrow_dd=s_n["mdd"],
                         pool=s_a["cagr"], pool_dd=s_a["mdd"],
                         calmar=s_u["cagr"] / abs(s_u["mdd"])))
    print()
    print("B. 底仓系数（01 进攻，核心 %.0f%%）" % (cw * 100))
    print(" %-6s %8s %8s %8s %8s %8s %8s %7s" %
          ("floor", "全期", "回撤", "卡玛", "去幸运", "窄基池", "全池", "窄基回撤"))
    for x in rows:
        print(" %-6.2f %7.2f%% %7.2f%% %8.2f %7.2f%% %7.2f%% %7.2f%% %7.2f%%" % (
            x["floor"], x["uni"] * 100, x["uni_dd"] * 100, x["calmar"],
            x["ex"] * 100, x["narrow"] * 100, x["pool"] * 100, x["narrow_dd"] * 100))

    out = os.path.join(BASE, "research_v94.json")
    json.dump(dict(rows=rows,
                   e_zero_share=float((e <= 1e-9).mean()),
                   e_mean=float(e.mean()),
                   dev_now=float(dev.iloc[-1])), open(out, "w"), indent=1)
    print("\n已写入 %s" % out)


if __name__ == "__main__":
    random.seed(20261207)
    np.random.seed(20261207)
    main()

