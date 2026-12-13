# coding=utf-8
"""第四十五轮：换信号，不调参。

前三轮把仓位那一层扫完了：波动预算 30% 已在平台期（34% 只多 0.2pp 年化、
多 0.8pp 回撤），核心成分六种配法都在 18.4~18.6%，持仓数 1/3 都更差。
所以收益的天花板不在"钱怎么分"，只能从"买什么、什么时候买"里找。

这一轮测五个从未上过场的信号改动：
  A 双周期分位（近一月 / 近一季各占一半，先排序再加权）
  B 12-1 动量（跳过最近 4 周，学术口径）
  C 入场要近 2 周为正（不买刚拐头的）
  D 月度调仓（信号不变，动手次数降到 1/4）
  E 池内剔除与核心重叠的红利 ETF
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


def ev(panel, syms, core, core_w, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=0.30, **kw))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    sat = dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"])
    return dict(full=full, wins=wins, sat=sat)


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    core = core_ret(panel)
    out = {}

    print("=== A/B/C 信号变体（卫星 30%%，01 口径 core_w=0.20）===")
    cases = [
        ("基线（r20/r60 原始加权）", {}),
        ("A 双周期分位", dict(rank_mode="dual")),
        ("B 12-1 动量", dict(rank_mode="skip1m")),
        ("C 入场要 2 周为正", dict(entry_up=2)),
        ("C+ 入场要 4 周为正", dict(entry_up=4)),
        ("D 月度调仓", dict(rebal="monthly")),
        ("A+B 双周期分位 + 12-1", dict(rank_mode="dual", mom_weeks=12)),
    ]
    for label, kw in cases:
        e = ev(panel, BASE14, core, 0.20, **kw)
        out[label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== E 池内剔除重叠/宽基 ===")
    drop_cases = [
        ("剔除红利510880", [s for s in BASE14 if s != "SHSE.510880"]),
        ("剔除沪深300", [s for s in BASE14 if s != "SHSE.510300"]),
        ("剔除300+500", [s for s in BASE14 if s not in ("SHSE.510300", "SHSE.510500")]),
        ("只留行业+海外(去宽基)", [s for s in BASE14
                                if s not in ("SHSE.510300", "SHSE.510500", "SHSE.512100",
                                             "SZSE.159915", "SHSE.588000", "SHSE.510880")]),
    ]
    for label, syms in drop_cases:
        e = ev(panel, syms, core, 0.20)
        out[label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== F 组合：最好的信号 + 剔除 ===")
    combos = [
        ("dual + 去红利", dict(rank_mode="dual"),
         [s for s in BASE14 if s != "SHSE.510880"]),
        ("dual + 去300/500", dict(rank_mode="dual"),
         [s for s in BASE14 if s not in ("SHSE.510300", "SHSE.510500")]),
    ]
    for label, kw, syms in combos:
        e = ev(panel, syms, core, 0.20, **kw)
        out[label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== G 稳健盘复核（最好的两个）===")
    for label, kw, syms in [("基线", {}, BASE14),
                            ("dual", dict(rank_mode="dual"), BASE14)]:
        e = ev(panel, syms, core, 0.60, **kw)
        out["稳-" + label] = e
        print(rep("稳 " + label, e, e["sat"]))

    with open(os.path.join(BASE, "research_v45.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v45.json")


if __name__ == "__main__":
    main()
