# coding=utf-8
"""第六十八轮：参数是不是 2018-2026 这一段"调"出来的？拿 2013-2018 反证。

第六十七轮把数据推到 2012 年，卫星引擎在 2013-2018（含 2015 杠杆牛与股灾）
跑出 11.4% 年化、2015 年 +87.1%，说明规则本身能活过大泡沫。
但"能活"不等于"参数没拟合"——如果 12 周窗口、40 日止损、入场确认这些数字
只在 2018 之后成立，那它们就是拟合出来的。这一轮在 2013-2018 上把它们重扫一遍。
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
    pre = panel.loc[:"2018-05-31"]
    out = {}

    def row(nm, prof, over):
        kw = S.sat_params(prof)
        kw.update(over)
        r = bt.run2(pre, list(S.UNIVERSE), **kw)
        s = stats(r["_ret"])
        c = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
        print("%-28s %-3s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
              % (nm, prof[:2], s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], c, r["trades"]))
        out["%s-%s" % (prof[:2], nm)] = dict(full=s, trades=r["trades"])

    for mw in (6, 8, 10, 12, 16, 20):
        row("mom_weeks=%d" % mw, "01进攻", dict(mom_weeks=mw))
    print("")
    for sm in (30, 40, 50, 60):
        row("stop_ma=%d" % sm, "01进攻", dict(stop_ma=sm))
    print("")
    for eu in (2, 4, 6):
        row("entry_up=%d" % eu, "01进攻", dict(entry_up=eu))
    print("")
    for v in (0.22, 0.26, 0.30):
        row("vol=%.2f" % v, "01进攻", dict(target_vol=v))
    print("")
    for mc in (0.6, 0.8, 0.9):
        row("max_corr=%.1f" % mc, "01进攻", dict(max_corr=mc))

    with open(os.path.join(BASE, "research_v68.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v68.json")


if __name__ == "__main__":
    main()
