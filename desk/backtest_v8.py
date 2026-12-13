# coding=utf-8
"""第八轮：不对称确认 —— 入场慢、出场快。

前七轮把仓位大小、调仓频率、标的池、防守资产、动量口径都翻过了，唯独
没动过一件最基础的事：**40 周线的穿越要不要等确认**。

趋势跟踪的老手都认一条：假突破几乎全发生在"刚站上去"的那几天，而你
已经亏掉的钱几乎全发生在"刚跌破"的那几天。同一个"等一周再动"，用在
入场上是省钱，用在出场上是送钱。所以两边的确认标准不该对称。

这轮测：
  E1 入场需连续 2 周站上 40 周线，出场当天执行
  E2 入场需连续 3 周，出场当天
  E3 入场需站上 +1.5% 且收盘价在 40 周线上，出场跌破 -1.5%
  E4 E1 + 窄缓冲带（band 0.015）

对照：现版（双向即时）、线性 band=0.015。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST
from backtest_v6 import load_panel, load_volume, run as run_v6

BASE = os.path.dirname(os.path.abspath(__file__))
BENCH = "SHSE.510300"
COLS = None


def run_async(panel, eq_symbols, entry_confirm=1, band=0.0, target_vol=0.22, cost=COST):
    """entry_confirm: 入场需连续几周满足条件；出场永远即时。"""
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    hs = weekly[BENCH]
    hs_ma = hs.rolling(40).mean()
    ratio = hs / hs_ma - 1

    # 入场条件：收盘在 40 周线上方（band>0 时要求超出 band）
    above = ratio > band
    if entry_confirm > 1:
        entry_ok = above.rolling(entry_confirm).sum() >= entry_confirm
    else:
        entry_ok = above

    score = 0.4 * mom_s + 0.6 * mom_l
    daily = panel.pct_change()
    idx = list(daily.index)

    signals = {}
    armed = False  # 是否已获准留在场内
    for dt in weekly.index[14:]:
        if pd.isna(ratio.loc[dt]):
            continue
        # 出场即时：只要掉到线下立刻清
        if armed and not (ratio.loc[dt] > -band if band > 0 else ratio.loc[dt] > 0):
            armed = False
        # 入场要等确认
        if not armed and bool(entry_ok.loc[dt]):
            armed = True

        if not armed:
            signals[dt] = {DEFENSIVE: 1.0}
            continue

        row = weekly.loc[dt]
        ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
        cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
        picked = list(cand.index[:2])
        if len(picked) < 2 and DEFENSIVE not in picked:
            picked.append(DEFENSIVE)
        if not picked:
            signals[dt] = {DEFENSIVE: 1.0}
            continue
        vols = {}
        for s in picked:
            pos = panel.index.searchsorted(dt, side="right")
            r = panel[s].pct_change().iloc[max(0, pos - 60):pos]
            v = float(r.std() * np.sqrt(252))
            vols[s] = v if v > 0.001 else 0.02
        inv = {s: 1.0 / v for s, v in vols.items()}
        tot = sum(inv.values())
        w = {s: inv[s] / tot for s in picked}
        if len(picked) > 1:
            pos = panel.index.searchsorted(dt, side="right")
            sub = panel[picked].iloc[max(0, pos - 60):pos]
            if len(sub) > 20:
                cov = sub.pct_change().cov().values * 252
                vec = np.array([w[s] for s in picked])
                pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                if pv > target_vol:
                    f = target_vol / pv
                    w = {s: v * f for s, v in w.items()}
                    w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + (1 - f)
        signals[dt] = w

    exec_map = {}
    for sig_dt, wv in signals.items():
        pos = daily.index.searchsorted(sig_dt, side="right")
        if pos < len(idx):
            exec_map[idx[pos]] = wv

    w, rets, switches = {}, [], 0
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = exec_map[dt]
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 0.3:
                switches += 1
            c = turnover * cost
            w = nw
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        rets.append(r - c)
    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252))
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
            "calmar": float(cagr / abs(mdd)), "switches": switches, "_ret": ret}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    vol_panel = load_volume([s for s in symbols if s in panel.columns])
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS_END = "2023-12-31"

    cases = [
        ("现版 双向即时", lambda p: run_v6(p, vol_panel, core)),
        ("线性 band=0.015", lambda p: run_v6(p, vol_panel, core, exposure="linear", band=0.015)),
        ("E1 入场等2周 出场即时", lambda p: run_async(p, core, entry_confirm=2)),
        ("E2 入场等3周 出场即时", lambda p: run_async(p, core, entry_confirm=3)),
        ("E3 入场+1.5% 出场-1.5%", lambda p: run_async(p, core, entry_confirm=1, band=0.015)),
        ("E4 等2周 + 缓冲0.015", lambda p: run_async(p, core, entry_confirm=2, band=0.015)),
    ]

    print("%-28s %18s %18s" % ("方案", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    rows = []
    for label, fn in cases:
        a = fn(panel.loc[:IS_END])
        b = fn(panel.loc["2023-12-01":])
        rows.append((label, a, b))
        print("%-28s  %5.1f%%/%6.1f%%/%.2f   %5.1f%%/%6.1f%%/%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 全期 + 逐自然年 ====")
    print("%-28s %7s %7s %7s %6s   %s" % ("方案", "年化", "回撤", "夏普", "调仓", "逐年收益"))
    yearly = {}
    for label, fn in cases:
        r = fn(panel)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        yearly[label] = y
        print("%-28s %6.1f%% %6.1f%% %7.2f %6d   %s" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["switches"],
            " ".join("%d:%.0f%%" % (i, v * 100) for i, v in y.items())))

    payload = {
        "is_end": IS_END,
        "cases": [{"label": l, "is": {k: v for k, v in a.items() if k != "_ret"},
                   "oos": {k: v for k, v in b.items() if k != "_ret"}} for l, a, b in rows],
        "yearly": {k: {str(i): float(v) for i, v in s.items()} for k, s in yearly.items()},
    }
    with open(os.path.join(BASE, "backtest_v8.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v8.json")


if __name__ == "__main__":
    main()
