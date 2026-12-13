# coding=utf-8
"""第十四轮：两条互不相干的收益流，能不能拼成一条更好的。

v11 是"动量轮动"，收益来自趋势；70/30（红利低波+十年国债）是"静态配置"，
收益来自红利资产本身的股息与慢涨。这两条的收益来源不是同一件事，
理论上能互相对冲、把夏普抬上去。

试的不是参数，是结构：核心仓位固定吃 70/30，卫星仓位（v11 引擎）
在旁边做轮动。核心越大越稳，卫星越大越激进——扫一遍，看有没有
"收益比 70/30 高、回撤却差不多"的那个点。
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80)


def stats(ret):
    nav = (1 + ret).cumprod()
    n = len(ret) / 252.0
    cagr = nav.iloc[-1] ** (1 / n) - 1
    mdd = (nav / nav.cummax() - 1).min()
    sharpe = ret.mean() / ret.std() * np.sqrt(252) if ret.std() > 0 else 0
    calmar = cagr / abs(mdd) if mdd < 0 else 0
    return dict(cagr=float(cagr), mdd=float(mdd), sharpe=float(sharpe),
                calmar=float(calmar), n=len(ret))


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    # 两条腿
    v11 = run2(panel, core, **dict(LIVE, target_vol=0.22))["_ret"]
    static = panel[["SHSE.512890", "SHSE.511260"]].dropna()
    r_static = (static["SHSE.512890"].pct_change().fillna(0) * 0.7 +
                static["SHSE.511260"].pct_change().fillna(0) * 0.3)

    # 取交集，两条腿同一段交易日
    common = v11.index.intersection(r_static.index)
    v11 = v11.loc[common]
    r_static = r_static.loc[common]
    print("共同区间 %s ~ %s，%d 个交易日（%.1f 年）\n" % (
        common[0].date(), common[-1].date(), len(common), len(common) / 252.0))

    print("%-14s %8s %8s %7s %8s %10s" % ("核心/卫星", "年化", "回撤", "夏普", "Calmar", "2021-24"))
    print("-" * 62)
    rows = []

    def yearly_ret(r):
        y = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        return (mid - 1), y

    for core_w in (1.0, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.0):
        ret = core_w * r_static + (1 - core_w) * v11
        s = stats(ret)
        mid, y = yearly_ret(ret)
        label = "%.0f/%.0f" % (core_w * 100, (1 - core_w) * 100)
        print("%-14s %6.1f%% %7.1f%% %6.2f %7.2f %9.1f%%" % (
            label, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"],
            s["calmar"], mid * 100))
        rows.append({"core": core_w, "label": label,
                     "cagr": s["cagr"], "mdd": s["mdd"], "sharpe": s["sharpe"],
                     "calmar": s["calmar"], "mid": float(mid),
                     "yearly": {str(i): float(v) for i, v in y.items()}})

    print("\n==== 逐年 ====")
    yy = [i for i in range(2019, 2027)]
    print("%-10s" % "核心/卫星" + "".join("%6d" % i for i in yy))
    for row in rows:
        s = row["yearly"]
        print("%-10s" % row["label"] + "".join(
            "%5.0f%%" % (s[str(i)] * 100) if str(i) in s else "     -" for i in yy))

    with open(os.path.join(BASE, "backtest_v24.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v24.json")


if __name__ == "__main__":
    main()
