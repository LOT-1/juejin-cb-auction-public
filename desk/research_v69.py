# coding=utf-8
"""第六十九轮：把"全策略"推到 2013 年——核心腿用同因子老基金代理。

卫星引擎已经证到 2013（含 2015 股灾）。但两个盘真正跑的是"核心 + 卫星"，
核心的红利低波 512890 是 2019 年才有的，往前只能用同因子的红利 ETF 510880 代理，
债券用 511010（2013 年起），黄金 518880（2013 年起）。这不算严格同一策略，
但足以回答一个问题：**2013-2018 这五年，这套"核心打底 + 卫星轮动"的组合
是不是也能活下来、赚到钱。**
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd

import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S

CACHE = os.path.join(BASE, "data_long")
TOKEN = "REDACTED_EMGM_TOKEN"


def get(sym):
    p = os.path.join(CACHE, sym.replace(".", "_") + ".csv")
    if os.path.exists(p):
        d = pd.read_csv(p, parse_dates=["eob"]).set_index("eob")
        return d["close"]
    import gm.api as g
    g.set_token(TOKEN)
    d = g.history(sym, frequency="1d", start_time="2012-01-01",
                  end_time="2026-12-05", adjust=g.ADJUST_PREV, df=True)
    d = d[["eob", "close"]].copy()
    d["eob"] = pd.to_datetime(d["eob"]).dt.tz_localize(None).dt.normalize()
    d = d.set_index("eob").sort_index()
    d["close"] = pd.to_numeric(d["close"], errors="coerce")
    d.to_csv(p)
    return d["close"]


def core_proxy(panel, parts, risk_ma=0, gold_ma=60, risk="SHSE.510880", bond="SHSE.511010"):
    r_risk = panel[risk].pct_change()
    r_bond = panel[bond].pct_change()
    r_gold = panel[S.GOLD].pct_change()
    flips, switched = 0, 0.0
    if risk_ma:
        on = (panel[risk] > panel[risk].rolling(risk_ma).mean()).astype(float)
        flips += int((on.diff().abs() > 0.5).sum())
        switched += parts[0]
        r_risk = r_risk.where(on > 0.5, r_bond)
    if parts[2] > 0:
        g = (panel[S.GOLD] > panel[S.GOLD].rolling(gold_ma).mean()).astype(float)
        flips += int((g.diff().abs() > 0.5).sum())
        switched += parts[2]
        r_gold = r_gold.where(g > 0.5, r_bond)
    ret = parts[0] * r_risk + parts[1] * r_bond + parts[2] * r_gold
    ret = ret.dropna()
    return ret - (flips * COST * switched) / len(ret)


def main():
    frames = {}
    for s in set(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD, "SHSE.510880", "SHSE.511010"]):
        try:
            frames[s] = get(s)
        except Exception as e:
            print("ERR", s, e)
    panel = pd.DataFrame(frames).sort_index().loc["2012-06-01":]

    out = {}
    for tag, parts, rma, cw, prof in (("01", (0.60, 0.25, 0.15), 0, 0.20, "01进攻"),
                                      ("02", (0.85, 0.00, 0.15), 200, 0.60, "02稳健")):
        core = core_proxy(panel, parts, risk_ma=(0 if not rma else 200))
        r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params(prof))
        acct = blend_multi([core, r["_ret"]], [cw, 1 - cw], COST)
        s = stats(acct)
        c = s["cagr"] / abs(s["mdd"])
        print("%s 2013-2026（核心代理） 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f"
              % (tag, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], c))
        out[tag] = dict(full=s)
        y = acct.groupby(acct.index.year).apply(lambda x: (1 + x).prod() - 1)
        print("   逐年:", " ".join("%d:%+.1f%%" % (i, y[i] * 100) for i in y.index))

        sl = panel.loc[:"2018-05-31"]
        core2 = core_proxy(sl, parts, risk_ma=(0 if not rma else 200))
        r2 = bt.run2(sl, list(S.UNIVERSE), **S.sat_params(prof))
        s2 = stats(blend_multi([core2, r2["_ret"]], [cw, 1 - cw], COST))
        print("%s 2013-2018 单独      年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f"
              % (tag, s2["cagr"] * 100, s2["mdd"] * 100, s2["sharpe"]))
        out[tag + "-pre"] = dict(full=s2)

    with open(os.path.join(BASE, "research_v69.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v69.json")


if __name__ == "__main__":
    main()
