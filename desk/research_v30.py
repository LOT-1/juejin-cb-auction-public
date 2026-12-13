# -*- coding: utf-8 -*-
"""第二十轮：补上 v29 缺的三块硬证据。

 1) 正确的回撤事件表（把水下区间切段，按深度排序，而不是简单截断）
 2) 事件研究：历史上几次真正的股灾里，这两个账户各亏多少
 3) 一年期结果的分布（块状自助法），以及黄金腿到底贡献了多少
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
CORE_GOLD = (0.60, 0.25, 0.15)
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def episodes(ret):
    """把净值曲线切成一段段水下区间，每段算深度/长度/修复时间。"""
    nav = (1 + ret).cumprod()
    peak = nav.cummax()
    under = nav < peak - 1e-12
    out = []
    i, idx = 0, nav.index
    n = len(nav)
    while i < n:
        if not under.iloc[i]:
            i += 1
            continue
        j = i
        while j < n and under.iloc[j]:
            j += 1
        seg = nav.iloc[i:j]
        trough = seg.idxmin()
        peak_val = peak.iloc[i]
        peak_date = nav.loc[:idx[i]].idxmax()
        depth = float(seg.min() / peak_val - 1)
        rec = nav.iloc[j:]
        rec_ok = rec[rec >= peak_val]
        out.append(dict(peak=str(peak_date.date()), trough=str(trough.date()),
                        depth=depth,
                        down_days=int((trough - peak_date).days),
                        rec=str(rec_ok.index[0].date()) if len(rec_ok) else "未修复",
                        rec_days=int((rec_ok.index[0] - trough).days) if len(rec_ok) else None))
        i = j
    out.sort(key=lambda d: d["depth"])
    return out[:6]


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    sat = run2(panel, pool, **dict(LIVE))["_ret"]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    core = blend_multi([r_div, r_bond, r_gold], CORE_GOLD)
    aggr = blend_multi([core, sat], (0.2, 0.8))
    std = blend_multi([core, sat], (0.6, 0.4))
    hs300 = panel["SHSE.510300"].pct_change().fillna(0)

    print("==== 一、真正的回撤事件（水下区间切段）====")
    for name, r in (("**ST 20/80", aggr), ("***ST 60/40", std), ("纯核心", core)):
        print("\n%s" % name)
        for d in episodes(r):
            print("  %s → %s  %6.1f%%  跌 %3d 天  修复 %s%s" % (
                d["peak"], d["trough"], d["depth"] * 100, d["down_days"], d["rec"],
                "（%d 天）" % d["rec_days"] if d["rec_days"] is not None else ""))

    print("\n==== 二、事件研究：股灾里各亏多少 ====")
    events = [("2020 疫情", "2020-01-20", "2020-03-23"),
              ("2022 全年熊", "2022-01-01", "2022-10-31"),
              ("2024 年初", "2024-01-01", "2024-02-05"),
              ("2025 关税", "2025-04-01", "2025-04-30"),
              ("2026 回调", "2026-10-01", "2026-12-04")]
    print("%-14s %10s %12s %12s %12s" % ("事件", "沪深300", "**ST", "***ST", "纯核心"))
    rows = []
    for name, a, b in events:
        vals = []
        for r in (hs300, aggr, std, core):
            seg = r.loc[a:b]
            vals.append(float((1 + seg).prod() - 1) if len(seg) else float("nan"))
        print("%-14s %9.1f%% %11.1f%% %11.1f%% %11.1f%%" % (
            name, vals[0] * 100, vals[1] * 100, vals[2] * 100, vals[3] * 100))
        rows.append(dict(name=name, hs=vals[0], aggr=vals[1], std=vals[2], core=vals[3]))

    print("\n==== 三、一年期结果分布（块状自助，5000 次）====")
    rng = np.random.default_rng(20261205)

    def boot(r, n=5000, span=252, block=10):
        v = r.values
        L = len(v)
        nb = span // block
        out = np.empty(n)
        for k in range(n):
            st = rng.integers(0, L - span, nb)
            idx = (st[:, None] + np.arange(block)[None, :]).ravel()
            out[k] = np.prod(1 + v[idx]) - 1
        return out

    print("%-14s %9s %9s %9s %9s %9s" % ("组合", "5%分位", "中位", "95%分位", "亏损概率", "跌破-10%"))
    for name, r in (("**ST 20/80", aggr), ("***ST 60/40", std), ("沪深300", hs300)):
        b = boot(r)
        print("%-14s %8.1f%% %8.1f%% %8.1f%% %8.0f%% %8.0f%%" % (
            name, np.percentile(b, 5) * 100, np.median(b) * 100,
            np.percentile(b, 95) * 100, (b < 0).mean() * 100, (b < -0.10).mean() * 100))

    print("\n==== 四、逐年贡献（60/40，按腿拆）====")
    print("%-6s %9s %9s %9s %9s" % ("年", "核心贡献", "卫星贡献", "合计", "沪深300"))
    for y in range(2019, 2027):
        c = core.loc[str(y)]
        s = sat.loc[str(y)]
        if not len(c):
            continue
        rc = (1 + c).prod() - 1
        rs = (1 + s).prod() - 1
        tot = (1 + 0.6 * c + 0.4 * s).prod() - 1
        h = (1 + hs300.loc[str(y)]).prod() - 1
        print("%-6d %8.1f%% %8.1f%% %8.1f%% %8.1f%%" % (
            y, 0.6 * rc * 100, 0.4 * rs * 100, tot * 100, h * 100))

    print("\n==== 五、三条核心腿各自的逐年表现 ====")
    print("%-6s %9s %9s %9s" % ("年", "红利", "黄金", "国债"))
    for y in range(2019, 2027):
        vals = []
        for r in (r_div, r_gold, r_bond):
            seg = r.loc[str(y)]
            vals.append(((1 + seg).prod() - 1) * 100 if len(seg) else float("nan"))
        print("%-6d %8.1f%% %8.1f%% %8.1f%%" % (y, vals[0], vals[1], vals[2]))

    print("\n==== 六、卫星的最差 20 天与修复 ====")
    w20 = sat.rolling(20).apply(lambda x: (1 + x).prod() - 1)
    worst = w20.nsmallest(3)
    for dt, v in worst.items():
        after = sat.loc[dt:]
        nav = (1 + after).cumprod()
        rec = nav[nav >= 1.0]
        print("  截至 %s 的 20 日累计 %.1f%%，之后%s" % (
            dt.date(), v * 100,
            ("%d 天收复" % len(after.loc[:rec.index[0]])) if len(rec) else "样本内未收复"))

    with open(os.path.join(BASE, "research_v30.json"), "w", encoding="utf-8") as f:
        json.dump(dict(events=rows, dd_aggr=episodes(aggr), dd_std=episodes(std)),
                  f, ensure_ascii=False, indent=1, default=str)
    print("\nSAVED research_v30.json")


if __name__ == "__main__":
    main()
