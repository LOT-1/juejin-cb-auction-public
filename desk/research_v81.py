# -*- coding: utf-8 -*-
"""第八十一轮：成交时点到底该在开盘还是收盘——用 2019-2026 的全部换仓事件回答。

这是唯一一个"改一行就能落地、又有大样本"的执行问题：
信号在周五收盘产生，现在是下周一开盘买。如果这些标的在"买入当天"平均是跌的，
那等到当天收盘再买就更便宜；如果平均是涨的，开盘买就是对的。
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

DATA = os.path.join(BASE, "data")


def ohlc(sym):
    p = os.path.join(DATA, sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p, parse_dates=["eob"]).set_index("eob").sort_index()
    return df[["open", "close"]]


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params("01进攻"))
    O, C = {}, {}
    for s in list(S.UNIVERSE) + [S.RISK]:
        d = ohlc(s)
        O[s], C[s] = d["open"], d["close"]

    buys, sells = [], []
    prev = {}
    for d in sorted(r["_sig"]):
        tgt = r["_sig"][d]
        for s in list(S.UNIVERSE) + [S.RISK]:
            a, b = prev.get(s, 0.0), tgt.get(s, 0.0)
            if abs(b - a) < 1e-9 or s not in O:
                continue
            k = panel.index.searchsorted(d, side="right")
            if k >= len(panel.index):
                continue
            nx = panel.index[k]
            if nx not in O[s].index:
                continue
            o, c = O[s].loc[nx], C[s].loc[nx]
            k0 = panel.index.searchsorted(d, side="right") - 1
            if k0 < 0:
                continue
            pc = panel[s].iloc[k0]
            row = dict(date=str(nx.date()), sym=s, w=abs(b - a), d=1 if b > a else -1,
                       gap=o / pc - 1, intra=c / o - 1)
            (buys if b > a else sells).append(row)
        prev = tgt

    b = pd.DataFrame(buys)
    s_ = pd.DataFrame(sells)
    print("=== 买入事件 %d 笔（2019 起）===" % len(b))
    print("隔夜跳空（信号日收盘→次日开盘） %+.3f%%  中位 %+.3f%%" % (b["gap"].mean() * 100, b["gap"].median() * 100))
    print("次日开盘→收盘（决定开盘买还是收盘买） %+.3f%%  中位 %+.3f%%  正比例 %.1f%%"
          % (b["intra"].mean() * 100, b["intra"].median() * 100, (b["intra"] > 0).mean() * 100))
    wavg = (b["intra"] * b["w"]).sum() / b["w"].sum()
    print("按权重加权 %+.3f%%  →  %s" % (wavg * 100, "开盘买更便宜" if wavg > 0 else "收盘买更便宜"))
    print("若改成当日收盘买，单笔平均%s %.3f%%" % ("多付" if wavg > 0 else "省下", abs(wavg) * 100))

    if len(s_):
        print("\n=== 卖出事件 %d 笔 ===" % len(s_))
        print("次日开盘→收盘 %+.3f%%（正=当日走强，收盘卖更好）" % (s_["intra"].mean() * 100))
        wavg_s = (s_["intra"] * s_["w"]).sum() / s_["w"].sum()
        print("按权重加权 %+.3f%%" % (wavg_s * 100))

    # 分年看买入日盘中涨跌，检查是不是某一年造成的
    b["y"] = pd.to_datetime(b["date"]).dt.year
    print("\n分年：买入日盘中（开盘→收盘）")
    g = b.groupby("y")["intra"].agg(["count", "mean"])
    for y, row in g.iterrows():
        print("   %d  n=%2d  %+.3f%%" % (y, row["count"], row["mean"] * 100))

    with open(os.path.join(BASE, "research_v81.json"), "w", encoding="utf-8") as f:
        json.dump(dict(n_buy=len(b), intra_buy=float(b["intra"].mean()), wavg=float(wavg),
                       gap=float(b["gap"].mean()), n_sell=len(s_),
                       intra_sell=float(s_["intra"].mean()) if len(s_) else None,
                       by_year={int(k): float(v) for k, v in b.groupby("y")["intra"].mean().items()}),
                  f, ensure_ascii=False, indent=1)
    print("OUT research_v81.json")


if __name__ == "__main__":
    main()


