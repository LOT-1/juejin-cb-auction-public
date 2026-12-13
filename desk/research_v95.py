# -*- coding: utf-8 -*-
"""第四十七轮 B：跌深了反而敢买？

现在沪深300 低于 52 周线 11.4%，闸门把卫星压成 0。用户嫌"进攻盘太保守"。
上一组实验证明：无条件给底仓（0.25/0.5/1.0）单调变差，闸门本身是对的。
那换个问法：不是"永远留底仓"，而是"跌够深才敢买"——把 -2% 到 -10% 的
阴跌区仍然归零，只有跌破 -10%（恐慌尾声）才重新上仓位。

测 deep_e = 0 / 0.3 / 0.5 / 0.8，阈值 -10%。
额外看 2022、2024-01 这两个坑里它到底救了还是害了。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import backtest_v10 as bt
import strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
from audit_backtest import BAD, BROAD, START, LUCKY
from research_v94 import cagr_ex


def main():
    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    nm = dict(zip(d.symbol, d.sec_name))
    syms = [s for s in d.symbol if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    panel = load_panel(list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK])))
    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p).rename(columns={"date": "eob"}).set_index("eob").sort_index()
        amt[s] = float((pd.to_numeric(df["volume"], errors="coerce")
                        * pd.to_numeric(df["close"], errors="coerce")).tail(250).mean())
    am = pd.Series(amt)
    pool = [s for s in syms if am.get(s, 0) >= 1e7
            and not any(k in str(nm.get(s, "")) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    narrow = [s for s in pool if not any(k in str(nm.get(s, "")) for k in BROAD)]

    prof = S.PROFILES["01进攻"]
    cw = prof["core_w"]
    base = dict(S.sat_params("01进攻"))
    core = S.core_ret(panel.loc[START:], parts=prof["parts"], risk_ma=prof["risk_ma"],
                      gold_ma=S.GOLD_GATE_MA)
    span = (panel.loc[START:].index[-1] - panel.loc[START:].index[0]).days / 365.25 - 2.0

    # 闸门打开(深跌)的周数占比
    wk = panel.loc[START:, S.BENCH].resample("W-FRI").last().dropna(how="all")
    dev = (wk / wk.rolling(S.REGIME_WEEKS).mean() - 1).dropna()
    print("跌破 -10%% 的周数：%d / %d（%.1f%%）" % (
        int((dev <= -0.10).sum()), len(dev), 100.0 * (dev <= -0.10).mean()))

    def one(univ, **kw):
        r = bt.run2(panel.loc[START:], univ, **{**base, **kw})
        return r["_ret"]

    rows = []
    for de in (0.0, 0.30, 0.50, 0.80):
        kw = dict(deep_thr=0.10, deep_e=de)
        r_u = one(list(S.UNIVERSE), **kw)
        s_u = stats(blend_multi([core, r_u], [cw, 1 - cw], COST))
        r_n = one(narrow, **kw)
        s_n = stats(blend_multi([core, r_n], [cw, 1 - cw], COST))
        r_a = one(pool, **kw)
        s_a = stats(blend_multi([core, r_a], [cw, 1 - cw], COST))
        yr = {}
        for y in (2022, 2024):
            x = r_u[r_u.index.year == y]
            yr[y] = float((1 + x).prod() - 1) if len(x) else float("nan")
        rows.append(dict(deep_e=de, uni=s_u["cagr"], dd=s_u["mdd"],
                         calmar=s_u["cagr"] / abs(s_u["mdd"]),
                         ex=cagr_ex(r_u, span), narrow=s_n["cagr"], pool=s_a["cagr"],
                         y2022=yr[2022], y2024=yr[2024]))
    print()
    print(" %-7s %8s %8s %7s %8s %8s %8s %8s %8s" %
          ("deep_e", "全期", "回撤", "卡玛", "去幸运", "窄基池", "全池", "2022", "2024"))
    for x in rows:
        print(" %-7.2f %7.2f%% %7.2f%% %7.2f %7.2f%% %7.2f%% %7.2f%% %7.2f%% %7.2f%%" % (
            x["deep_e"], x["uni"] * 100, x["dd"] * 100, x["calmar"], x["ex"] * 100,
            x["narrow"] * 100, x["pool"] * 100, x["y2022"] * 100, x["y2024"] * 100))
    json.dump(rows, open(os.path.join(BASE, "research_v95.json"), "w"), indent=1)


if __name__ == "__main__":
    np.random.seed(20261207)
    main()
