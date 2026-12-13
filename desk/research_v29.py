# -*- coding: utf-8 -*-
"""第十九轮：把两个盘现役的策略当成"待审的论文"来拆。

不调参数、不改任何东西，只做六件事：
 1) 收益来源拆解：每条腿单独的年化、相关性、贡献
 2) 起点敏感性：任意一个月起投，3 年期的结果分布（这是最容易翻车的地方）
 3) 滚动 3 年窗口：多少比例的时间是亏的
 4) 回撤解剖：前五大回撤的幅度、持续时间、修复时间
 5) 成本压力：0.12% / 0.24% / 0.36% 三档
 6) 与基准对照：沪深300 买入持有、60/40 股债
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


def metrics(ret):
    nav = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = nav.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = float((nav / nav.cummax() - 1).min())
    vol = float(ret.std() * np.sqrt(252))
    sharpe = float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else 0
    m = ret.resample("M").apply(lambda x: (1 + x).prod() - 1)
    return dict(cagr=float(cagr), mdd=mdd, vol=vol, sharpe=sharpe,
                calmar=float(cagr / abs(mdd)) if mdd else 0,
                win_m=float((m > 0).mean()), worst_m=float(m.min()),
                best_m=float(m.max()))


def top_dd(ret, k=5):
    nav = (1 + ret).cumprod()
    peak = nav.cummax()
    dd = nav / peak - 1
    out, used = [], []
    cur = dd.copy()
    for _ in range(k):
        if cur.empty or cur.min() >= -0.001:
            break
        trough = cur.idxmin()
        depth = float(cur.min())
        before = nav.loc[:trough]
        peak_date = before.idxmax()
        after = nav.loc[trough:]
        rec = after[after >= nav.loc[peak_date]]
        rec_date = rec.index[0] if len(rec) else None
        out.append(dict(peak=str(peak_date.date()), trough=str(trough.date()),
                        depth=depth,
                        days=int((trough - peak_date).days),
                        recover=str(rec_date.date()) if rec_date is not None else "未修复",
                        rec_days=int((rec_date - trough).days) if rec_date is not None else None))
        cur = cur.loc[:peak_date]
        used.append(peak_date)
    return out


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]

    sat = run2(panel, pool, **dict(LIVE))["_ret"]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    core = blend_multi([r_div, r_bond, r_gold], CORE_GOLD)

    acc_aggr = blend_multi([core, sat], (0.2, 0.8))     # **ST
    acc_std = blend_multi([core, sat], (0.6, 0.4))      # ***ST
    hs300 = panel["SHSE.510300"].pct_change().fillna(0)
    sixty = 0.6 * hs300 + 0.4 * r_bond

    print("==== 一、逐条腿 ====")
    print("%-16s %8s %8s %7s %7s %7s %8s" % ("腿", "年化", "回撤", "波动", "夏普", "月胜率", "最差月"))
    legs = [("红利 512890", r_div), ("国债 511260", r_bond), ("黄金 518880", r_gold),
            ("核心 60/25/15", core), ("卫星 动量轮动", sat),
            ("**ST 20/80", acc_aggr), ("***ST 60/40", acc_std),
            ("沪深300", hs300), ("60/40 股债", sixty)]
    res = {}
    for name, r in legs:
        m = metrics(r)
        res[name] = m
        print("%-16s %7.1f%% %7.1f%% %6.1f%% %7.2f %7.0f%% %7.1f%%" % (
            name, m["cagr"] * 100, m["mdd"] * 100, m["vol"] * 100,
            m["sharpe"], m["win_m"] * 100, m["worst_m"] * 100))

    print("\n==== 二、腿间相关性（日收益，全期 / 2024 起）====")
    cc = pd.DataFrame({"core": core, "sat": sat}).dropna()
    print("核心 vs 卫星  全期 %.2f    2024 起 %.2f" % (
        cc["core"].corr(cc["sat"]), cc.loc["2024-01-01":, "core"].corr(cc.loc["2024-01-01":, "sat"])))
    roll = cc["core"].rolling(60).corr(cc["sat"]).dropna()
    print("60 日滚动相关：均值 %.2f，最高 %.2f，高于 0.5 的时间占比 %.0f%%" % (
        roll.mean(), roll.max(), (roll > 0.5).mean() * 100))
    print("红利 vs 黄金 %.2f；红利 vs 国债 %.2f；黄金 vs 国债 %.2f" % (
        r_div.corr(r_gold), r_div.corr(r_bond), r_gold.corr(r_bond)))

    print("\n==== 三、起点敏感性：任意一个月起投、持有 3 年 ====")
    print("%-14s %8s %8s %8s %8s %8s" % ("组合", "中位年化", "最差", "最好", "亏损占比", "最差回撤"))
    starts = pd.date_range("2019-01-01", "2023-12-01", freq="MS")
    for name, r in (("**ST 20/80", acc_aggr), ("***ST 60/40", acc_std),
                    ("纯卫星", sat), ("纯核心", core), ("沪深300", hs300)):
        vals, mdds = [], []
        for st in starts:
            en = st + pd.DateOffset(years=3)
            seg = r.loc[st:en]
            if len(seg) < 500:
                continue
            nav = (1 + seg).cumprod()
            yrs = (seg.index[-1] - seg.index[0]).days / 365.25
            vals.append(nav.iloc[-1] ** (1 / yrs) - 1)
            mdds.append(float((nav / nav.cummax() - 1).min()))
        vals = np.array(vals)
        print("%-14s %7.1f%% %7.1f%% %7.1f%% %7.0f%% %7.1f%%" % (
            name, np.median(vals) * 100, vals.min() * 100, vals.max() * 100,
            (vals < 0).mean() * 100, min(mdds) * 100))

    print("\n==== 四、滚动 3 年窗口（步长 1 个月）亏损比例 ====")
    for name, r in (("**ST 20/80", acc_aggr), ("***ST 60/40", acc_std), ("沪深300", hs300)):
        nav = (1 + r).cumprod()
        wins = []
        for i in range(0, len(nav) - 750, 21):
            seg = nav.iloc[i:i + 750]
            wins.append(seg.iloc[-1] / seg.iloc[0] - 1)
        wins = np.array(wins)
        print("%-12s 窗口 %d 个，亏损 %d 个（%.0f%%），最差 %.1f%%，中位 %.1f%%" % (
            name, len(wins), int((wins < 0).sum()), (wins < 0).mean() * 100,
            wins.min() * 100, np.median(wins) * 100))

    print("\n==== 五、前五大回撤 ====")
    for name, r in (("**ST 20/80", acc_aggr), ("***ST 60/40", acc_std), ("纯卫星", sat)):
        print("\n%s" % name)
        for d in top_dd(r, 5):
            print("  峰 %s → 谷 %s  %.1f%%  %d 天  修复 %s（%s）" % (
                d["peak"], d["trough"], d["depth"] * 100, d["days"],
                d["recover"], ("%d 天" % d["rec_days"]) if d["rec_days"] is not None else "-"))

    print("\n==== 六、成本压力（卫星换手成本）====")
    print("%-10s %-14s %8s %8s %7s" % ("成本", "账户", "年化", "回撤", "夏普"))
    for cost in (0.0012, 0.0024, 0.0036):
        s2 = run2(panel, pool, **dict(LIVE, cost=cost))["_ret"]
        for name, cw in (("**ST", 0.2), ("***ST", 0.6)):
            r = blend_multi([core, s2], (cw, 1 - cw), cost=0.0012)
            m = metrics(r)
            print("%-10s %-14s %7.1f%% %7.1f%% %7.2f" % (
                "%.2f%%" % (cost * 100), name, m["cagr"] * 100, m["mdd"] * 100, m["sharpe"]))

    print("\n==== 七、上下行捕获（相对沪深300，月频）====")
    m_hs = hs300.resample("M").apply(lambda x: (1 + x).prod() - 1)
    for name, r in (("**ST 20/80", acc_aggr), ("***ST 60/40", acc_std)):
        m_r = r.resample("M").apply(lambda x: (1 + x).prod() - 1)
        j = pd.DataFrame({"a": m_r, "b": m_hs}).dropna()
        up = j[j["b"] > 0]
        dn = j[j["b"] <= 0]
        print("%-12s 上行捕获 %.0f%%  下行捕获 %.0f%%  涨月均值 %.1f%% 跌月均值 %.1f%%" % (
            name, up["a"].mean() / up["b"].mean() * 100,
            dn["a"].mean() / dn["b"].mean() * 100,
            up["a"].mean() * 100, dn["a"].mean() * 100))

    out = dict(legs=res, corr=dict(all=float(cc["core"].corr(cc["sat"]))),
               dd_aggr=top_dd(acc_aggr, 5), dd_std=top_dd(acc_std, 5))
    with open(os.path.join(BASE, "research_v29.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nSAVED research_v29.json")


if __name__ == "__main__":
    main()
