# -*- coding: utf-8 -*-
"""第十七轮：把"掺金的核心"代进去，重新定两个账户的配比。

上一轮测出来：核心从 红利70/国债30 换成 红利60/国债25/金15，
全期 10.3%/-12.0%/0.89 → 11.1%/-10.3%/1.05，样本外 9.7/-9.6/0.92 → 11.3/-10.2/1.09。
这一轮把新核心代进有效前沿，给两个账户各挑一个点。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE, COST

BASE = os.path.dirname(os.path.abspath(__file__))
CORE_GOLD = (0.60, 0.25, 0.15)      # 红利 / 国债 / 黄金


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s, _ in POOL[:15] if s in panel.columns]

    sat = run2(panel, pool, **dict(LIVE))["_ret"]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    core = blend_multi([px["SHSE.512890"].pct_change().fillna(0),
                        px["SHSE.511260"].pct_change().fillna(0),
                        px["SHSE.518880"].pct_change().fillna(0)], CORE_GOLD)

    print("==== 新核心（红利60/国债25/金15）的有效前沿 ====")
    print("%-12s %20s %20s" % ("核心/卫星", "全期 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    rows = []
    for cw in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        r = blend_multi([core, sat], (cw, 1 - cw))
        a, b = stats(r), stats(r.loc["2024-01-01":])
        print("%-12s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            "%.0f/%.0f" % (cw * 100, (1 - cw) * 100),
            a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
        rows.append(dict(core=cw, all=a, oos=b))

    # 选定两档，看逐年
    for label, cw in (("**ST  30/70", 0.3), ("***ST 60/40", 0.6)):
        r = blend_multi([core, sat], (cw, 1 - cw))
        y = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
        print("\n%s 逐年：" % label)
        print("  " + "  ".join("%d:%.0f%%" % (i, v * 100) for i, v in y.items()))
        # 最差单月 / 最长水下
        nav = (1 + r).cumprod()
        dd = nav / nav.cummax() - 1
        print("  最差单月 %.1f%%，最长水下 %d 个月" % (
            (r.groupby([r.index.year, r.index.month]).apply(lambda x: (1 + x).prod() - 1)).min() * 100,
            _longest_underwater(dd)))

    with open(os.path.join(BASE, "backtest_v27.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v27.json")


def _longest_underwater(dd):
    longest = cur = 0
    for v in dd.values:
        cur = cur + 1 if v < -1e-9 else 0
        longest = max(longest, cur)
    return longest // 21


if __name__ == "__main__":
    main()
