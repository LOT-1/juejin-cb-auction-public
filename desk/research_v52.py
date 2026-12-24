# coding=utf-8
"""第五十二轮：用"和 main.py 完全一致"的口径，把前面拍板的三件事再验一遍。

第五十一轮发现一个必须修的问题：v44~v50 的评估函数用的是 backtest_v26 的 LIVE，
里面没有过热兑现、没有入场确认、也没有 5% 死区——而这三样在现役 main.py 里都是开着的。
也就是说，前面那些"19.3%"是关掉三个模块算出来的，与账户实际行为不符。

相对结论（谁比谁好）不受影响，因为每一臂都缺同样的模块；但绝对水平和几个"贴得很近"的判断
（核心占比、02 的核心成分）必须用全开口径重算。这轮就是重算。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
from research_v44 import rep, windows
import strategy_v51 as S


def ev(panel, core, core_w, profile):
    r = run2(panel, list(S.UNIVERSE), **S.sat_params(profile))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] * 100 if len(s) > 40 else None)
    return dict(full=full, wins=wins,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"],
                         trades=r["trades"]))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]).loc[:S.RESEARCH_END]
    c3 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    out = {}

    print("=== A. 01 进攻：核心占比（三腿核心，全开口径）===")
    for cw in (0.10, 0.15, 0.20, 0.25, 0.30):
        e = ev(panel, c3, cw, "01进攻")
        out["01-cw%.2f" % cw] = e
        print(rep("cw %.0f%%" % (cw * 100), e, e["sat"]))

    print("\n=== B. 01 进攻：核心成分（占 20%）===")
    for nm, parts, rma in (
            ("三腿 60/25/15 无闸", (0.60, 0.25, 0.15), 0),
            ("三腿 60/25/15 红利200闸", (0.60, 0.25, 0.15), 200),
            ("纯红利无闸", (1.00, 0.00, 0.00), 0),
            ("红利70/债30", (0.70, 0.30, 0.00), 0),
            ("红利60/债15/金25", (0.60, 0.15, 0.25), 0),
    ):
        c = S.core_ret(panel, parts=parts, risk_ma=rma, gold_ma=S.GOLD_GATE_MA)
        e = ev(panel, c, 0.20, "01进攻")
        out["01-core-" + nm] = e
        print(rep(nm, e, e["sat"]))

    print("\n=== C. 02 稳健：核心占比（红利85/金15，红利200闸）===")
    c2 = S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)
    for cw in (0.50, 0.60, 0.70, 0.80):
        e = ev(panel, c2, cw, "02稳健")
        out["02-cw%.2f" % cw] = e
        print(rep("cw %.0f%%" % (cw * 100), e, e["sat"]))

    print("\n=== D. 02 稳健：核心成分（占 60%）===")
    for nm, parts, rma in (
            ("红利85/金15 双闸", (0.85, 0.00, 0.15), 200),
            ("纯红利200闸", (1.00, 0.00, 0.00), 200),
            ("红利70/金15/债15", (0.70, 0.00, 0.15), 200),
            ("红利85/金15 无闸", (0.85, 0.00, 0.15), 0),
    ):
        c = S.core_ret(panel, parts=parts, risk_ma=rma, gold_ma=S.GOLD_GATE_MA)
        e = ev(panel, c, 0.60, "02稳健")
        out["02-core-" + nm] = e
        print(rep(nm, e, e["sat"]))

    with open(os.path.join(BASE, "research_v52.json"), "w", encoding="utf-8") as f:
        json.dump({k: dict(full=v["full"], wins=v["wins"], sat=v["sat"]) for k, v in out.items()},
                  f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v52.json")


if __name__ == "__main__":
    main()
