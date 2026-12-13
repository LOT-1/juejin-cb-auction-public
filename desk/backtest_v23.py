# coding=utf-8
"""第十三轮：两亿的盘，风险预算该给多大。

上一轮量出：2 亿本金下，v11 原口径（目标波动 22%）年化 14.8%、回撤 −19%；
成本翻倍后 11.5%。对一个两亿的"稳健盘"，−19% 意味着一周之内账面
少了 3800 万，这不叫稳健。

这一轮只扫一件事：把目标波动压到多少，收益还能留住、回撤能收到
一个两亿账户睡得着的水平。池子按容量筛（只剔 515030，它的日成交额
装不下 8000 万），其余口径不动。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80)


def main():
    panel = load_panel([s for s, _ in POOL + BONDS])
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    pool = [s for s in core if s != "SHSE.515030"]     # 2 亿下唯一装不下的

    print("池子 %d 只（剔除 515030）\n" % len(pool))
    print("%-18s %8s %8s %7s %6s %9s %9s" % (
        "目标波动", "年化", "回撤", "夏普", "笔数", "2021-24", "样本外"))
    print("-" * 70)
    rows = []
    for vol in (0.22, 0.18, 0.16, 0.14, 0.12, 0.10):
        kw = dict(LIVE, target_vol=vol)
        r = run2(panel, pool, **kw)
        oos = run2(panel.loc["2023-12-29":], pool, **kw)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        # 最差单年
        worst = min(y.values) if len(y) else 0
        print("%-18s %6.1f%% %7.1f%% %6.2f %6d %8.1f%% %8.1f%%   最差年 %+.0f%%" % (
            "%.0f%%" % (vol * 100), r["cagr"] * 100, r["mdd"] * 100, r["sharpe"],
            r["trades"], (mid - 1) * 100, oos["cagr"] * 100, worst * 100))
        rows.append({"vol": vol, "cagr": r["cagr"], "mdd": r["mdd"],
                     "sharpe": r["sharpe"], "trades": r["trades"],
                     "oos": oos["cagr"], "worst_year": float(worst),
                     "yearly": {str(i): float(v) for i, v in y.items()}})

    print("\n==== 逐年 ====")
    yy = [i for i in range(2018, 2027)]
    print("%-10s" % "目标波动" + "".join("%6d" % i for i in yy))
    for row in rows:
        s = row["yearly"]
        print("%-10s" % ("%.0f%%" % (row["vol"] * 100)) + "".join(
            "%5.0f%%" % (s[str(i)] * 100) if str(i) in s else "     -" for i in yy))

    with open(os.path.join(BASE, "backtest_v23.json"), "w", encoding="utf-8") as f:
        json.dump({"pool": pool, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v23.json")


if __name__ == "__main__":
    main()
