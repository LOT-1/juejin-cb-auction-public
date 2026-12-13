# coding=utf-8
"""第五十轮：最后两个账户的"核心多重"定死。

01 进攻盘已经定在"三腿核心 + 剔 300/880 卫星 + 入场 4 周确认"（19.3%/−16.4%）。
02 稳健盘定在"红利 200 日闸核心 + 同款卫星"（16.9%/−8.6%）。
这一轮只回答两个边界问题：核心占比再往上/往下走，收益和回撤怎么换；
以及 02 的红利闸核心要不要带一小块黄金。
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
POOL = [s for s in BASE14 if s not in ("SHSE.510300", "SHSE.510880")]
WIN = dict(deadband=0.03, entry_up=4)


def ev(panel, core, core_w, vol, **kw):
    r = run2(panel, POOL, **dict(LIVE, target_vol=vol, **kw))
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
    c3 = core_ret(panel)
    cred = core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)
    cred_gold = core_ret(panel, parts=(0.85, 0.0, 0.15), risk_ma=200)
    out = {}

    print("=== 01 进攻盘 核心占比（三腿核心，vol 30%）===")
    for cw in (0.10, 0.15, 0.20, 0.25, 0.30):
        e = ev(panel, c3, cw, 0.30)
        out["01-cw%.2f" % cw] = e
        print(rep("cw %.0f%%" % (cw * 100), e, e["sat"]))

    print("\n=== 02 稳健盘 核心占比（红利200闸，vol 22%）===")
    for cw in (0.50, 0.60, 0.70, 0.80):
        e = ev(panel, cred, cw, 0.22)
        out["02-cw%.2f" % cw] = e
        print(rep("cw %.0f%%" % (cw * 100), e, e["sat"]))

    print("\n=== 02 红利闸 + 15% 黄金（两道闸各管一条腿）===")
    for cw in (0.60, 0.70):
        e = ev(panel, cred_gold, cw, 0.22)
        out["02g-cw%.2f" % cw] = e
        print(rep("红利85/金15 cw %.0f%%" % (cw * 100), e, e["sat"]))

    print("\n=== 三盘合一：01（cw20三腿）+ 02（cw60红利闸）与 70/30 ===")
    e1 = out["01-cw0.20"]["_ret"]
    e2 = out["02-cw0.60"]["_ret"]
    mix = blend_multi([e1, e2], [0.50, 0.50], COST)
    s = stats(mix)
    print("  50/50  %5.1f%% / %6.1f%% / %.2f / %.2f" % (
        s["cagr"] * 100, s["mdd"] * 100, s["sharpe"],
        s["cagr"] / abs(s["mdd"])))
    mix2 = blend_multi([e1, e2], [0.70, 0.30], COST)
    s2 = stats(mix2)
    print("  70/30  %5.1f%% / %6.1f%% / %.2f / %.2f" % (
        s2["cagr"] * 100, s2["mdd"] * 100, s2["sharpe"],
        s2["cagr"] / abs(s2["mdd"])))

    with open(os.path.join(BASE, "research_v50.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v50.json")


if __name__ == "__main__":
    main()
