# coding=utf-8
"""第四轮：结构型升级——急跌熔断 + 调仓缓冲，检验是否能再压低回撤。"""
import itertools
import json
import math
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel, run as run_base
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST

BASE = os.path.dirname(os.path.abspath(__file__))


def run(panel, eq_symbols, crash_dd=None, crash_mode="all", buffer=0.0, **kw):
    """在 v3 规则上叠加：急跌熔断、调仓缓冲"""
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(kw.get("mom_short", 4))
    mom_l = weekly.pct_change(kw.get("mom_long", 12))
    ma = weekly.rolling(kw.get("mom_long", 12)).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs = weekly["SHSE.510300"]
    hs_ma = hs.rolling(kw.get("regime_ma", 40)).mean()
    hsd = panel["SHSE.510300"]
    hsd_peak = hsd.rolling(60).max()

    signals = {}
    for dt in weekly.index[kw.get("mom_long", 12) + 2:]:
        if dt not in score.index:
            continue
        row = weekly.loc[dt]
        pos = panel.index.searchsorted(dt, side="right") - 1
        if pos < 0:
            continue
        crash = False
        if crash_dd:
            crash = bool(hsd.iloc[pos] < hsd_peak.iloc[pos] * (1 - crash_dd))
        off = bool(hs.loc[dt] < hs_ma.loc[dt]) or crash
        if off:
            w = {DEFENSIVE: 1.0} if crash_mode == "all" else {DEFENSIVE: 0.5}
        else:
            ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
            cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
            syms = list(cand.index[:kw.get("top_n", 2)])
            if len(syms) < kw.get("top_n", 2) and DEFENSIVE not in syms:
                syms.append(DEFENSIVE)
            vols = {}
            for s in syms:
                r = panel[s].pct_change().iloc[max(0, pos - 60):pos]
                v = float(r.std() * np.sqrt(252))
                vols[s] = v if v > 0.001 else 0.02
            inv = {s: 1.0 / v for s, v in vols.items()}
            tot = sum(inv.values())
            w = {s: inv[s] / tot for s in syms}
            over = sum(max(0.0, w[s] - 0.65) for s in syms)
            if over > 0:
                for s in syms:
                    w[s] = min(w[s], 0.65)
                room = [s for s in syms if w[s] < 0.65]
                base = sum(w[s] for s in room)
                for s in room:
                    w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))
            if len(syms) > 1:
                sub = panel[[s for s in syms]].iloc[max(0, pos - 60):pos]
                if len(sub) > 20:
                    cov = sub.pct_change().cov().values * 252
                    vec = np.array([w[s] for s in syms])
                    pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                    if pv > 0.22:
                        k = 0.22 / pv
                        w = {s: v * k for s, v in w.items()}
        signals[dt] = w

    daily = panel.pct_change()
    idx = list(daily.index)
    exec_map = {}
    for sig_dt, w in signals.items():
        p = daily.index.searchsorted(sig_dt, side="right")
        if p < len(idx):
            exec_map[idx[p]] = w

    w = {}
    rets, trades = [], 0
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = dict(exec_map[dt])
            if buffer:
                keys = set(nw) | set(w)
                nw = {k: nw.get(k, 0.0) for k in keys
                      if abs(nw.get(k, 0.0) - w.get(k, 0.0)) > buffer
                      or k in nw and w.get(k, 0.0) == 0}
                # 保留下来的旧仓位权重不变
                for k in set(exec_map[dt]):
                    if k not in nw:
                        nw[k] = w.get(k, 0.0)
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 1e-9:
                trades += 1
            c = turnover * COST
            w = nw
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        rets.append(r - c)

    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
            "calmar": float(cagr / abs(mdd)) if mdd else float("nan"), "trades": trades}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    rows = []
    for crash, mode, buf in itertools.product([None, 0.08, 0.10, 0.12], ["all", "half"], [0.0, 0.05]):
        if crash is None and mode == "half":
            continue
        if crash is None and buf == 0.05:
            pass
        kw = dict(eq_symbols=core, crash_dd=crash, crash_mode=mode, buffer=buf,
                  top_n=2, mom_short=4, mom_long=12, regime_ma=40)
        a = run(IS, **kw)
        b = run(OOS, **kw)
        c = run(panel, **kw)
        label = "熔断%s/%s 缓冲%s" % (
            ("%d%%" % (crash * 100)) if crash else "关",
            "清仓" if mode == "all" else "半仓",
            ("%d%%" % (buf * 100)) if buf else "关")
        rows.append((label, a, b, c))
        print("%-26s 全期 %5.1f%%/%6.1f%% 夏普%.2f | 内 %5.1f%%/%6.1f%% | 外 %5.1f%%/%6.1f%%" % (
            label, c["cagr"] * 100, c["mdd"] * 100, c["sharpe"],
            a["cagr"] * 100, a["mdd"] * 100, b["cagr"] * 100, b["mdd"] * 100))

    def obj(r):
        a, b, c = r[1], r[2], r[3]
        if a["cagr"] <= 0 or b["cagr"] <= 0:
            return -9
        return 0.4 * a["calmar"] + 0.4 * b["calmar"] + 0.2 * c["calmar"]

    rows.sort(key=lambda r: obj(r), reverse=True)
    print("\n前 4 名：")
    for label, a, b, c in rows[:4]:
        print("%-26s 全期 %.1f%%/%.1f%% 内 %.1f%% 外 %.1f%%" % (
            label, c["cagr"] * 100, c["mdd"] * 100, a["cagr"] * 100, b["cagr"] * 100))

    with open(os.path.join(BASE, "backtest_v4.json"), "w", encoding="utf-8") as f:
        json.dump({"ranking": [{"label": l, "full": c, "is": a, "oos": b} for l, a, b, c in rows]},
                  f, ensure_ascii=False, indent=1)
    print("SAVED backtest_v4.json")


if __name__ == "__main__":
    main()
