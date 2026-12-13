# coding=utf-8
"""第五十八轮：止损的"事后"部分——移动止损、冷静期、短长动量配比、广度压仓。

第五十七轮证明中期窗口 12 周是唯一峰、崩溃保护与档位死区都是死轴。剩下的空白在
"止损之后怎么办"：现役只在跌破 40 日线当天清仓，第二天只要周信号还指向它，
下一个调仓日就能原价接回来——2022 年那种反复破位的年份，这是纯亏手续费。
本轮加三个引擎开关（默认关，不影响现役口径）：

1. trail_pct：从入场后的最高收盘价回撤 X% 就走，不等 40 日线。
2. stop_lock：被止损（均线或移动止损）之后 N 个交易日不许接回，那份先放国债。
3. mom_mix：score 里短周期动量的权重（现役 0.4）。
4. breadth_weight：候选池站上 60 日线的比例越低，仓位再压一层（引擎早已支持，一直没验）。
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

    arms = [("基线（现役 v52）", {})]
    for tp in (0.08, 0.10, 0.12, 0.15):
        arms.append(("trail=%.0f%%" % (tp * 100), dict(trail_pct=tp)))
    for lk in (5, 10, 20, 40):
        arms.append(("lock=%d日" % lk, dict(stop_lock=lk)))
    for mm in (0.25, 0.35, 0.50):
        arms.append(("mom_mix=%.2f" % mm, dict(mom_mix=mm)))
    for bw in (0.20, 0.35):
        arms.append(("breadth_w=%.2f" % bw, dict(breadth_weight=bw, breadth_lo=0.25, breadth_hi=0.55)))

    out = {}
    for nm, over in arms:
        print("\n=== %s ===" % nm)
        for tag, core, cw, prof in (("01", c01, 0.20, "01进攻"), ("02", c02, 0.60, "02稳健")):
            s, t = run(panel, core, cw, prof, **over)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)

    with open(os.path.join(BASE, "research_v58.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v58.json")


if __name__ == "__main__":
    main()
