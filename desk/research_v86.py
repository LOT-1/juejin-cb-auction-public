# -*- coding: utf-8 -*-
"""第八十六轮：把"合理性"拆成两问，用同一段行情回答。

问一：现役 11 只是不是后见之明挑出来的？
      —— 同一批 70 只可买 ETF 里随机抽 11 只，抽 40 次，看 25% 排在哪个分位。
问二：就算池子不动，"按动量排序"比"随机抽两只"强多少？
      —— 池子固定 11 只，把排序换成随机，抽 40 次。
两问都在 2019-01 之后同一段行情里跑，避免窗口不一致。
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
START = pd.Timestamp("2019-01-21")


def main():
    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    name_map = dict(zip(d["symbol"], d["sec_name"]))
    syms = [s for s in d["symbol"] if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    need = list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK]))
    panel = load_panel(need).loc[START:]
    print("面板 %d 行 × %d 列，起点 %s" % (panel.shape[0], panel.shape[1], panel.index[0].date()))

    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p).rename(columns={"date": "eob"}).set_index("eob").sort_index()
        v = pd.to_numeric(df["volume"], errors="coerce")
        c = pd.to_numeric(df["close"], errors="coerce")
        amt[s] = float((v * c).tail(250).mean()) if len(df) else 0.0
    a = pd.Series(amt)
    pool = [s for s in syms if a.get(s, 0) >= 1e7
            and not any(k in str(name_map.get(s, "")) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    print("可买池 %d 只" % len(pool))

    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)

    def blend(univ, **kw):
        p = dict(base)
        p.update(kw)
        r = bt.run2(panel, univ, **p)
        acct = blend_multi([core, r["_ret"]], [0.20, 0.80], COST)
        s = stats(acct)
        return s["cagr"], s["mdd"], r["_ret"]

    c0, m0, _ = blend(list(S.UNIVERSE))
    print("\n现役 11 只（2019-01 起）：年化 %.2f%%  回撤 %.2f%%  卡玛 %.2f" % (c0 * 100, m0 * 100, c0 / abs(m0)))
    cD, mD, _ = blend(pool)
    print("换成全部 %d 只：      年化 %.2f%%  回撤 %.2f%%" % (len(pool), cD * 100, mD * 100))

    random.seed(20261206)
    np.random.seed(20261206)

    # 问一：随机抽 11 只
    print("\n=== 问一：从 %d 只里随机抽 11 只，40 次 ===" % len(pool))
    pool_draws = []
    for i in range(40):
        u = random.sample(pool, 11)
        c, m, _ = blend(u)
        pool_draws.append(c)
        if (i + 1) % 10 == 0:
            print("  %d/40 中位 %.2f%%" % (i + 1, np.median(pool_draws) * 100), flush=True)
    pd_ = np.array(pool_draws)
    print("随机池：中位 %.2f%%  最好 %.2f%%  最差 %.2f%%"
          % (np.median(pd_) * 100, pd_.max() * 100, pd_.min() * 100))
    print("现役 %.2f%% 排在 %.0f 分位（%d/40 个随机池比它差）"
          % (c0 * 100, (pd_ < c0).mean() * 100, int((pd_ < c0).sum())))

    # 问二：池子固定，排序换随机
    print("\n=== 问二：池子固定 11 只，只把排序换成随机，40 次 ===")
    mon = []
    for i in range(40):
        c, m, _ = blend(list(S.UNIVERSE), rand_seed=1000 + i)
        mon.append(c)
        if (i + 1) % 10 == 0:
            print("  %d/40 中位 %.2f%%" % (i + 1, np.median(mon) * 100), flush=True)
    mo = np.array(mon)
    print("随机排序：中位 %.2f%%  90 分位 %.2f%%  最好 %.2f%%  最差 %.2f%%"
          % (np.median(mo) * 100, np.percentile(mo, 90) * 100, mo.max() * 100, mo.min() * 100))
    print("动量排序 %.2f%% 排在 %.0f 分位" % (c0 * 100, (mo < c0).mean() * 100))

    out = dict(c0=float(c0), m0=float(m0), cD=float(cD), mD=float(mD),
               pool_draws=[float(x) for x in pd_], monkey=[float(x) for x in mo])
    with open(os.path.join(BASE, "research_v86.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v86.json")


if __name__ == "__main__":
    main()
