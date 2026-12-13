# coding=utf-8
"""第六十七轮：把回测往前推到 2013 年——用一段没被优化过的行情检验引擎。

本地缓存只从 2018-06 开始（当年第一次拉数就设了 2018-01）。掘金 SDK 的历史
能到 2012 年，于是把 11 只池 + 基准/核心腿全部重拉一遍，拼成 2012-2026 的长面板，
用现役参数（一个数字都不改）跑 2013-2018 和 2018-2026 两段。

注意两件事，写在结果里也要写：
1. 2013-2018 池子更窄（科创50/新能源车/酒等还没上市，自动被 NaN 排除），
   所以这一段是"引擎在少一半弹药时的表现"，不是同一组合的严格 OOS。
2. 核心腿（红利低波 512890 2019 年才有）无法前推，本轮只测卫星引擎本身
   （卫星 + 防守腿），不带核心。
"""
import json
import os
import sys
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd

import backtest_v10 as bt
from backtest_v37 import stats
import strategy_v51 as S

TOKEN = "REDACTED_EMGM_TOKEN"
CACHE = os.path.join(BASE, "data_long")
os.makedirs(CACHE, exist_ok=True)

SYMS = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD, "SHSE.510880"]


def get(sym):
    path = os.path.join(CACHE, sym.replace(".", "_") + ".csv")
    if os.path.exists(path):
        df = pd.read_csv(path, parse_dates=["eob"]).set_index("eob")
        return df
    import gm.api as g
    g.set_token(TOKEN)
    df = g.history(sym, frequency="1d", start_time="2012-01-01",
                   end_time="2026-12-05", adjust=g.ADJUST_PREV, df=True)
    if df is None or len(df) == 0:
        return None
    df = df[["eob", "open", "close", "high", "low", "volume"]].copy()
    df["eob"] = pd.to_datetime(df["eob"]).dt.tz_localize(None).dt.normalize()
    df = df.set_index("eob").sort_index()
    for c in ["open", "close", "high", "low", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df.to_csv(path)
    return df


def main():
    frames = {}
    for s in SYMS:
        try:
            d = get(s)
        except Exception as e:
            print("FETCH_ERR", s, e)
            d = None
        if d is not None:
            frames[s] = d["close"]
        print("fetched", s, 0 if d is None else len(d))
    panel = pd.DataFrame(frames).sort_index()
    panel = panel.loc["2012-06-01":]
    print("panel", panel.index[0].date(), panel.index[-1].date(), len(panel))

    out = {}
    for tag, prof in (("01", "01进攻"), ("02", "02稳健")):
        for label, sl in (("2013-2018", panel.loc[:"2018-05-31"]),
                          ("2018-2026", panel.loc["2018-06-01":]),
                          ("2013-2026", panel)):
            r = bt.run2(sl, list(S.UNIVERSE), **S.sat_params(prof))
            s = stats(r["_ret"])
            calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
            print("%s %-10s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
                  % (tag, label, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, r["trades"]))
            out["%s-%s" % (tag, label)] = dict(full=s, trades=r["trades"])

    r = bt.run2(panel.loc[:"2018-05-31"], list(S.UNIVERSE), **S.sat_params("01进攻"))
    y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    print("2013-2018 逐年:", " ".join("%d:%+.1f%%" % (i, y[i] * 100) for i in y.index))

    with open(os.path.join(BASE, "research_v67.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": out, "yearly_pre": {str(i): float(x) for i, x in y.items()}},
                  f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v67.json")


if __name__ == "__main__":
    main()
