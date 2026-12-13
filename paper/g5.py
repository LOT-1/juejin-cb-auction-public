# coding=utf-8
"""第五只盘：全球趋势（G5）。

前四只（**ST / ***ST）都是"A 股 ETF 动量 + 核心底仓"，同源。再加一只同一
引擎、只改 CORE_W 的盘，除了多一行数字没有别的意义。所以这只换资产、换频率、
换逻辑：

  资产：沪深300、纳指、黄金、十年国债、红利低波 —— 跨市场、跨品种。
  规则：每月最后一个交易日看一次。某资产收盘在 200 日线上方、且近 6 个月
        收益为正，才算"在趋势里"；在趋势里的按波动率倒数分权重，单只上限 50%；
        一只都不在趋势里 → 全仓国债。
  目标波动：12%（比 A 股动量盘低一档，因为这是压舱石不是进攻手）。

它与 A 股动量盘的相关性低，这才是"多一只盘"的意义。
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.join(os.path.dirname(BASE), "desk")
sys.path.insert(0, DESK)

from backtest_v3 import load_panel          # noqa: E402

RISK = ["SHSE.510300", "SHSE.513100", "SHSE.518880", "SHSE.512890"]
BOND = "SHSE.511260"
ALL = RISK + [BOND]
NAME = {"SHSE.510300": "沪深300", "SHSE.513100": "纳指", "SHSE.518880": "黄金",
        "SHSE.512890": "红利低波", "SHSE.511260": "十年国债"}

COST = 0.0012
MA_LEN = 200
MOM_LEN = 120          # 约 6 个月
TARGET_VOL = 0.12
CAP = 0.50


def load():
    p = load_panel(ALL)
    return p[[c for c in ALL if c in p.columns]].dropna(how="all")


def targets(panel):
    """月末定目标，次月第一个交易日执行。返回 {执行日: {symbol: weight}}"""
    daily = panel
    ma = daily.rolling(MA_LEN).mean()
    mom = daily / daily.shift(MOM_LEN) - 1.0
    vol = daily.pct_change().rolling(60).std() * math.sqrt(252)

    month_end = daily.index.to_series().groupby([daily.index.year, daily.index.month]).max()
    out = {}
    idx = list(daily.index)
    for me in month_end.values:
        me = pd.Timestamp(me)
        pos = idx.index(me)
        if pos + 1 >= len(idx):
            continue
        exe = idx[pos + 1]
        if pos < MA_LEN + 5:
            continue
        ok = []
        for s in RISK:
            px, m, mm = daily[s].iloc[pos], ma[s].iloc[pos], mom[s].iloc[pos]
            if pd.notna(px) and pd.notna(m) and pd.notna(mm) and px > m and mm > 0:
                ok.append(s)
        if not ok:
            out[exe] = {BOND: 1.0}
            continue
        inv = {}
        for s in ok:
            v = float(vol[s].iloc[pos]) if pd.notna(vol[s].iloc[pos]) else 0.25
            inv[s] = 1.0 / max(v, 0.02)
        tot = sum(inv.values())
        w = {s: inv[s] / tot for s in ok}
        # 单只上限
        over = sum(max(0.0, w[s] - CAP) for s in ok)
        if over > 0:
            for s in ok:
                w[s] = min(w[s], CAP)
            room = [s for s in ok if w[s] < CAP]
            base = sum(w[s] for s in room)
            for s in room:
                w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))
        # 目标波动：先估组合波动再整体缩放，剩下的给国债
        sub = daily[[s for s in ok]].iloc[max(0, pos - 60):pos]
        if len(sub) > 20 and len(ok) > 1:
            cov = sub.pct_change().cov().values * 252
            vec = np.array([w[s] for s in ok])
            pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
            if pv > TARGET_VOL:
                k = TARGET_VOL / pv
                w = {s: v * k for s, v in w.items()}
        rest = 1.0 - sum(w.values())
        if rest > 1e-9:
            w[BOND] = w.get(BOND, 0.0) + rest
        out[exe] = w
    return out


def backtest(panel, cost=COST, nav0=100000000.0):
    tg = targets(panel)
    daily = panel.pct_change()
    idx = list(daily.index)
    w, nav = {}, nav0
    navs, trades = [], 0
    for dt in idx:
        c = 0.0
        if dt in tg:
            nw = dict(tg[dt])
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 1e-9:
                trades += 1
            c = turnover * cost
            w = nw
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        nav *= (1 + r - c)
        navs.append(nav)
    ret = pd.Series(navs, index=idx).pct_change().dropna()
    eq = pd.Series(navs, index=idx)
    n = len(ret)
    cagr = eq.iloc[-1] / nav0
    cagr = cagr ** (252.0 / n) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
            "trades": trades, "nav": eq, "ret": ret}


def main():
    p = load()
    r = backtest(p)
    print("数据 %s ~ %s，%d 个交易日" % (p.index[0].date(), p.index[-1].date(), len(p)))
    print("G5 全球趋势：年化 %.1f%% / 最大回撤 %.1f%% / 夏普 %.2f / 调仓 %d 次" % (
        r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"]))
    y = r["ret"].groupby(r["ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    print("逐年：" + "  ".join("%d %+.1f%%" % (k, v * 100) for k, v in y.items()))
    # 与沪深300、与 ***ST 的相关性（用同一段）
    hs = p["SHSE.510300"].pct_change().reindex(r["ret"].index).dropna()
    common = r["ret"].index.intersection(hs.index)
    print("与沪深300 日收益相关：%.2f" % r["ret"].loc[common].corr(hs.loc[common]))
    out = os.path.join(BASE, "g5_backtest.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"cagr": r["cagr"], "mdd": r["mdd"], "sharpe": r["sharpe"],
                   "trades": r["trades"],
                   "yearly": {str(k): float(v) for k, v in y.items()}}, f,
                  ensure_ascii=False, indent=1)
    print("SAVED g5_backtest.json")


if __name__ == "__main__":
    main()
