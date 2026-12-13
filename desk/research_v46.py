# coding=utf-8
"""第四十六轮：把"动手的松紧"当成一个变量。

现役策略实盘上是这样的：一周内只要偏差还小于 3% 就不交易；本周已经对齐过，
周内再漂到 5% 才加做一次。也就是一个 3% 的死区 + 5% 的追加。回测一直是
"每周无条件对齐"，所以它系统性高估了换手、低估了净收益。

这一轮测：死区 0/2/3/4/5%、相关性上限 0.6/0.7/0.8、仓位分配（invvol/等权/名次）、
指数波段宽度 ±1.5/2/3%，以及上一轮唯一正面的"入场要 4 周为正"和"剔除沪深300"。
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


def ev(panel, syms, core, core_w=0.20, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=0.30, **kw))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    return dict(full=full, wins=wins,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"]),
                _ret=r["_ret"])


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    core = core_ret(panel)
    out = {}

    print("=== 一、死区（不交易的容忍度）===")
    for db in (0.0, 0.02, 0.03, 0.04, 0.05):
        e = ev(panel, BASE14, core, deadband=db)
        out["deadband%.2f" % db] = e
        print(rep("死区 %.0f%%" % (db * 100), e, e["sat"]))

    print("\n=== 二、相关性上限 ===")
    for mc in (0.60, 0.70, 0.80, 0.90):
        e = ev(panel, BASE14, core, max_corr=mc)
        out["maxcorr%.2f" % mc] = e
        print(rep("MAX_CORR %.2f" % mc, e, e["sat"]))

    print("\n=== 三、仓位分配 ===")
    for wm in ("invvol", "equal", "rank"):
        e = ev(panel, BASE14, core, weight_mode=wm)
        out["w_" + wm] = e
        print(rep("分配 " + wm, e, e["sat"]))

    print("\n=== 四、指数波段宽度 ===")
    for gb in (0.015, 0.02, 0.03):
        e = ev(panel, BASE14, core, graded_band=gb)
        out["band%.3f" % gb] = e
        print(rep("GRADED_BAND %.1f%%" % (gb * 100), e, e["sat"]))

    print("\n=== 五、组合（在死区 3%% 之上叠加）===")
    combos = [
        ("+入场4周", dict(deadband=0.03, entry_up=4)),
        ("+去300", dict(deadband=0.03), NO300),
        ("+入场4周+去300", dict(deadband=0.03, entry_up=4), NO300),
        ("+入场4周+等权", dict(deadband=0.03, entry_up=4, weight_mode="equal")),
    ]
    for label, kw, syms in [(c[0], c[1], c[2] if len(c) > 2 else BASE14) for c in combos]:
        e = ev(panel, syms, core, **kw)
        out[label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== 六、稳健盘（core_w=0.60, vol=0.22）===")
    for label, kw, syms in [("基线", {}, BASE14),
                            ("死区3%+入场4周", dict(deadband=0.03, entry_up=4), BASE14)]:
        e = ev(panel, syms, core, core_w=0.60, **dict(kw, target_vol=0.22))
        out["稳-" + label] = e
        print(rep("稳 " + label, e, e["sat"]))

    with open(os.path.join(BASE, "research_v46.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v46.json")


if __name__ == "__main__":
    main()
