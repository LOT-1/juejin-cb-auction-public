# coding=utf-8
"""第七十轮：风控闸在 2015 年到底值多少钱？

现役的"沪深300 在 52 周线下方就撤"这条闸，是在 2018 年之后的样本里选的（52 周是峰）。
2013-2018 有完整的杠杆牛与股灾，正好用来量化这条闸的贡献：关掉它、换成 26/39 周，看差多少。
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
    for nm, over in (("现役（52周+档位）", {}),
                     ("关掉闸（只留止损）", dict(regime="none", graded_band=None)),
                     ("26 周线", dict(regime_weeks=26)),
                     ("39 周线", dict(regime_weeks=39))):
        for tag, prof in (("01", "01进攻"), ("02", "02稳健")):
            kw = S.sat_params(prof)
            kw.update(over)
            r = bt.run2(pre, list(S.UNIVERSE), **kw)
            s = stats(r["_ret"])
            c = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
            print("%-24s %s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f"
                  % (nm, tag, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], c))
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=r["trades"])
    with open(os.path.join(BASE, "research_v70.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v70.json")


if __name__ == "__main__":
    main()
