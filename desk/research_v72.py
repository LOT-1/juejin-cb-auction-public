# coding=utf-8
"""第七十二轮：走一遍真正的滚动前推——每年只用"当年之前"的数据挑参数。

做法：从 2016 年起，每年 1 月 1 日用此前全部历史在 6 组参数里挑卡玛最高的那组，
拿它跑当年，把每年的收益串起来。如果这条"每年现挑"的曲线和固定 12 周/40 日线
差不多，说明参数不是拟合出来的；如果现挑反而更差，说明"挑参数"这件事本身没有 alpha，
固定一套反而是对的。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd

import backtest_v10 as bt
from backtest_v37 import stats
import strategy_v51 as S

CACHE = os.path.join(BASE, "data_long")
GRID = [dict(mom_weeks=m, stop_ma=s) for m in (10, 12, 16) for s in (40, 50)]


def panel_long():
    frames = {}
    for s in set(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]):
        p = os.path.join(CACHE, s.replace(".", "_") + ".csv")
        if os.path.exists(p):
            d = pd.read_csv(p, parse_dates=["eob"]).set_index("eob")
            frames[s] = d["close"]
    return pd.DataFrame(frames).sort_index().loc["2012-06-01":]


def main():
    panel = panel_long()
    picks, rets = {}, []
    for yr in range(2016, 2027):
        hist = panel.loc[:"%d-12-31" % (yr - 1)]
        best, best_c = None, -9
        for g in GRID:
            kw = S.sat_params("01进攻")
            kw.update(g)
            st = stats(bt.run2(hist, list(S.UNIVERSE), **kw)["_ret"])
            c = st["cagr"] / abs(st["mdd"]) if st["mdd"] else -9
            if c > best_c:
                best, best_c = g, c
        kw = S.sat_params("01进攻")
        kw.update(best)
        sl = panel.loc[pd.Timestamp("%d-01-01" % yr):pd.Timestamp("%d-12-31" % yr)]
        r = bt.run2(sl, list(S.UNIVERSE), **kw)
        rets.append(r["_ret"])
        picks[yr] = "%s(c=%.2f)" % (best, best_c)
        print("%d 选 %-24s 当年 %+6.1f%%" % (yr, best, ((1 + r["_ret"]).prod() - 1) * 100))

    wf = pd.concat(rets).sort_index()
    s = stats(wf)
    print("\n滚动前推 2016-2026：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 卡玛 %.2f"
          % (s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], s["cagr"] / abs(s["mdd"])))

    base = bt.run2(panel.loc[pd.Timestamp("2016-01-01"):pd.Timestamp("2026-12-31")],
                   list(S.UNIVERSE), **S.sat_params("01进攻"))
    sb = stats(base["_ret"])
    print("固定现役同段   ：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 卡玛 %.2f"
          % (sb["cagr"] * 100, sb["mdd"] * 100, sb["sharpe"], sb["cagr"] / abs(sb["mdd"])))

    with open(os.path.join(BASE, "research_v72.json"), "w", encoding="utf-8") as f:
        json.dump({"picks": picks, "wf": dict(full=s), "base": dict(full=sb)},
                  f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v72.json")


if __name__ == "__main__":
    main()
