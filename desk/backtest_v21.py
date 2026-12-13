# coding=utf-8
"""第十一轮补充：相关性闸门的平台形状与稳健性。

v20 里 0.75 是全期最好的（16.4%，样本外 13.6%），但 0.65 掉到 6.4%，
看着像踩在悬崖边。这一轮做两件事：

一、把闸门从 0.55 到 0.90 每 0.05 扫一遍，看清是平台还是一个点。
二、换一条样本切分（2018~2021 训练 / 2022 起检验），再看同一批参数，
   避免"只对某一条分界线好看"。同时把成本翻一倍（单边 0.24%）做压力测试。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85, stop_ma=40)
COST2 = 0.0024

def case(**kw):
    d = dict(LIVE)
    d.update(kw)
    return d


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS1 = panel.loc[:"2023-12-31"]
    OOS1 = panel.loc["2023-12-29":]
    IS2 = panel.loc[:"2021-12-31"]
    OOS2 = panel.loc["2021-12-30":]

    rows = []
    print("%-12s %8s %8s %8s %7s | %8s %8s | %8s %8s | %8s" % (
        "闸门", "全期年化", "全期回撤", "夏普", "调仓", "切1内", "切1外",
        "切2内", "切2外", "双倍成本"))
    print("-" * 96)
    for c in [None, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]:
        kw = case() if c is None else case(max_corr=c)
        full = run2(panel, core, **kw)
        a1 = run2(IS1, core, **kw)
        b1 = run2(OOS1, core, **kw)
        a2 = run2(IS2, core, **kw)
        b2 = run2(OOS2, core, **kw)
        cf = run2(panel, core, cost=COST2, **kw)
        label = "无闸门" if c is None else "<%.2f" % c
        row = {"label": label,
               "full": {k: v for k, v in full.items() if k not in ("_ret", "_sig")},
               "split1_is": a1["cagr"], "split1_oos": b1["cagr"],
               "split2_is": a2["cagr"], "split2_oos": b2["cagr"],
               "cost2_cagr": cf["cagr"], "cost2_sharpe": cf["sharpe"]}
        rows.append(row)
        print("%-12s %7.1f%% %7.1f%% %8.2f %7d | %7.1f%% %7.1f%% | %7.1f%% %7.1f%% | %7.1f%%" % (
            label, full["cagr"] * 100, full["mdd"] * 100, full["sharpe"], full["trades"],
            a1["cagr"] * 100, b1["cagr"] * 100, a2["cagr"] * 100, b2["cagr"] * 100,
            cf["cagr"] * 100))

    with open(os.path.join(BASE, "backtest_v21.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v21.json")


if __name__ == "__main__":
    main()
