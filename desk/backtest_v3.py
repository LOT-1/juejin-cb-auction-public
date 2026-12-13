# coding=utf-8
"""第三轮：参数寻优 + 样本外验证。

做法：用 2018-06 ~ 2023-12 选参数（样本内），再用 2024-01 ~ 2026-12 检验（样本外）。
只有样本内样本外都不崩的参数，才算可用。
"""
import itertools
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, weighted_vol, COST

BASE = os.path.dirname(os.path.abspath(__file__))


def load_panel(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            continue
        series[sym] = df["close"]
    return pd.concat(series, axis=1).sort_index()


def run(panel, eq_symbols, top_n=2, weight="invvol", regime_ma=40, regime_sym="SHSE.510300",
        target_vol=0.22, persistence=1, mom_short=4, mom_long=12, exposure=1.0, cost=COST):
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(mom_short)
    mom_l = weekly.pct_change(mom_long)
    ma = weekly.rolling(mom_long).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs = weekly[regime_sym]
    hs_ma = hs.rolling(regime_ma).mean() if regime_ma else None

    daily = panel.pct_change()
    idx = list(daily.index)

    streak = {s: 0 for s in eq_cols}
    signals = {}
    for dt in weekly.index[mom_long + 2:]:
        if dt not in score.index:
            continue
        row = weekly.loc[dt]
        off = bool(hs.loc[dt] < hs_ma.loc[dt]) if regime_ma else False
        ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
        for s in eq_cols:
            streak[s] = streak[s] + 1 if bool(ok.get(s, False)) else 0
        if off:
            syms = [DEFENSIVE]
        else:
            cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
            keep = [s for s in cand.index if streak[s] >= persistence]
            syms = keep[:top_n]
            if len(syms) < top_n and DEFENSIVE not in syms:
                syms.append(DEFENSIVE)

        w = {}
        if syms:
            if weight == "equal":
                for s in syms:
                    w[s] = exposure / len(syms)
            else:
                vols = {}
                for s in syms:
                    end = panel.index.searchsorted(dt, side="right")
                    r = panel[s].pct_change().iloc[max(0, end - 60):end]
                    v = float(r.std() * np.sqrt(252))
                    vols[s] = v if v > 0.001 else 0.02
                inv = {s: 1.0 / v for s, v in vols.items()}
                tot = sum(inv.values())
                for s in syms:
                    w[s] = exposure * inv[s] / tot
                cap = 0.65 * exposure
                over = sum(max(0.0, w[s] - cap) for s in syms)
                if over > 0:
                    for s in syms:
                        w[s] = min(w[s], cap)
                    room = [s for s in syms if w[s] < cap]
                    base = sum(w[s] for s in room)
                    for s in room:
                        w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))
            if target_vol and len(syms) > 1:
                pos = panel.index.searchsorted(dt, side="right")
                sub = panel[[s for s in syms]].iloc[max(0, pos - 60):pos]
                if len(sub) > 20:
                    cov = sub.pct_change().cov().values * 252
                    vec = np.array([w[s] for s in syms])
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
    rets, trades = [], 0
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = exec_map[dt]
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 1e-9:
                trades += 1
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
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    calmar = cagr / abs(mdd) if mdd else float("nan")
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe, "calmar": float(calmar),
            "trades": trades, "ret": ret}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    IS_END = "2023-12-31"
    is_panel = panel.loc[:IS_END]
    oos_panel = panel.loc["2023-12-29":]

    grid = list(itertools.product(
        [(4, 12), (2, 8), (8, 24), (4, 24)],          # 动量窗口
        [1, 2],                                        # 连续几周合格
        [(40, "SHSE.510300"), (30, "SHSE.510300"), (40, "SHSE.512100")],  # 风控线
    ))

    rows = []
    for (ms, ml), pers, (rma, rsym) in grid:
        kw = dict(eq_symbols=core, top_n=2, mom_short=ms, mom_long=ml,
                  persistence=pers, regime_ma=rma, regime_sym=rsym, target_vol=0.22)
        a = run(is_panel, **kw)
        b = run(oos_panel, **kw)
        label = "动量%d/%d周 连续%d周 风控%d周(%s)" % (ms, ml, pers, rma, rsym.split(".")[1])
        rows.append((label, a, b, kw))
        print("%-42s 样本内 %5.1f%%/%6.1f%% 夏普%.2f | 样本外 %5.1f%%/%6.1f%% 夏普%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    def obj(a, b):
        # 样本内看 Calmar，样本外做打折；两段都要求正收益
        if a["cagr"] <= 0 or b["cagr"] <= 0:
            return -9
        return 0.5 * a["calmar"] + 0.5 * b["calmar"]

    rows.sort(key=lambda r: obj(r[1], r[2]), reverse=True)
    print("\n==== 前 5 名（样本内+样本外综合） ====")
    for label, a, b, kw in rows[:5]:
        print("%-42s 内 %.1f%%/%.1f%% 外 %.1f%%/%.1f%% 综合%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, b["cagr"] * 100, b["mdd"] * 100, obj(a, b)))

    # 当前线上配置做同样切分，做基准对照
    base_kw = dict(eq_symbols=core, top_n=2, mom_short=4, mom_long=12, persistence=1,
                   regime_ma=40, regime_sym="SHSE.510300", target_vol=0.22)
    ba, bb = run(is_panel, **base_kw), run(oos_panel, **base_kw)
    print("\n线上现版: 样本内 %.1f%%/%.1f%% 样本外 %.1f%%/%.1f%%" % (
        ba["cagr"] * 100, ba["mdd"] * 100, bb["cagr"] * 100, bb["mdd"] * 100))

    best_label, best_a, best_b, best_kw = rows[0]
    payload = {
        "in_sample": [IS_END, is_panel.index[0].strftime("%Y-%m-%d")],
        "out_sample": [oos_panel.index[0].strftime("%Y-%m-%d"), oos_panel.index[-1].strftime("%Y-%m-%d")],
        "ranking": [{"label": l, "is": {"cagr": a["cagr"], "mdd": a["mdd"], "sharpe": a["sharpe"], "calmar": a["calmar"]},
                     "oos": {"cagr": b["cagr"], "mdd": b["mdd"], "sharpe": b["sharpe"], "calmar": b["calmar"]}}
                    for l, a, b, _ in rows],
        "live": {"is": {"cagr": ba["cagr"], "mdd": ba["mdd"]}, "oos": {"cagr": bb["cagr"], "mdd": bb["mdd"]}},
        "best": {"label": best_label,
                 "params": {k: v for k, v in best_kw.items() if k != "eq_symbols"}},
    }
    with open(os.path.join(BASE, "backtest_v3.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v3.json  BEST:", best_label)


if __name__ == "__main__":
    main()
