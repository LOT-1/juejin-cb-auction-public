# -*- coding: utf-8 -*-
"""ETF 轮动策略升级版回测：在原始规则上逐项加装改进，横向对比。

改进候选：
1) 权重：等权 → 波动率倒数加权（风险平价近似）
2) 标的数：2 → 3
3) 大盘风控：40 周线 → 20 周线（更快止损）
4) 组合回撤保险：组合净值从峰值回撤超过阈值 → 清仓/减半
5) 目标波动率：按组合波动率缩放仓位（波动大时自动减仓）
6) 标的池：加入有色/煤炭/军工/银行/豆粕/原油/日经等低相关品种
7) 债券 ETF 只做防守位，不参与排名

输出 backtest_v2.json，便于后续对比与写入策略。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily

BASE = os.path.dirname(os.path.abspath(__file__))

POOL = [
    ("SHSE.510300", "沪深300"),
    ("SHSE.510500", "中证500"),
    ("SZSE.159915", "创业板"),
    ("SHSE.588000", "科创50"),
    ("SHSE.512100", "中证1000"),
    ("SHSE.518880", "黄金"),
    ("SHSE.513100", "纳指"),
    ("SHSE.513050", "中概互联"),
    ("SZSE.159920", "恒生"),
    ("SHSE.512880", "证券"),
    ("SHSE.512480", "半导体"),
    ("SHSE.515030", "新能源车"),
    ("SHSE.510880", "红利"),
    ("SHSE.512690", "酒"),
    ("SHSE.512010", "医药"),
    ("SHSE.512400", "有色"),
    ("SHSE.515220", "煤炭"),
    ("SHSE.512660", "军工"),
    ("SHSE.512800", "银行"),
    ("SZSE.159985", "豆粕"),
    ("SHSE.513520", "日经"),
    ("SHSE.513030", "德国"),
]

BONDS = [("SHSE.511260", "十年国债"), ("SHSE.511010", "国债"), ("SHSE.511880", "银华日利")]
DEFENSIVE = "SHSE.511260"

NAME = dict(POOL + BONDS)
COST = 0.0012


def load_panel(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            print("SKIP", sym, NAME.get(sym, sym))
            continue
        series[sym] = df["close"]
    return pd.concat(series, axis=1).sort_index()


def weighted_vol(panel, weights, lookback=60):
    """用过去 lookback 日收益协方差估算组合年化波动"""
    rets = panel.pct_change().iloc[-lookback:]
    cov = rets.cov().values * 252
    w = np.array([weights.get(c, 0.0) for c in panel.columns])
    var = float(w @ cov @ w)
    return math.sqrt(max(var, 1e-8))


def run(panel, eq_symbols, top_n=2, weight="equal", regime_ma=40,
        dd_stop=None, dd_scale=0.0, target_vol=None, bond_in_pool=False,
        mom_short=4, mom_long=12, exposure=1.0, cost=COST):
    cols = [c for c in panel.columns]
    eq_cols = [c for c in eq_symbols if c in cols]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(mom_short)
    mom_l = weekly.pct_change(mom_long)
    ma = weekly.rolling(mom_long).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs = weekly["SHSE.510300"]
    hs_ma = hs.rolling(regime_ma).mean() if regime_ma else None
    vol60 = panel[eq_cols].pct_change().rolling(60).std().resample("W-FRI").last().dropna(how="all")

    daily = panel.pct_change()
    idx = list(daily.index)

    # 每周信号 → 下一交易日执行
    signals = {}
    for dt in weekly.index[mom_long + 2:]:
        if dt not in score.index:
            continue
        row = weekly.loc[dt]
        off = False
        if regime_ma:
            off = bool(hs.loc[dt] < hs_ma.loc[dt])
        if off:
            syms = [DEFENSIVE]
        else:
            ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & mom_l.loc[dt, eq_cols].notna()
            ok &= (mom_l.loc[dt, eq_cols] > 0)
            cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
            cand = cand[[s for s in cand.index if s in eq_cols]]
            syms = list(cand.index[:top_n])
            if not bond_in_pool and DEFENSIVE in syms:
                syms = [s for s in syms if s != DEFENSIVE][:top_n]
            if len(syms) < top_n and DEFENSIVE not in syms:
                syms.append(DEFENSIVE)

        w = {}
        if syms:
            if weight == "equal":
                for s in syms:
                    w[s] = exposure / len(syms)
            elif weight == "invvol":
                vs = {}
                for s in syms:
                    v = vol60.loc[dt, s] if s in vol60.columns else np.nan
                    vs[s] = float(v) if pd.notna(v) and v > 0 else 0.02
                inv = {s: 1.0 / v for s, v in vs.items()}
                tot = sum(inv.values())
                for s in syms:
                    w[s] = exposure * inv[s] / tot
                # 单标的上限 65%，超出部分给其余标的
                cap = 0.65 * exposure
                over = sum(max(0.0, w[s] - cap) for s in syms)
                if over > 0:
                    for s in syms:
                        w[s] = min(w[s], cap)
                    rest = [s for s in syms if w[s] < cap]
                    base = sum(w[s] for s in rest)
                    for s in rest:
                        w[s] += over * (w[s] / base if base > 0 else 1.0 / len(rest))
            if target_vol:
                sub = panel[[s for s in syms]]
                pv = weighted_vol(sub, w, 60) if len(syms) > 0 else 0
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
    equity = 1.0
    peak = 1.0
    rets, trade_days = [], 0
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = dict(exec_map[dt])
            # 组合回撤保险：净值从峰值回撤超过阈值，仓位打折
            if dd_stop and (equity / peak - 1.0) < -dd_stop:
                nw = {s: v * dd_scale for s, v in nw.items() if v * dd_scale > 1e-6}
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if turnover > 1e-9:
                trade_days += 1
            c = turnover * cost
            w = nw
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        r -= c
        equity *= (1 + r)
        peak = max(peak, equity)
        rets.append(r)

    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    downside = ret[ret < 0].std()
    sortino = float(ret.mean() / downside * math.sqrt(252)) if downside and downside > 0 else float("nan")
    calmar = cagr / abs(mdd) if mdd else float("nan")
    ann = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    # 分段稳健性
    half = ret.index[len(ret) // 2]
    seg1 = ret[ret.index < half]
    seg2 = ret[ret.index >= half]

    def seg_stat(s):
        e = (1 + s).cumprod()
        yr = (s.index[-1] - s.index[0]).days / 365.25
        return round(float(e.iloc[-1] ** (1 / yr) - 1), 4), round(float((e / e.cummax() - 1).min()), 4)

    return {
        "cagr": round(float(cagr), 4),
        "max_drawdown": round(mdd, 4),
        "sharpe": round(sharpe, 3),
        "sortino": round(sortino, 3),
        "calmar": round(float(calmar), 3),
        "trade_days": trade_days,
        "annual": {str(k): round(float(v), 4) for k, v in ann.items()},
        "seg1": seg_stat(seg1),
        "seg2": seg_stat(seg2),
        "equity": {d.strftime("%Y-%m-%d"): round(float(v), 4) for d, v in eq.items()},
    }


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    print("PANEL", panel.shape, panel.index[0].date(), panel.index[-1].date())
    all_eq = [s for s, _ in POOL if s in panel.columns]
    core_eq = [s for s, _ in POOL[:15] if s in panel.columns]  # 原来的 15 只权益

    variants = [
        ("①原版：双标的·等权·40周线", dict(eq_symbols=core_eq, top_n=2, weight="equal", regime_ma=40)),
        ("②双标的·波动率加权·40周线", dict(eq_symbols=core_eq, top_n=2, weight="invvol", regime_ma=40)),
        ("③三标的·等权·40周线", dict(eq_symbols=core_eq, top_n=3, weight="equal", regime_ma=40)),
        ("④三标的·波动率加权·40周线", dict(eq_symbols=core_eq, top_n=3, weight="invvol", regime_ma=40)),
        ("⑤双标的·等权·20周线", dict(eq_symbols=core_eq, top_n=2, weight="equal", regime_ma=20)),
        ("⑥双标的·波动率加权·20周线", dict(eq_symbols=core_eq, top_n=2, weight="invvol", regime_ma=20)),
        ("⑦双标的·等权·40周线+回撤8%清仓", dict(eq_symbols=core_eq, top_n=2, weight="equal", regime_ma=40,
                                          dd_stop=0.08, dd_scale=0.0)),
        ("⑧双标的·波动率加权+回撤8%减半", dict(eq_symbols=core_eq, top_n=2, weight="invvol", regime_ma=40,
                                        dd_stop=0.08, dd_scale=0.5)),
        ("⑨扩展池·双标的·等权·40周线", dict(eq_symbols=all_eq, top_n=2, weight="equal", regime_ma=40)),
        ("⑩扩展池·双标的·波动率加权·40周线", dict(eq_symbols=all_eq, top_n=2, weight="invvol", regime_ma=40)),
        ("⑪扩展池·三标的·波动率加权·40周线", dict(eq_symbols=all_eq, top_n=3, weight="invvol", regime_ma=40)),
        ("⑫扩展池·三标的·波动率加权·20周线", dict(eq_symbols=all_eq, top_n=3, weight="invvol", regime_ma=20)),
        ("⑬扩展池·双标的·波动率加权·目标波动15%", dict(eq_symbols=all_eq, top_n=2, weight="invvol", regime_ma=40,
                                            target_vol=0.15)),
        ("⑭扩展池·三标的·波动率加权·目标波动15%", dict(eq_symbols=all_eq, top_n=3, weight="invvol", regime_ma=40,
                                            target_vol=0.15)),
        ("⑮扩展池·三标的·波动率加权·20周线·回撤10%减半", dict(eq_symbols=all_eq, top_n=3, weight="invvol",
                                                regime_ma=20, dd_stop=0.10, dd_scale=0.5)),
    ]

    results = []
    for label, kw in variants:
        r = run(panel, **kw)
        r["label"] = label
        results.append(r)
        print("%-34s CAGR %6.2f%%  MDD %6.2f%%  Sharpe %.2f  Sortino %.2f  Calmar %.2f  trades %d" % (
            label, r["cagr"] * 100, r["max_drawdown"] * 100, r["sharpe"], r["sortino"], r["calmar"], r["trade_days"]))

    bench = panel["SHSE.510300"].pct_change().dropna()
    beq = (1 + bench).cumprod()
    byr = (bench.index[-1] - bench.index[0]).days / 365.25
    bench_info = {
        "cagr": round(float(beq.iloc[-1] ** (1 / byr) - 1), 4),
        "max_drawdown": round(float((beq / beq.cummax() - 1).min()), 4),
    }
    print("BENCH", bench_info)

    # 评分：Calmar 为主，回撤超过 30% 打折，要求两段都不亏太多
    def score(r):
        s = r["calmar"]
        if r["max_drawdown"] < -0.30:
            s *= 0.7
        if min(r["seg1"][0], r["seg2"][0]) < 0:
            s *= 0.85
        return s

    best = max(results, key=score)
    print("BEST", best["label"], best["cagr"], best["max_drawdown"], best["calmar"])

    payload = {
        "period": [panel.index[0].strftime("%Y-%m-%d"), panel.index[-1].strftime("%Y-%m-%d")],
        "benchmark": bench_info,
        "variants": [{k: v for k, v in r.items() if k != "equity"} for r in results],
        "equity": {r["label"]: r["equity"] for r in results if r["label"] in (best["label"], results[0]["label"])},
        "best": best["label"],
        "pool": [{"symbol": s, "name": n} for s, n in POOL + BONDS],
    }
    with open(os.path.join(BASE, "backtest_v2.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("SAVED backtest_v2.json")


if __name__ == "__main__":
    main()
