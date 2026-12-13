# -*- coding: utf-8 -*-
"""第八十四轮：把"挑池"这件事量化——现役 11 只到底是第几名。

第八十三轮已经看到：同规则、同参数，换成当时能买到的 70 只有流动性的股票 ETF，
年化从 25.01% 掉到 9.93%。这一轮回答"这是不是运气"：
  · 留一法：抽掉任何一只，收益掉多少；
  · 随机抽池：从同一批可买标的里随机抽 11 只，抽 120 次，看现役排在哪个分位。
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
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats

BAD = ("债", "货币", "黄金", "白银", "豆粕", "原油", "能源化工", "有色期货")


def main():
    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    name_map = dict(zip(d["symbol"], d["sec_name"]))
    syms = [s for s in d["symbol"] if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    need = list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK]))
    panel = load_panel(need)

    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p).rename(columns={"date": "eob"}).set_index("eob").sort_index()
        v = pd.to_numeric(df["volume"], errors="coerce")
        c = pd.to_numeric(df["close"], errors="coerce")
        amt[s] = float((v * c).tail(250).mean()) if len(df) else 0.0
    a = pd.Series(amt)

    pool = [s for s in syms if a.get(s, 0) >= 1e7
            and not any(k in str(name_map.get(s, "")) for k in BAD)]
    pool = [s for s in pool if s in panel.columns and panel[s].notna().sum() > 400]
    print("可买池（日均≥1000万、非债金商、历史>400天）%d 只" % len(pool))

    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)

    def sat(univ):
        return bt.run2(panel, univ, **base)

    r0 = sat(list(S.UNIVERSE))
    print("现役 11 只：卫星 %.2f%% / %.2f%%" % (r0["cagr"] * 100, r0["mdd"] * 100))

    # ---- 留一法
    print("\n=== 留一法（每次拿掉一只）===")
    loo = []
    for s in S.UNIVERSE:
        u = [x for x in S.UNIVERSE if x != s]
        r = sat(u)
        loo.append((s, r["cagr"], r["mdd"]))
        print("  去掉 %-10s %6.2f%% / %6.2f%%  (%+.2f)" % (s, r["cagr"] * 100, r["mdd"] * 100,
                                                           (r["cagr"] - r0["cagr"]) * 100))

    # ---- 随机抽池
    print("\n=== 随机抽 11 只，120 次 ===")
    random.seed(20261206)
    draws = []
    for i in range(120):
        u = random.sample(pool, 11)
        r = sat(u)
        draws.append(r["cagr"])
        if (i + 1) % 30 == 0:
            print("  %d/120  当前中位 %.2f%%" % (i + 1, np.median(draws) * 100), flush=True)
    dr = np.array(draws)
    pct = float((dr < r0["cagr"]).mean() * 100)
    print("\n随机池：中位 %.2f%%  5%% 分位 %.2f%%  95%% 分位 %.2f%%  最好 %.2f%%"
          % (np.median(dr) * 100, np.percentile(dr, 5) * 100, np.percentile(dr, 95) * 100, dr.max() * 100))
    print("现役 25.01%% 在随机分布里排第 %.0f 分位（%d/%d 个随机池不如它）"
          % (pct, int((dr < r0["cagr"]).sum()), len(dr)))

    out = dict(pool=len(pool), base=float(r0["cagr"]),
               loo=[(s, float(c), float(m)) for s, c, m in loo],
               draws=[float(x) for x in dr], pctile=pct)
    with open(os.path.join(BASE, "research_v84.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v84.json")


if __name__ == "__main__":
    main()
