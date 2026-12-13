# coding=utf-8
"""第五十七轮：三条从没动过的轴——中期动量窗口、动量崩溃保护、仓位档位死区。

前面五十多轮把"选谁、拿几个、止损线、过热线、相关性闸、核心配比"都扫过一遍，
剩下的空白集中在三处：

1. mom_weeks（中期动量窗口，现役 12 周）。score=0.4*r4w+0.6*r12w。
   12 周这个数是行业惯例，不是在本池子上验出来的。6/8/10/16/20 都试。
2. crash_deep（动量崩溃保护）。指数从 60 日高点跌超 X% 之后的 20 日内，
   仓位系数再乘 crash_mult。现役没开这条（None）。
   动量最怕"急跌转反弹"那一段——信号刚把你甩下车，反弹又不带你。
3. graded_step（仓位档位死区）。连续仓位下，目标变动不到一档就不动，
   省掉来回摩擦。现役 0（不开）。

判断标准与前面一致：年化 ≥ +0.8 个点、两盘同向、回撤不变差才考虑采纳。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S


def run(panel, core, cw, profile, **over):
    kw = S.sat_params(profile)
    kw.update(over)
    r = bt.run2(panel, list(S.UNIVERSE), **kw)
    acct = blend_multi([core, r["_ret"]], [cw, 1.0 - cw], COST)
    s = stats(acct)
    return s, r["trades"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-40s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    c01 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    c02 = S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)

    arms = []
    for mw in (6, 8, 10, 12, 16, 20):
        arms.append(("mom_weeks=%d" % mw, dict(mom_weeks=mw)))
    for cd in (0.12, 0.15, 0.20):
        arms.append(("crash_deep=%.2f/mult0.5" % cd, dict(crash_deep=cd, crash_win=20, crash_mult=0.5)))
    arms.append(("crash_deep=0.15/mult0.3", dict(crash_deep=0.15, crash_win=20, crash_mult=0.3)))
    arms.append(("crash_deep=0.15/win10", dict(crash_deep=0.15, crash_win=10, crash_mult=0.5)))
    for gs in (0.01, 0.02, 0.03):
        arms.append(("graded_step=%.2f" % gs, dict(graded_step=gs)))
    arms.append(("heat_cut=0.30", dict(heat_cut=0.30)))
    arms.append(("heat_cut=0.70", dict(heat_cut=0.70)))

    out = {}
    for nm, over in arms:
        print("\n=== %s ===" % nm)
        for tag, core, cw, prof in (("01", c01, 0.20, "01进攻"), ("02", c02, 0.60, "02稳健")):
            s, t = run(panel, core, cw, prof, **over)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)

    with open(os.path.join(BASE, "research_v57.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v57.json")


if __name__ == "__main__":
    main()
