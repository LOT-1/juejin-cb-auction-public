# coding=utf-8
"""第七十一轮：把参数放进三个不同的年代里看——2013-2016 / 2017-2020 / 2021-2026。

如果 12 周窗口只在某一段最好，那它就是拟合；如果三段都在前三，才是"平台"。
同一张表顺带回答：档位闸 vs 二值闸、过热兑现到底有没有用。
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


WINS = [("2013-2016", "2013-01-01", "2016-12-31"),
        ("2017-2020", "2017-01-01", "2020-12-31"),
        ("2021-2026", "2021-01-01", "2026-12-31")]

ARMS = [("base", {}),
        ("mom=8", dict(mom_weeks=8)), ("mom=10", dict(mom_weeks=10)),
        ("mom=16", dict(mom_weeks=16)), ("mom=20", dict(mom_weeks=20)),
        ("stop=30", dict(stop_ma=30)), ("stop=50", dict(stop_ma=50)),
        ("no-heat", dict(heat_look=None)),
        ("binary-gate", dict(graded_band=None))]


def main():
    panel = panel_long()
    out = {}
    print("%-10s" % "窗口" + "".join("%18s" % a for a, _ in ARMS))
    for wn, s0, s1 in WINS:
        sl = panel.loc[s0:s1]
        line = "%-10s" % wn
        for an, over in ARMS:
            kw = S.sat_params("01进攻")
            kw.update(over)
            r = bt.run2(sl, list(S.UNIVERSE), **kw)
            st = stats(r["_ret"])
            out["%s-%s" % (wn, an)] = dict(full=st, trades=r["trades"])
            line += "%9.1f/%6.1f" % (st["cagr"] * 100, st["mdd"] * 100)
        print(line)
    print("\n每格：年化% / 回撤%（01 档卫星，不含核心）")
    with open(os.path.join(BASE, "research_v71.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v71.json")


if __name__ == "__main__":
    main()
