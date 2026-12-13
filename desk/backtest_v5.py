# coding=utf-8
"""第四轮：换手抑制（缓冲排名 + 最少持有周数）。

动机：1 亿资金每周全进全出，仿真柜台不计冲击成本，实盘里每一次切换都是
真实的价差损耗。若能在几乎不牺牲年化的前提下把换手砍掉一半，策略对实盘
才有参考意义。

规则：
  - 持仓只要仍合格（站上 60 周线等）就暂留，不被新候选替换；
  - 新候选的分数必须超过最弱持仓 switch_gap 才允许换入；
  - 且被替换的那只至少持有 hold_weeks 周。
"""
import itertools
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST

BASE = os.path.dirname(os.path.abspath(__file__))


def load_panel(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            continue
        series[sym] = df["close"]
    return pd.concat(series, axis=1).sort_index()


def run(panel, eq_symbols, top_n=2, regime_ma=40, regime_sym="SHSE.510300",
        target_vol=0.22, mom_short=4, mom_long=12,
        switch_gap=0.0, hold_weeks=0, cost=COST):
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(mom_short)
    mom_l = weekly.pct_change(mom_long)
    ma = weekly.rolling(mom_long).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs = weekly[regime_sym]
    hs_ma = hs.rolling(regime_ma).mean()

    daily = panel.pct_change()
    idx = list(daily.index)

    held, hold_age = [], {}
    signals = {}
    for dt in weekly.index[mom_long + 2:]:
        row = weekly.loc[dt]
        off = bool(hs.loc[dt] < hs_ma.loc[dt])
        ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
        if off:
            final = [DEFENSIVE]
            held, hold_age = [], {}
        else:
            cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
            qualified = list(cand.index)
            kept = [s for s in held if s in qualified]
            final = list(kept[:top_n])
            for s in qualified:
                if s in final:
                    continue
                if len(final) < top_n:
                    final.append(s)
                else:
                    weakest = min(final, key=lambda x: float(cand.get(x, -9)))
                    if (float(cand[s]) > float(cand[weakest]) + switch_gap
                            and hold_age.get(weakest, 0) >= hold_weeks):
                        final.remove(weakest)
                        final.append(s)
            held = list(final)
            hold_age = {s: hold_age.get(s, 0) + 1 for s in held}
            if len(final) < top_n and DEFENSIVE not in final:
                final.append(DEFENSIVE)

        w = {}
        if final:
            vols = {}
            for s in final:
                end = panel.index.searchsorted(dt, side="right")
                r = panel[s].pct_change().iloc[max(0, end - 60):end]
                v = float(r.std() * np.sqrt(252))
                vols[s] = v if v > 0.001 else 0.02
            inv = {s: 1.0 / v for s, v in vols.items()}
            tot = sum(inv.values())
            for s in final:
                w[s] = inv[s] / tot
            cap = 0.65
            over = sum(max(0.0, w[s] - cap) for s in final)
            if over > 0:
                for s in final:
                    w[s] = min(w[s], cap)
                room = [s for s in final if w[s] < cap]
                base = sum(w[s] for s in room)
                for s in room:
                    w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))
            if target_vol and len(final) > 1:
                pos = panel.index.searchsorted(dt, side="right")
                sub = panel[list(final)].iloc[max(0, pos - 60):pos]
                if len(sub) > 20:
                    cov = sub.pct_change().cov().values * 252
                    vec = np.array([w[s] for s in final])
                    pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                    if pv > target_vol:
                        k = target_vol / pv
                        w = {s: v * k for s, v in w.items()}
        signals[dt] = w

    exec_map = {}
    for sig_dt, w in signals.items():
        pos = daily.index.searchsorted(sig_dt, side="right")
        if pos < len(idx):
            exec_map[idx[pos]] = w

    w = {}
    rets, switches = [], 0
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
            "calmar": float(cagr / abs(mdd)) if mdd else float("nan"),
            "switches": switches, "ret": ret}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    rows = []
    for gap, hold in itertools.product([0.0, 0.02, 0.05, 0.10], [0, 2, 4]):
        k = dict(eq_symbols=core, top_n=2, switch_gap=gap, hold_weeks=hold)
        r = run(panel, **k)
        label = "缓冲%.2f 最短持有%d周" % (gap, hold)
        rows.append((label, r, k))
        print("%-22s 年化 %5.2f%% 回撤 %6.2f%% 夏普 %.2f Calmar %.2f 换手 %d 次" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["calmar"], r["switches"]))

    print("\n==== 按 Calmar 排序 ====")
    for label, r, _ in sorted(rows, key=lambda x: x[1]["calmar"], reverse=True)[:6]:
        print("%-22s 年化 %5.2f%% 回撤 %6.2f%% 夏普 %.2f Calmar %.2f 换手 %d" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["calmar"], r["switches"]))

    best_label, best_r, _ = max(rows, key=lambda x: x[1]["calmar"])
    payload = {
        "window": [str(panel.index[0].date()), str(panel.index[-1].date())],
        "results": [{"label": l, "cagr": r["cagr"], "mdd": r["mdd"], "sharpe": r["sharpe"],
                     "calmar": r["calmar"], "switches": r["switches"]} for l, r, _ in rows],
        "best": best_label,
    }
    with open(os.path.join(BASE, "backtest_v5.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v5.json")


if __name__ == "__main__":
    main()
