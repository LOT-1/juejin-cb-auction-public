# coding=utf-8
"""第十二轮：两亿的盘，回测里那些"买到了"到底算不算数。

v11 的年化 16.1% 是在"想买多少就有多少"的假设下算出来的。2.01 亿的
账户按 40% 单只仓位下注就是 8000 万，而池子里最小的 ETF 一天只成交
1.02 亿（515030）——这不是策略问题，是容量问题。

这一轮只问三件事：
  1 把容量不足的标的剔出池子，v11 还站得住吗
  2 交易成本从 0.12% 抬到 0.24%/0.36%（模拟大单冲击），还剩多少
  3 两亿的盘该用几只持仓、要不要降目标波动

口径完全沿用 v11：52 周线、±2% 连续仓位、单只上限 85%、40 日线止损、
相关性闸门 0.80。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80)

# 2.01 亿本金、单只 40% = 8000 万，占各标的 20 日均成交额的比例
ADV = {"SHSE.515030": 1.02, "SZSE.159920": 2.58, "SHSE.512010": 3.09,
       "SHSE.513100": 3.75, "SHSE.512690": 4.83, "SHSE.510880": 5.17,
       "SHSE.512890": 9.10, "SHSE.512480": 12.15, "SHSE.512880": 12.15,
       "SHSE.513050": 24.18, "SHSE.511260": 37.48, "SHSE.518880": 43.42,
       "SHSE.510500": 52.25, "SHSE.512100": 66.27, "SHSE.510300": 76.82,
       "SHSE.588000": 111.65, "SZSE.159915": 135.12}


def case(**kw):
    d = dict(LIVE)
    d.update(kw)
    return d


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    thin = [s for s in core if ADV.get(s, 99) < 8.0 * 0.5]   # 8000 万 > 日额一半
    lean = [s for s in core if s not in thin]

    print("容量不足（2 亿盘 40%% 仓位 > 其日额一半）：%s" % ", ".join(thin))
    print("精简后池子：%d 只\n" % len(lean))

    cases = [
        ("v11 全池(15只)", core, dict()),
        ("v11 剔除容量不足", lean, dict()),
        ("同前 + 成本 2 倍", lean, dict(cost=0.0024)),
        ("同前 + 成本 3 倍", lean, dict(cost=0.0036)),
        ("同前 + 持3只", lean, dict(top_n=3)),
        ("同前 + 目标波动18%", lean, dict(target_vol=0.18)),
    ]

    print("%-22s %8s %8s %7s %6s %10s" % ("方案", "年化", "回撤", "夏普", "笔数", "2021-24"))
    print("-" * 66)
    rows = []
    for label, pool, kw in cases:
        r = run2(panel, pool, **case(**kw))
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        # 样本外：2023-12-29 之后
        oos = run2(panel.loc["2023-12-29":], pool, **case(**kw))
        print("%-22s %6.1f%% %7.1f%% %6.2f %6d %9.1f%%   样本外 %.1f%%" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"],
            (mid - 1) * 100, oos["cagr"] * 100))
        rows.append({"label": label,
                     "cagr": r["cagr"], "mdd": r["mdd"], "sharpe": r["sharpe"],
                     "trades": r["trades"], "oos": oos["cagr"],
                     "yearly": {str(i): float(v) for i, v in y.items()}})

    print("\n==== 逐年（与 v11 对照）====")
    yy = [i for i in range(2018, 2027)]
    print("%-22s" % "方案" + "".join("%6d" % i for i in yy))
    for row in rows:
        s = row["yearly"]
        print("%-22s" % row["label"] + "".join(
            "%5.0f%%" % (s[str(i)] * 100) if str(i) in s else "     -" for i in yy))

    with open(os.path.join(BASE, "backtest_v22.json"), "w", encoding="utf-8") as f:
        json.dump({"thin": thin, "lean": lean, "rows": rows}, f,
                  ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v22.json")


if __name__ == "__main__":
    main()
