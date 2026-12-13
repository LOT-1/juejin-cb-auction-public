# -*- coding: utf-8 -*-
"""第十八轮：给卫星换一套"选谁"的尺子。

之前所有实验都在调参数（窗口、持仓数、止损线），选标逻辑本身只有两种：
过去 12 周涨幅、涨幅除以波动。这次加两个不同族的因子：
  high52：离 52 周新高有多近（上方无套牢盘）
  mix52 ：52 周新高邻近度与动量各占一半（截面排序后混合）
如果它们只在某一段赢，就直接否掉。
"""
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
CORE_GOLD = (0.60, 0.25, 0.15)
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    core = blend_multi([px["SHSE.512890"].pct_change().fillna(0),
                        px["SHSE.511260"].pct_change().fillna(0),
                        px["SHSE.518880"].pct_change().fillna(0)], CORE_GOLD)

    print("==== 卫星选标逻辑（核心统一用 红利60/国债25/金15）====")
    print("%-22s %20s %20s" % ("选标逻辑", "纯卫星 全期", "纯卫星 样本外"))
    sats = {}
    for mode, name in (("momentum", "12周动量（现役）"),
                       ("high52", "52周新高邻近度"),
                       ("mix52", "动量+新高 各半"),
                       ("riskadj", "动量/波动")):
        r = run2(panel, pool, **dict(LIVE, rank_mode=mode))["_ret"]
        a, b = stats(r), stats(r.loc["2024-01-01":])
        sats[mode] = r
        print("%-22s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            name, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 装进账户（60/40 与 20/80）====")
    print("%-22s %-10s %18s %18s" % ("选标逻辑", "配比", "全期", "样本外"))
    for mode in sats:
        for cw in (0.6, 0.2):
            r = blend_multi([core, sats[mode]], (cw, 1 - cw))
            a, b = stats(r), stats(r.loc["2024-01-01":])
            print("%-22s %-10s %6.1f%%/%6.1f%%/%5.2f  %6.1f%%/%6.1f%%/%5.2f" % (
                mode, "%.0f/%.0f" % (cw * 100, (1 - cw) * 100),
                a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
                b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 逐年（60/40）====")
    yy = list(range(2019, 2027))
    print("%-12s" % "选标" + "".join("%6d" % i for i in yy))
    for mode in sats:
        r = blend_multi([core, sats[mode]], (0.6, 0.4))
        y = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
        print("%-12s" % mode + "".join("%5.0f%%" % (y[i] * 100) if i in y.index else "     -"
                                       for i in yy))


if __name__ == "__main__":
    main()
