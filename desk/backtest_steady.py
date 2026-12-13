# coding=utf-8
"""稳健盘候选：红利低波 + 国债的几种配置，用来给 ***ST 换一个真正不同的策略。"""
import json
import math
import os

import pandas as pd

from market_data import fetch_daily

BASE = os.path.dirname(os.path.abspath(__file__))

POOL = {
    "SHSE.512890": "红利低波",
    "SHSE.510880": "红利",
    "SHSE.512800": "银行",
    "SHSE.511260": "十年国债",
    "SHSE.510300": "沪深300",
}


def load():
    out = {}
    for s in POOL:
        df = fetch_daily(s, start="2018-06-01")
        if df is None or len(df) < 200:
            print("SKIP", s)
            continue
        out[s] = df["close"]
    return pd.DataFrame(out).sort_index()


def run(panel, weights, ma_filter=None, rebalance="M", cost=0.0012, start="2019-01-01"):
    panel = panel.loc[start:]
    daily = panel.pct_change()
    idx = list(daily.index)
    if rebalance == "M":
        marks = set(pd.Series(index=panel.index, data=panel.index).groupby(
            [panel.index.year, panel.index.month]).last().tolist())
    else:
        marks = set(pd.Series(index=panel.index, data=panel.index).groupby(
            [panel.index.year, panel.index.isocalendar().week]).last().tolist())

    w = {}
    rets, trades = [], 0
    for dt in idx:
        c = 0.0
        day_ret = {s: float(daily.loc[dt, s]) for s in daily.columns
                   if pd.notna(daily.loc[dt, s])}
        if dt in marks:
            nw = dict(weights)
            if ma_filter:
                sym, win = ma_filter
                hist = panel[sym].loc[:dt]
                if len(hist) >= win:
                    if hist.iloc[-1] < hist.iloc[-win:].mean():
                        nw = {"SHSE.511260": 1.0}
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 1e-9:
                trades += 1
            c = turnover * cost
            w = nw
        r = sum(v * day_ret.get(s, 0.0) for s, v in w.items())
        rets.append(r - c)
        # 权重随行情漂移
        port = 1 + r
        if w and port != 0:
            w = {s: v * (1 + day_ret.get(s, 0.0)) / port for s, v in w.items()}

    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252))
    ann = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe, "trades": trades,
            "annual": {str(k): round(float(v), 4) for k, v in ann.items()},
            "ret": ret, "equity": eq}


def main():
    panel = load()
    print("PANEL", panel.shape, panel.index[0].date(), panel.index[-1].date())

    variants = [
        ("A 红利低波70 + 国债30 月度", dict(weights={"SHSE.512890": 0.7, "SHSE.511260": 0.3})),
        ("B 红利低波70 + 国债30 月度 + 200日线", dict(weights={"SHSE.512890": 0.7, "SHSE.511260": 0.3},
                                              ma_filter=("SHSE.512890", 200))),
        ("C 红利低波60 + 银行10 + 国债30 月度", dict(weights={"SHSE.512890": 0.6, "SHSE.512800": 0.1,
                                                       "SHSE.511260": 0.3})),
        ("D 红利低波60 + 银行10 + 国债30 + 200日线", dict(weights={"SHSE.512890": 0.6, "SHSE.512800": 0.1,
                                                           "SHSE.511260": 0.3},
                                                  ma_filter=("SHSE.512890", 200))),
        ("E 纯红利低波 100", dict(weights={"SHSE.512890": 1.0})),
        ("F 红利低波50 + 国债50 月度", dict(weights={"SHSE.512890": 0.5, "SHSE.511260": 0.5})),
    ]

    out = {}
    for label, kw in variants:
        r = run(panel, **kw)
        out[label] = r
        print("%-32s 年化 %5.2f%%  回撤 %6.2f%%  夏普 %.2f  调仓 %d" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"]))

    # 基准：沪深300 与 **ST 轮动
    b300 = run(panel, {"SHSE.510300": 1.0}, rebalance="M")
    print("%-32s 年化 %5.2f%%  回撤 %6.2f%%  夏普 %.2f" % (
        "基准 沪深300", b300["cagr"] * 100, b300["mdd"] * 100, b300["sharpe"]))

    with open(os.path.join(BASE, "backtest_steady.json"), "w", encoding="utf-8") as f:
        json.dump({k: {kk: vv for kk, vv in v.items() if kk not in ("ret", "equity")}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("SAVED backtest_steady.json")


if __name__ == "__main__":
    main()
