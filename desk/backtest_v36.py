# -*- coding: utf-8 -*-
"""第二十五轮：账户级回撤熔断。

前两轮的两个想法（崩溃保护、黄金趋势过滤）一个无效、一个只是打平。这一轮测
第三种，也是唯一还没试过的层级：不是改信号，是在账户净值跌破某个水位时
强制把仓位压下来，等修复了再放开。

规则：净值从峰值回撤超过 D 时，卫星部分的对冲比例升到 50%（钱去国债），
净值修复到回撤 −D/2 以内再退回正常。
"""
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def governor(ret, safe, cw, D=0.12, cut=0.5):
    """ret=混合账户日收益, safe=国债日收益, cw=核心占比。
    回撤破 D 就把卫星仓位的一部分换成国债。"""
    nav, peak = 1.0, 1.0
    out = []
    active = False
    switch = 0
    for r, s in zip(ret.values, safe.values):
        nav *= 1 + r
        peak = max(peak, nav)
        dd = nav / peak - 1
        if not active and dd <= -D:
            active = True
            switch += 1
        elif active and dd >= -D / 2:
            active = False
            switch += 1
        if active:
            # 把卫星的一半换成国债：组合收益 = 原收益 - 卫星权重*0.5*(卫星收益-国债收益)
            sat_r = (r - cw * 0) / max(1e-9, 1)   # 占位，下面用人头算
        out.append(r)
    # 上面这种做法需要卫星本身的收益，改为外部传入
    return pd.Series(out, index=ret.index), switch


def governor2(core_r, sat_r, safe_r, cw, D=0.12, cut=0.5):
    ret = cw * core_r + (1 - cw) * sat_r
    nav, peak = 1.0, 1.0
    out = []
    active = False
    switches = 0
    days_on = 0
    for c, s, b in zip(core_r.values, sat_r.values, safe_r.values):
        eff_sat = s
        if active:
            eff_sat = (1 - cut) * s + cut * b
            days_on += 1
        r = cw * c + (1 - cw) * eff_sat
        out.append(r)
        nav *= 1 + r
        peak = max(peak, nav)
        dd = nav / peak - 1
        if not active and dd <= -D:
            active = True
            switches += 1
        elif active and dd >= -D / 2:
            active = False
            switches += 1
    return pd.Series(out, index=core_r.index), switches, days_on


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    core = blend_multi([r_div, r_bond, r_gold], (0.60, 0.25, 0.15))
    sat = run2(panel, pool, **dict(LIVE))["_ret"]

    idx = core.index.intersection(sat.index).intersection(r_bond.index)
    core, sat, bond = core.loc[idx], sat.loc[idx], r_bond.loc[idx]

    print("%-6s %-8s %-6s %18s %18s" % ("账户", "阈值", "折扣", "全期", "2024 起"))
    for cw, name in ((0.2, "**ST"), (0.6, "***ST")):
        base = cw * core + (1 - cw) * sat
        a, b = stats(base), stats(base.loc["2024-01-01":])
        print("%-6s %-8s %-6s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f" % (
            name, "无", "-", a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
        for D in (0.08, 0.10, 0.12, 0.15):
            for cut in (0.5, 1.0):
                r, sw, days = governor2(core, sat, bond, cw, D, cut)
                a, b = stats(r), stats(r.loc["2024-01-01":])
                print("%-6s %-8s %-6s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f  触发%d次,在闸%d天" % (
                    name, "%.0f%%" % (D * 100), "%.1f" % cut,
                    a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
                    b["cagr"] * 100, b["mdd"] * 100, b["sharpe"], sw, days))


if __name__ == "__main__":
    main()
