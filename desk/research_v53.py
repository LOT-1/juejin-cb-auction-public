# coding=utf-8
"""第五十三轮：把"成本翻倍还行不行、晚一天执行会怎样"在全开口径上重测一遍。

之前 v49 的 13.6%/15.2% 是旧口径（三个模块全关）的数，写进实盘单会误导人。
这轮只测 01、02 两个现役档，各四个场景：基准、成本 ×2、成本 ×3、执行滞后一天。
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
from research_v44 import rep
import strategy_v51 as S


def ev(panel, core, core_w, profile, **kw):
    p = S.sat_params(profile)
    p.update(kw)
    sat_cost = p.pop("cost", COST)
    r = run2(panel, list(S.UNIVERSE), cost=sat_cost, **p)
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], sat_cost)
    return dict(full=stats(acct), wins=[], sat=dict(cagr=r["cagr"], mdd=r["mdd"],
                                                    sharpe=r["sharpe"], trades=r["trades"]))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    c01 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    c02 = S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)
    out = {}

    for tag, core, cw, prof in (("01", c01, 0.20, "01进攻"), ("02", c02, 0.60, "02稳健")):
        print("=== %s ===" % tag)
        for name, kw in (("基准", {}),
                         ("成本 ×2", dict(cost=COST * 2)),
                         ("成本 ×3", dict(cost=COST * 3)),
                         ("滞后一天", dict(lag=2))):
            e = ev(panel, core, cw, prof, **kw)
            out["%s-%s" % (tag, name)] = e
            print(rep(name, e, e["sat"]))

    with open(os.path.join(BASE, "research_v53.json"), "w", encoding="utf-8") as f:
        json.dump({k: dict(full=v["full"], sat=v["sat"]) for k, v in out.items()},
                  f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v53.json")


if __name__ == "__main__":
    main()
