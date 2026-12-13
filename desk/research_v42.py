# coding=utf-8
"""第 42 号研究：核心腿里那 15% 黄金，该不该上趋势闸。

背景不是观点，是账：黄金 60 日跌 18.4%、跌破 52 周线 19.5%，
而核心腿还按固定 15% 拿着它。之前（v34）用"60 日均线全有全无"试过一次，
结论是全期回撤变差、日频切换 48 次像过拟合。但那次有两个毛病：
  1) 只测了一种闸（60 日），没测 120/200 日；
  2) 只看了全期回撤，没看"错的那几年"和样本外。

这次把闸做成"黄金腿的收益换成国债收益"，其余权重一律不动，
所以任何差异都只来自这一条规则，不会和权重调参混在一起。
切换成本按翻闸次数 × 单边 0.12% × 15% 计提。

顺带测第二件事：把 515030 从 14 只卫星池里剔掉会怎样。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel                            # noqa: E402
from backtest_v10 import run2                                 # noqa: E402
from backtest_v37 import (UNIVERSE, RISK, BOND, GOLD,         # noqa: E402
                          account, stats)

COST = 0.0012
PARTS = (0.60, 0.25, 0.15)
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80, target_vol=0.30,
            heat_look=20, heat_thr=0.25, heat_cut=0.5)


def gate_series(panel, win):
    """收盘 > N 日均线 则为 1，否则 0。用当日已知信息，不含未来。"""
    ma = panel[GOLD].rolling(win).mean()
    return (panel[GOLD] > ma).astype(float)


def core_gated(panel, gate=None):
    r_risk = panel[RISK].pct_change()
    r_bond = panel[BOND].pct_change()
    r_gold = panel[GOLD].pct_change()
    if gate is None:
        sleeve = r_gold
        cost = 0.0
    else:
        sleeve = r_gold.where(gate > 0.5, r_bond)
        flips = int((gate.diff().abs() > 0.5).sum())
        cost = flips * COST * PARTS[2]
    ret = (PARTS[0] * r_risk + PARTS[1] * r_bond + PARTS[2] * sleeve).dropna()
    return ret - cost / len(ret)      # 把一次性成本摊到每天，简化处理


def show(tag, a, split=pd.Timestamp("2023-01-01")):
    st = stats(a)
    pre = stats(a[a.index < split])
    post = stats(a[a.index >= split])
    yr = a.groupby(a.index.year).apply(lambda x: (1 + x).prod() - 1)
    print("%-26s %6.2f%% %7.2f%% %5.2f | 前 %5.2f%% | 后 %5.2f%% | 最差年 %+5.1f%%(%s)" % (
        tag, st["cagr"] * 100, st["mdd"] * 100, st["sharpe"],
        pre["cagr"] * 100, post["cagr"] * 100,
        yr.min() * 100, yr.idxmin()))


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    sat = run2(panel, UNIVERSE, **LIVE)["_ret"].dropna()

    print("【黄金腿：无闸 vs 趋势闸】账户口径 **ST（core_w=0.20）")
    print("-" * 108)
    base = core_gated(panel, None)
    show("无闸（现状 15% 常持）", account(base, sat, 0.20).dropna())

    for win in (60, 120, 200, 250):
        g = gate_series(panel, win)
        a = account(core_gated(panel, g), sat, 0.20).dropna()
        on = float(g.iloc[-1])
        show("闸 %3d 日线（今日 %s）" % (win, "开" if on else "关"), a)

    print("\n【黄金腿权重本身该多大】无闸，0/5/10/15%%，余下给国债")
    print("-" * 108)
    for wg in (0.0, 0.05, 0.10, 0.15):
        r = ((0.60 * panel[RISK].pct_change()
              + (0.25 + (0.15 - wg)) * panel[BOND].pct_change()
              + wg * panel[GOLD].pct_change()).dropna())
        show("黄金 %.0f%%" % (wg * 100), account(r, sat, 0.20).dropna())

    print("\n【卫星池：剔掉 515030 之后】")
    print("-" * 108)
    alt = [s for s in UNIVERSE if s != "SHSE.515030"]
    sat2 = run2(panel, alt, **LIVE)["_ret"].dropna()
    show("14 只（现状）", account(base, sat, 0.20).dropna())
    show("13 只（无 515030）", account(base, sat2, 0.20).dropna())

    print("\n【黄金腿分年表现（无闸 vs 200 日闸）】")
    g200 = gate_series(panel, 200)
    a0 = account(base, sat, 0.20).dropna()
    a1 = account(core_gated(panel, g200), sat, 0.20).dropna()
    y0 = a0.groupby(a0.index.year).apply(lambda x: (1 + x).prod() - 1)
    y1 = a1.groupby(a1.index.year).apply(lambda x: (1 + x).prod() - 1)
    tab = pd.DataFrame({"无闸": y0, "200日闸": y1})
    tab.index = [str(i) for i in tab.index]
    print((tab * 100).round(1).to_string())

    print("\n【黄金腿自己的逐年收益，与 200 日闸的开合】")
    rg = panel[GOLD].pct_change()
    on = g200.reindex(rg.index).fillna(0)
    for y in range(2019, 2027):
        gy = rg[rg.index.year == y]
        oy = on[on.index.year == y]
        print("  %d  黄金 %+6.1f%%  在趋势内天数占比 %3.0f%%" % (
            y, ((1 + gy).prod() - 1) * 100, oy.mean() * 100))

    with open(os.path.join(BASE, "research_v42.json"), "w", encoding="utf-8") as f:
        json.dump({"tested": ["gate60", "gate120", "gate200", "gate250",
                              "w0", "w5", "w10", "w15", "drop515030"]},
                  f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
