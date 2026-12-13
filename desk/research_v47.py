# coding=utf-8
"""第四十七轮：把上一轮的两个真信号定稿，再分别给两个盘定"核心多重"。

上一轮筛出两件事：入场要求近 4 周为正（−1.2pp 回撤、少 80 次调仓）、
卫星池剔除沪深300（−1.2pp 回撤）。等权分配也比波动率倒数略好且换手更低。
这一轮把三件事叠起来，再回答"核心腿该占多少"这个账户级问题。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
from research_v44 import core_ret, BASE14, rep, windows

RISK = "SHSE.512890"
BOND = "SHSE.511260"
GOLD = "SHSE.518880"
NO300 = [s for s in BASE14 if s != "SHSE.510300"]

WIN = dict(deadband=0.03, entry_up=4, weight_mode="equal")


def ev(panel, syms, core, core_w, vol, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=vol, **kw))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    return dict(full=full, wins=wins,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"]),
                _ret=acct)


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    core_std = core_ret(panel)
    out = {}

    print("=== 一、卫星信号定稿对比（01 口径 core_w=0.20 / vol=0.30）===")
    cases = [
        ("现行基线", {}, BASE14),
        ("+入场4周", dict(entry_up=4), BASE14),
        ("+入场4周+去300", dict(entry_up=4), NO300),
        ("三合一(含等权)", dict(WIN), NO300),
        ("三合一+持3只", dict(WIN, top_n=3), NO300),
    ]
    for label, kw, syms in cases:
        e = ev(panel, syms, core_std, 0.20, 0.30, **kw)
        out["01-" + label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== 二、01 进攻盘：核心占比 × 波动预算（三合一信号）===")
    for cw in (0.10, 0.20, 0.30):
        for vol in (0.30, 0.34):
            e = ev(panel, NO300, core_std, cw, vol, **WIN)
            out["01-cw%.2f-v%.2f" % (cw, vol)] = e
            print(rep("cw %.0f%% vol %.2f" % (cw * 100, vol), e, e["sat"]))

    print("\n=== 三、02 稳健盘：核心成分 × 核心占比（vol=0.22）===")
    cores = [
        ("现行 60/25/15", core_std),
        ("100%红利+200闸", core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)),
        ("红利200闸 60/25/15", core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=200)),
        ("50/35/15", core_ret(panel, parts=(0.50, 0.35, 0.15))),
    ]
    for label, c in cores:
        s = stats(c)
        for cw in (0.50, 0.60, 0.70):
            e = ev(panel, NO300, c, cw, 0.22, **WIN)
            out["02-%s-cw%.2f" % (label, cw)] = e
            print(rep("%s cw%.0f%%" % (label, cw * 100), e, e["sat"]) +
                  "  核心 %.1f%%/%5.1f%%/%.2f" % (s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    with open(os.path.join(BASE, "research_v47.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v47.json")


if __name__ == "__main__":
    main()
