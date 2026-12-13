# coding=utf-8
"""第九轮：账户自身回撤闸门。

前八轮所有风控都挂在外生变量上——沪深300 跌破 40 周线就撤、从 60 日高点
回撤 10% 就撤。但账户自己的净值跌破多少，从来没人管。

这两件事不一样。指数在 40 周线附近来回拉锯时，策略会反复"买在高点、卖在
低点"，每一轮都亏一点手续费和滑点，指数却还在原地。这种钝刀割肉的损耗，
外生风控完全看不见，只有自己的净值知道。

所以这轮测：账户净值从历史高点回撤超过 X% 就强制离场（全仓国债），
等净值收复到回撤幅度的一半再重新进场。

这是趋势跟踪里对"自身权益曲线"做择时的经典做法，和价格择时是两回事。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST
from backtest_v6 import load_panel, load_volume
from backtest_v8 import run_async

BASE = os.path.dirname(os.path.abspath(__file__))
BENCH = "SHSE.510300"


def run_dd_guard(panel, eq_symbols, brake=0.12, release=0.5, target_vol=0.22, cost=COST):
    """brake: 净值从峰值回撤多少就停手；release: 回撤收敛到 brake*release 以内才恢复。"""
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    hs = weekly[BENCH]
    hs_ma = hs.rolling(40).mean()

    score = 0.4 * mom_s + 0.6 * mom_l
    daily = panel.pct_change()
    idx = list(daily.index)

    # 先跑一遍基础信号（现版逻辑）
    base = {}
    for dt in weekly.index[14:]:
        row = weekly.loc[dt]
        ratio = float(hs.loc[dt] / hs_ma.loc[dt]) - 1 if pd.notna(hs_ma.loc[dt]) else 0.0
        if ratio < 0:
            base[dt] = {DEFENSIVE: 1.0}
            continue
        ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
        cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
        picked = list(cand.index[:2])
        if len(picked) < 2 and DEFENSIVE not in picked:
            picked.append(DEFENSIVE)
        if not picked:
            base[dt] = {DEFENSIVE: 1.0}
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
        base[dt] = w

    # 逐日推进，同时跟踪账户净值峰值
    exec_map = {}
    for sig_dt, wv in base.items():
        pos = daily.index.searchsorted(sig_dt, side="right")
        if pos < len(idx):
            exec_map[idx[pos]] = wv

    w = {}
    equity = 1.0
    peak = 1.0
    halted = False
    halted_days = 0
    rets = []
    for dt in idx:
        c = 0.0
        target = exec_map.get(dt)
        if target is not None:
            # 闸门生效时，把权益仓位全部换成国债
            if halted:
                target = {DEFENSIVE: 1.0}
            keys = set(target) | set(w)
            c = sum(abs(target.get(k, 0.0) - w.get(k, 0.0)) for k in keys) * cost
            w = target

        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        r -= c
        rets.append(r)
        equity *= (1 + r)
        peak = max(peak, equity)
        dd = equity / peak - 1

        if not halted and dd <= -brake:
            halted = True
        elif halted:
            halted_days += 1
            if dd > -brake * release:
                halted = False

    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252))
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
            "calmar": float(cagr / abs(mdd)), "halted_days": halted_days, "_ret": ret,
            "halted": halted}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    vol_panel = load_volume([s for s in symbols if s in panel.columns])
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS_END = "2023-12-31"

    cases = [("现版（无账户闸门）", dict(brake=9.99, release=0.5))]
    for brake in (0.08, 0.10, 0.12, 0.15, 0.20):
        cases.append(("闸门 {:.0f}%".format(brake * 100), dict(brake=brake)))
    cases.append(("闸门 12% 半量恢复", dict(brake=0.12, release=0.5)))
    cases.append(("闸门 12% 需创新高", dict(brake=0.12, release=0.0)))

    print("%-22s %18s %18s" % ("方案", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    rows = []
    for label, kw in cases:
        a = run_dd_guard(panel.loc[:IS_END], core, **kw)
        b = run_dd_guard(panel.loc["2023-12-01":], core, **kw)
        rows.append((label, a, b, kw))
        print("%-22s  %5.1f%%/%6.1f%%/%.2f   %5.1f%%/%6.1f%%/%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 全期 ====")
    print("%-22s %7s %7s %7s %8s   %s" % ("方案", "年化", "回撤", "夏普", "停手天数", "逐年"))
    years = {}
    for label, _, _, kw in rows:
        r = run_dd_guard(panel, core, **kw)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        years[label] = y
        print("%-22s %6.1f%% %6.1f%% %7.2f %8d   %s" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["halted_days"],
            " ".join("%d:%.0f%%" % (i, v * 100) for i, v in y.items())))

    payload = {
        "is_end": IS_END,
        "cases": [{"label": l, "is": {k: v for k, v in a.items() if k != "_ret"},
                   "oos": {k: v for k, v in b.items() if k != "_ret"}} for l, a, b, _ in rows],
        "yearly": {k: {str(i): float(v) for i, v in s.items()} for k, s in years.items()},
    }
    with open(os.path.join(BASE, "backtest_v9.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v9.json")


if __name__ == "__main__":
    main()
