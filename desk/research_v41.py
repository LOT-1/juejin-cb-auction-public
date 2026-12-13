# coding=utf-8
"""第 41 号研究：组合到底在哪几年救命，以及今天的市场状态读数。

上半段——逐年收益。一条曲线好看不代表能拿住，要看坏年份会不会把人赶下车。
下半段——全部用本地日线现算，不引用任何人的判断。
"""
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(os.path.dirname(BASE), "paper"))

import g5                                                     # noqa: E402
from backtest_v3 import load_panel                            # noqa: E402
from backtest_v10 import run2                                 # noqa: E402
from backtest_v26 import LIVE, blend_multi                    # noqa: E402
from backtest_v37 import (UNIVERSE, RISK, BOND, GOLD,         # noqa: E402
                          core_ret, account, stats)

BENCH = "SHSE.510300"
DEFENSIVE = "SHSE.511260"


def yearly(ret):
    return ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)


def rolling_worst(ret, win=252):
    eq = (1 + ret).cumprod()
    r = eq.pct_change(win)
    return float(r.min()), r.idxmin().date() if len(r.dropna()) else None


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    core = core_ret(panel)
    kw = dict(LIVE)
    kw["target_vol"] = 0.30
    sat = run2(panel, UNIVERSE, **kw)["_ret"]
    A = account(core, sat, 0.20)
    B = g5.backtest(g5.load())["ret"]

    books = {
        "A 全仓": [A],
        "A70/B30": [A, B],
        "A60/B40": [A, B],
        "A50/B50": [A, B],
        "B 全仓": [B],
    }
    ws = {"A 全仓": [1.0], "A70/B30": [0.7, 0.3], "A60/B40": [0.6, 0.4],
          "A50/B50": [0.5, 0.5], "B 全仓": [1.0]}
    rets = {k: blend_multi(books[k], ws[k]) for k in books}

    print("【逐年收益】")
    tab = pd.DataFrame({k: yearly(v) for k, v in rets.items()})
    tab.index = [str(i) for i in tab.index]
    print((tab * 100).round(1).to_string())
    print("\n最差一年：")
    for k in tab.columns:
        print("  %-8s %+5.1f%%（%s）" % (k, tab[k].min() * 100, tab[k].idxmin()))

    print("\n【滚动一年最差】")
    for k, v in rets.items():
        w, d = rolling_worst(v)
        print("  %-8s %6.1f%%  截至 %s" % (k, w * 100, d))

    print("\n【逐年跑赢 A 的次数】")
    for k in tab.columns:
        if k == "A 全仓":
            continue
        win = int((tab[k] > tab["A 全仓"]).sum())
        print("  %-8s %d/%d 年" % (k, win, len(tab)))

    # ---------- 市场状态 ----------
    last = panel.index[-1]
    px = panel
    ma252 = px.rolling(252).mean()
    print("\n【市场状态 %s】" % last.date())
    for tag, sym in (("沪深300", BENCH), ("红利", RISK), ("国债", BOND), ("黄金", GOLD)):
        p = px[sym]
        dev = p.iloc[-1] / ma252[sym].iloc[-1] - 1
        r20 = p.iloc[-1] / p.iloc[-21] - 1
        r60 = p.iloc[-1] / p.iloc[-61] - 1
        print("  %-6s 收 %8.3f | 52周线 %8.3f | 偏离 %+6.1f%% | 20日 %+6.1f%% | 60日 %+6.1f%%"
              % (tag, p.iloc[-1], ma252[sym].iloc[-1], dev * 100, r20 * 100, r60 * 100))

    above = sum(1 for s in UNIVERSE if px[s].iloc[-1] > ma252[s].iloc[-1])
    print("  宽度：14 只 ETF 里 %d 只站上 52 周线（%d%%）" % (above, above * 100.0 / len(UNIVERSE)))

    p = px[BENCH]
    hi = p.iloc[-252:].max()
    print("  沪深300 距一年高点 %.1f%%" % ((p.iloc[-1] / hi - 1) * 100))
    rv = p.pct_change().iloc[-20:].std() * np.sqrt(252)
    print("  沪深300 20 日年化波动 %.1f%%" % (rv * 100))

    rel = px["SHSE.512100"] / px[BENCH]
    print("  中证1000/沪深300 60 日相对 %+.1f%%" % ((rel.iloc[-1] / rel.iloc[-61] - 1) * 100))

    # G5 的四资产趋势判定
    print("\n【G5 四资产是否在趋势中】")
    for sym, nm in (("SHSE.510300", "沪深300"), ("SHSE.513100", "纳指"),
                    ("SHSE.518880", "黄金"), (RISK, "红利")):
        p = px[sym]
        cond_ma = p.iloc[-1] > p.rolling(200).mean().iloc[-1]
        cond_6m = p.iloc[-1] / p.iloc[-126] - 1 > 0
        print("  %-6s 200日线 %s | 近6月 %s → %s" % (
            nm, "上" if cond_ma else "下", "正" if cond_6m else "负",
            "在趋势内" if (cond_ma and cond_6m) else "空仓"))


if __name__ == "__main__":
    main()
