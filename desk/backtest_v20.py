# coding=utf-8
"""第十一轮（精进）：换的是"选谁"和"多久动一次"，不是参数。

前几轮把所有窗口、持仓数、止损线都扫完了，结论是现版已在平台中央。
再往上找收益，只能在结构上动，这一轮试三件此前一次没碰过的事：

一、动量除以波动（riskadj）。
   同样涨 30% 的两只，一只慢慢爬、一只上下乱窜，旧版按"谁涨得多"选，
   会把后者排前面。改成"单位波动的涨幅"，等于要求趋势干净。

二、相关性上限（max_corr）。
   两只都取动量最强时，经常同时买到同一波行情的两兄弟（半导体+半导体设备）。
   仓位看着分散、其实压在一个东西上。加一道相关性闸门，第二只换次优但不同源的。

三、换手死区（deadband）。
   周频目标每期都在小幅漂移，为了 2% 的权重差付一次单边 0.12% 的来回，
   长期是纯损耗。给"不动"设一个门槛。

口径、成本、止损（40 日线）全部沿用 v10，改的只有上面三处。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
STOP = 40
# 现役口径（与 v18/v19 一致）：52 周线、单只上限 85%、连续仓位 ±2%、40 日线止损
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85, stop_ma=STOP)


def case(**kw):
    d = dict(LIVE)
    d.update(kw)
    return d


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    cases = [
        ("v10 基线", case()),
        ("动量/波动 排序", case(rank_mode="riskadj")),
        ("相关性<0.85", case(max_corr=0.85)),
        ("相关性<0.75", case(max_corr=0.75)),
        ("相关性<0.65", case(max_corr=0.65)),
        ("死区 4%", case(deadband=0.04)),
        ("死区 8%", case(deadband=0.08)),
        ("动量波动+相关0.85", case(rank_mode="riskadj", max_corr=0.85)),
        ("动量波动+相关0.75", case(rank_mode="riskadj", max_corr=0.75)),
        ("相关0.75+死区4%", case(max_corr=0.75, deadband=0.04)),
        ("三项全开(0.75)", case(rank_mode="riskadj", max_corr=0.75, deadband=0.04)),
    ]

    print("%-20s %22s %22s" % ("方案", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    print("-" * 70)
    rows = []
    for label, kw in cases:
        a = run2(IS, core, **kw)
        b = run2(OOS, core, **kw)
        rows.append((label, a, b, kw))
        print("%-20s  %5.1f%%/%6.1f%%/%.2f    %5.1f%%/%6.1f%%/%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 全期 ====")
    print("%-20s %7s %7s %7s %8s   %s" % ("方案", "年化", "回撤", "夏普", "调仓次", "2021~2024"))
    years = {}
    for label, _, _, kw in rows:
        r = run2(panel, core, **kw)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        years[label] = y
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        print("%-20s %6.1f%% %6.1f%% %7.2f %8d   %+6.1f%%" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"],
            (mid - 1) * 100))

    print("\n==== 逐年 ====")
    yy = [i for i in range(2018, 2027)]
    print("%-20s" % "方案" + "".join("%7d" % i for i in yy))
    for label, _, _, _ in rows:
        s = years[label]
        print("%-20s" % label[:20] + "".join(
            "%6.0f%%" % (s[i] * 100) if i in s.index else "      -" for i in yy))

    payload = {
        "cases": [{"label": l,
                   "is": {k: v for k, v in a.items() if k not in ("_ret", "_sig")},
                   "oos": {k: v for k, v in b.items() if k not in ("_ret", "_sig")}} for l, a, b, _ in rows],
        "yearly": {k: {str(i): float(v) for i, v in s.items()}
                   for k, s in years.items()},
    }
    with open(os.path.join(BASE, "backtest_v20.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v20.json")


if __name__ == "__main__":
    main()
