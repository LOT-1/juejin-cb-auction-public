# coding=utf-8
"""第七轮：给 v6 的赢家做稳健性检验。

v6 里只有一个方向在样本外系统性优于现版：把 40 周线的二元开关换成连续仓位。
其余方向要么样本内外方向相反（C/D），要么几乎无差别（B）。

但"连续仓位"有个必须查的副作用：ratio 每天动一点，仓位就跟着动一点，
调仓次数可能暴增。回测里 0.12% 的单边成本能吃掉很多。所以这轮回答三件事：

  1. band 是不是过拟合出来的一个点？扫 0.015~0.08 看曲线是否平滑。
  2. 连续仓位到底多换了多少手？
  3. 两种连续化写法（五档阶梯 / 纯线性）哪个更划算。
"""
import json
import math
import os

import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST, NAME
from backtest_v6 import load_panel, load_volume, run

BASE = os.path.dirname(os.path.abspath(__file__))
BENCH = "SHSE.510300"


def yearly(panel, eq_symbols, **kw):
    """按自然年拆收益，看是不是某一年特别猛撑起整段。"""
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    hs = weekly[BENCH]
    hs_ma = hs.rolling(40).mean()
    score = 0.4 * mom_s + 0.6 * mom_l

    exposure = kw.get("exposure", "binary")
    band = kw.get("band", 0.03)
    target_vol = kw.get("target_vol", 0.22)

    daily = panel.pct_change()
    idx = list(daily.index)
    signals = {}
    for dt in weekly.index[14:]:
        row = weekly.loc[dt]
        ratio = float(hs.loc[dt] / hs_ma.loc[dt]) - 1 if pd.notna(hs_ma.loc[dt]) else 0.0
        if exposure == "binary":
            k = 0.0 if ratio < 0 else 1.0
        else:
            k = max(0.0, min(1.0, (ratio + band) / (2 * band)))
        if k <= 0:
            signals[dt] = {DEFENSIVE: 1.0}
            continue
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
            v = float(r.std() * 1.0 / 1.0)
            vols[s] = max(v * math.sqrt(252), 0.001)
        inv = {s: 1.0 / v for s, v in vols.items()}
        tot = sum(inv.values())
        w_eq = {s: k * inv[s] / tot for s in picked}
        if len(picked) > 1:
            pos = panel.index.searchsorted(dt, side="right")
            sub = panel[picked].iloc[max(0, pos - 60):pos]
            if len(sub) > 20:
                cov = sub.pct_change().cov().values * 252
                vec = [w_eq[s] for s in picked]
                import numpy as np
                pv = float(np.sqrt(max(np.array(vec) @ cov @ np.array(vec), 1e-8)))
                if pv > target_vol:
                    f = target_vol / pv
                    w_eq = {s: v * f for s, v in w_eq.items()}
        w = dict(w_eq)
        rest = 1.0 - sum(w_eq.values())
        if rest > 1e-9:
            w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + rest
        signals[dt] = w

    exec_map = {}
    for sig_dt, wv in signals.items():
        pos = daily.index.searchsorted(sig_dt, side="right")
        if pos < len(idx):
            exec_map[idx[pos]] = wv
    w = {}
    rets = []
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = exec_map[dt]
            keys = set(nw) | set(w)
            c = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys) * COST
            w = nw
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        rets.append(r - c)
    return pd.Series(rets, index=idx).dropna()


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    vol_panel = load_volume([s for s in symbols if s in panel.columns])
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    print("==== band 敏感度（全期 2018-06~2026-12，单边成本 0.12%） ====")
    print("%-22s %8s %8s %7s %8s" % ("方案", "年化", "回撤", "夏普", "调仓次数"))
    lines = []
    for label, kw in [
        ("现版 二元开关", dict()),
        ("线性 band=0.015", dict(exposure="linear", band=0.015)),
        ("线性 band=0.02", dict(exposure="linear", band=0.02)),
        ("线性 band=0.03", dict(exposure="linear", band=0.03)),
        ("线性 band=0.04", dict(exposure="linear", band=0.04)),
        ("线性 band=0.05", dict(exposure="linear", band=0.05)),
        ("线性 band=0.06", dict(exposure="linear", band=0.06)),
        ("线性 band=0.08", dict(exposure="linear", band=0.08)),
        ("五档 band=0.02", dict(exposure="graded", band=0.02)),
        ("五档 band=0.03", dict(exposure="graded", band=0.03)),
        ("五档 band=0.04", dict(exposure="graded", band=0.04)),
        ("五档 band=0.05", dict(exposure="graded", band=0.05)),
    ]:
        r = run(panel, vol_panel, core, **kw)
        print("%-22s %6.1f%% %7.1f%% %7.2f %6d" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["switches"]))
        lines.append({"label": label, **{k: r[k] for k in ("cagr", "mdd", "sharpe", "calmar", "switches")}})

    print("\n==== 逐自然年收益 ====")
    yrs = {}
    for label, kw in [("现版", dict()), ("线性0.04", dict(exposure="linear", band=0.04)),
                      ("五档0.03", dict(exposure="graded", band=0.03))]:
        s = yearly(panel, core, **kw)
        yrs[label] = s.groupby(s.index.year).apply(lambda x: (1 + x).prod() - 1)
    df = pd.DataFrame(yrs) * 100
    print(df.round(1).to_string())

    payload = {"band_sweep": lines,
               "yearly": {k: {str(i): float(v) for i, v in s.items()} for k, s in yrs.items()}}
    with open(os.path.join(BASE, "backtest_v7.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v7.json")


if __name__ == "__main__":
    main()
