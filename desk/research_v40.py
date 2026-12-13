# coding=utf-8
"""第 40 号研究：三台引擎能不能拼起来赚得更多。

手上已经有三条独立跑出来的日收益序列：
  A  v5（**ST 口径：core_w=0.20、target_vol=0.30、过热兑现开）  —— 核心腿 + 14 只 ETF 动量
  B  G5（全球趋势：沪深300/纳指/黄金/红利，月末判定）        —— 与 A 同源很少
  C  纯卫星（去掉核心腿，只剩 14 只 ETF 动量）

要回答的只有一句：把 A 和 B 按不同比例掺在一起，"年化 / 回撤"这条边界
能不能推到 A 和 B 之外的更外面。推得出去就落地成第五只盘；推不出去就照原样。

口径必须干净：三条腿都先削掉头部的空值再合成。核心腿与卫星腿的可用日期
不一样（卫星要等 52 周均线成立），不先 dropna 就拼，NaN 会顺着
blend_multi 的权重漂移一路污染到后面，年化能虚高两个点。
"""
import json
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
from backtest_v26 import blend_multi                          # noqa: E402
from backtest_v37 import (UNIVERSE, RISK, BOND, GOLD,         # noqa: E402
                          core_ret, account, stats)

LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80, target_vol=0.30,
            heat_look=20, heat_thr=0.25, heat_cut=0.5)

BENCH = "SHSE.510300"
SPLIT = pd.Timestamp("2023-01-01")


def yearly(ret):
    return ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)


def line(name, ret, split=True):
    st = stats(ret)
    s = "%-18s %6.1f%% %7.1f%% %5.2f" % (
        name, st["cagr"] * 100, st["mdd"] * 100, st["sharpe"])
    if split:
        for tag, sub in (("前", ret[ret.index < SPLIT]), ("后", ret[ret.index >= SPLIT])):
            s2 = stats(sub)
            s += " | %s %5.1f%%/%5.1f%%" % (tag, s2["cagr"] * 100, s2["mdd"] * 100)
    return s


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    core = core_ret(panel).dropna()
    sat = run2(panel, UNIVERSE, **LIVE)["_ret"].dropna()
    A = account(core, sat, 0.20).dropna()
    B = g5.backtest(g5.load())["ret"].dropna()
    C = sat

    print("样本 %s ~ %s，%d 个交易日\n" % (A.index[0].date(), A.index[-1].date(), len(A)))
    print("%-18s %7s %8s %6s   %s" % ("", "年化", "回撤", "夏普", "样本内/外"))
    print("-" * 92)
    for nm, r in (("A v5(**ST)", A), ("B 全球趋势 G5", B), ("C 纯卫星", C)):
        print(line(nm, r))

    print("\n【A 掺 B】")
    rows = []
    rmap = {}
    for wa in range(100, -1, -10):
        wb = 100 - wa
        r = blend_multi([A, B], [wa / 100.0, wb / 100.0]).dropna()
        rmap[wa] = r
        print(line("A%3d / B%3d" % (wa, wb), r))
        st = stats(r)
        rows.append({"wa": wa, "cagr": st["cagr"], "mdd": st["mdd"], "sharpe": st["sharpe"]})

    print("\n【逐年收益】")
    tab = pd.DataFrame({("A%03d" % w): yearly(rmap[w]) for w in (100, 70, 60, 50, 30, 0)})
    tab["B100"] = yearly(B)
    print((tab * 100).round(1).to_string())
    print("\n最差一年：")
    for c in tab.columns:
        print("  %-6s %+5.1f%%（%s）" % (c, tab[c].min() * 100, tab[c].idxmin()))

    print("\n【滚动 252 日最差】")
    for w in (100, 70, 60, 50, 0):
        r = rmap[w]
        eq = (1 + r).cumprod()
        w1 = eq.pct_change(252)
        print("  A%03d  %6.1f%%  截至 %s" % (w, w1.min() * 100, w1.idxmin().date()))

    print("\n【相关性】")
    df = pd.DataFrame({"A": A, "B": B, "C": C}).dropna()
    print(df.corr().round(2).to_string())
    print("近两年：")
    print(df[df.index >= pd.Timestamp("2024-01-01")].corr().round(2).to_string())

    best = max(rows, key=lambda x: x["sharpe"])
    print("\nA+B 夏普最高：A%d/B%d → %.1f%% / %.1f%% / %.2f" % (
        best["wa"], 100 - best["wa"], best["cagr"] * 100, best["mdd"] * 100, best["sharpe"]))

    # ---------- 市场状态 ----------
    last = panel.index[-1]
    ma252 = panel.rolling(252).mean()
    print("\n【市场状态 %s】" % last.date())
    for tag, sym in (("沪深300", BENCH), ("红利", RISK), ("国债", BOND), ("黄金", GOLD)):
        p = panel[sym]
        print("  %-6s 收 %8.3f | 52周线 %8.3f | 偏离 %+6.1f%% | 20日 %+6.1f%% | 60日 %+6.1f%%" % (
            tag, p.iloc[-1], ma252[sym].iloc[-1],
            (p.iloc[-1] / ma252[sym].iloc[-1] - 1) * 100,
            (p.iloc[-1] / p.iloc[-21] - 1) * 100,
            (p.iloc[-1] / p.iloc[-61] - 1) * 100))
    above = sum(1 for s in UNIVERSE if panel[s].iloc[-1] > ma252[s].iloc[-1])
    print("  宽度：14 只 ETF 里 %d 只站上 52 周线（%d%%）" % (above, above * 100.0 / len(UNIVERSE)))
    p = panel[BENCH]
    print("  沪深300 距一年高点 %.1f%% | 20 日年化波动 %.1f%%" % (
        (p.iloc[-1] / p.iloc[-252:].max() - 1) * 100,
        p.pct_change().iloc[-20:].std() * np.sqrt(252) * 100))
    rel = panel["SHSE.512100"] / panel[BENCH]
    print("  中证1000/沪深300 60 日相对 %+.1f%%" % ((rel.iloc[-1] / rel.iloc[-61] - 1) * 100))

    print("\n【G5 四资产趋势】")
    for sym, nm in ((BENCH, "沪深300"), ("SHSE.513100", "纳指"),
                    (GOLD, "黄金"), (RISK, "红利")):
        p = panel[sym]
        on = (p.iloc[-1] > p.rolling(200).mean().iloc[-1]) and (p.iloc[-1] / p.iloc[-126] - 1 > 0)
        print("  %-6s %s" % (nm, "在趋势内" if on else "空仓"))

    with open(os.path.join(BASE, "research_v40.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
