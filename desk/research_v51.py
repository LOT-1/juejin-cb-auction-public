# coding=utf-8
"""第五十一轮：把还在"惯例值"上的参数逐个敲一遍，确认 40 日线与 25% 过热线不是随手定的。

前面四十多轮把池子、核心、仓位都定了，剩下几个数字一直沿用的是上一版的经验值：
止损看 40 日线、过热线 25%、兑现一半。这轮只做这三件事，参数一变就按账户口径重算，
不成立就不改——改一个没有证据的参数，等于把回测当装饰。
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
from research_v44 import BASE14, rep, windows
import strategy_v51 as S


def core_ret(panel, parts, risk_ma):
    return S.core_ret(panel, parts=parts, risk_ma=risk_ma, gold_ma=S.GOLD_GATE_MA)


def ev(panel, core, core_w, **kw):
    p = dict(S.sat_params("01进攻" if core_w <= 0.25 else "02稳健"))
    p.update(kw)
    r = run2(panel, list(S.UNIVERSE), **p)
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(round(stats(s)["cagr"] * 100, 1) if len(s) > 40 else None)
    return dict(full=full, wins=wins,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"],
                         trades=r["trades"]))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    c01 = core_ret(panel, (0.60, 0.25, 0.15), 0)
    c02 = core_ret(panel, (0.85, 0.00, 0.15), 200)
    out = {}

    print("=== A. 止损线 40 日是不是最优（01 进攻口径，核心 20%）===")
    for ma in (20, 30, 40, 50, 60, 0):
        e = ev(panel, c01, 0.20, stop_ma=ma or None)
        out["01-stop%s" % ma] = e
        print(rep("停止损 %s 日" % (ma or "无"), e, e["sat"]))

    print("\n=== B. 止损线在 02 稳健口径上重复一遍（核心 60%）===")
    for ma in (20, 30, 40, 50, 0):
        e = ev(panel, c02, 0.60, stop_ma=ma or None)
        out["02-stop%s" % ma] = e
        print(rep("停止损 %s 日" % (ma or "无"), e, e["sat"]))

    print("\n=== C. 过热线 20%/25%/30%，兑现 50%/100%（01 口径）===")
    for thr in (0.20, 0.25, 0.30):
        for cut in (0.5, 1.0):
            e = ev(panel, c01, 0.20, heat_thr=thr, heat_cut=cut)
            out["01-heat%.2f-%.1f" % (thr, cut)] = e
            print(rep("过热 %.0f%% 兑现 %.0f%%" % (thr * 100, cut * 100), e, e["sat"]))

    print("\n=== D. 过热参数在 02 口径（核心 60%）===")
    for thr in (0.20, 0.25, 0.30):
        e = ev(panel, c02, 0.60, heat_thr=thr, heat_cut=0.5)
        out["02-heat%.2f" % thr] = e
        print(rep("过热 %.0f%%" % (thr * 100), e, e["sat"]))

    print("\n=== E. 相关性闸 0.80 与 0.85/0.75 夹逼 ===")
    for mc in (0.75, 0.80, 0.85):
        e = ev(panel, c01, 0.20, max_corr=mc)
        out["01-corr%.2f" % mc] = e
        print(rep("相关性 <%.2f" % mc, e, e["sat"]))

    with open(os.path.join(BASE, "research_v51.json"), "w", encoding="utf-8") as f:
        json.dump({k: dict(full=v["full"], wins=v["wins"], sat=v["sat"]) for k, v in out.items()},
                  f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v51.json")


if __name__ == "__main__":
    main()
