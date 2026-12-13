# coding=utf-8
"""第五轮：结构性改造，不再调参。

前三轮已经把参数空间翻了两遍（v3 24 组 + v4 14 组 + v5 12 组），再动
阈值只会过拟合。这轮只测四个"改逻辑"的方向，每个都有明确的理论理由：

  A 连续仓位   —— 40 周线是二元开关，要么满仓要么清空，在震荡市里反复
                  被打脸。改成按趋势强度给 0/25/50/75/100% 的暴露。
  B 双防守     —— 风控时只买国债，但股灾里黄金往往同时有效。改成国债
                  70% + 黄金 30%，看是否降低回撤而不牺牲年化。
  C 风险调整动量 —— 现在用原始涨幅打分，涨得猛但波动大的标的占便宜。
                  改成 r/vol，同样涨幅里选更稳的那只。
  D 量能确认   —— 缩量上涨的动量不可靠。要求近 20 日均量不低于 120 日
                  均量的 0.8 倍才可入选。

样本内 2018-06~2023-12 选，样本外 2024-01~2026-12 验。只有两段都不崩才算可用。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST, NAME

BASE = os.path.dirname(os.path.abspath(__file__))
BENCH = "SHSE.510300"
GOLD = "SHSE.518880"


def load_panel(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            print("SKIP", sym, NAME.get(sym, sym))
            continue
        s = df["close"]
        s = s[~s.index.duplicated(keep="last")]
        series[sym] = s
    panel = pd.concat(series, axis=1).sort_index()
    return panel[~panel.index.duplicated(keep="last")]


def load_volume(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            continue
        v = df["volume"]
        v = v[~v.index.duplicated(keep="last")]
        series[sym] = v
    return pd.concat(series, axis=1).sort_index()


def run(panel, vol_panel, eq_symbols, top_n=2, target_vol=0.22,
        exposure="binary", band=0.03, dual_defense=False,
        risk_adj=False, volume_filter=False, cost=COST):
    """exposure: binary（现版）| graded（0/25/50/75/100 五档）| linear（线性插值）"""
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    weekly = panel[eq_cols + [DEFENSIVE]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    hs = weekly[BENCH]
    hs_ma = hs.rolling(40).mean()

    if risk_adj:
        vol_w = weekly[eq_cols].pct_change().rolling(12).std()
        score = 0.4 * (mom_s / vol_w) + 0.6 * (mom_l / vol_w)
    else:
        score = 0.4 * mom_s + 0.6 * mom_l

    if volume_filter and vol_panel is not None:
        vol20 = vol_panel.resample("W-FRI").last().dropna(how="all").rolling(4).mean()
        vol120 = vol_panel.resample("W-FRI").last().dropna(how="all").rolling(24).mean()
        vq = (vol20 / vol120) >= 0.8
    else:
        vq = None

    daily = panel.pct_change()
    idx = list(daily.index)

    signals = {}
    for dt in weekly.index[14:]:
        if dt not in score.index:
            continue
        row = weekly.loc[dt]
        ratio = float(hs.loc[dt] / hs_ma.loc[dt]) - 1 if pd.notna(hs_ma.loc[dt]) else 0.0

        if exposure == "binary":
            off = ratio < 0
            k = 0.0 if off else 1.0
        elif exposure == "graded":
            if ratio >= band:
                k = 1.0
            elif ratio >= 0:
                k = 0.75
            elif ratio >= -band:
                k = 0.5
            elif ratio >= -2 * band:
                k = 0.25
            else:
                k = 0.0
        else:  # linear
            k = float(np.clip((ratio + band) / (2 * band), 0.0, 1.0))

        if k <= 0.0:
            if dual_defense:
                signals[dt] = {DEFENSIVE: 0.7, GOLD: 0.3}
            else:
                signals[dt] = {DEFENSIVE: 1.0}
            continue

        ok = (row[eq_cols] > ma.loc[dt, eq_cols]) & (mom_l.loc[dt, eq_cols] > 0)
        if vq is not None:
            ok = ok & vq.loc[dt, eq_cols].fillna(True)
        cand = score.loc[dt].reindex(eq_cols)[ok].dropna().sort_values(ascending=False)
        picked = list(cand.index[:top_n])
        if len(picked) < top_n and DEFENSIVE not in picked:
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

        # 权益部分按 k 缩放
        w_eq = {s: k * inv[s] / tot for s in picked}

        # 波动预算：只缩权益部分，别动补位的债券
        if len(picked) > 1:
            pos = panel.index.searchsorted(dt, side="right")
            sub = panel[picked].iloc[max(0, pos - 60):pos]
            if len(sub) > 20:
                cov = sub.pct_change().cov().values * 252
                vec = np.array([w_eq[s] for s in picked])
                pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                if pv > target_vol:
                    f = target_vol / pv
                    w_eq = {s: v * f for s, v in w_eq.items()}

        # 剩下的仓位补到防守资产
        w = dict(w_eq)
        rest = 1.0 - sum(w_eq.values())
        if rest > 1e-9:
            if dual_defense:
                w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + rest * 0.7
                w[GOLD] = w.get(GOLD, 0.0) + rest * 0.3
            else:
                w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + rest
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
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
            "calmar": float(cagr / abs(mdd)) if mdd else float("nan"),
            "switches": switches, "_ret": ret}


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    vol_panel = load_volume([s for s in symbols if s in panel.columns])
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    IS_END = "2023-12-31"
    is_panel = panel.loc[:IS_END]
    oos_panel = panel.loc["2023-12-01":]
    is_vol = vol_panel.loc[:IS_END]
    oos_vol = vol_panel.loc["2023-12-01":]

    cases = [
        ("现版（二元开关）", dict()),
        ("A1 分档 0/25/50/75/100（±3%）", dict(exposure="graded", band=0.03)),
        ("A2 分档（±2%）", dict(exposure="graded", band=0.02)),
        ("A3 分档（±5%）", dict(exposure="graded", band=0.05)),
        ("A4 线性仓位", dict(exposure="linear", band=0.04)),
        ("B1 国债70+黄金30（二元）", dict(dual_defense=True)),
        ("B2 国债70+黄金30（分档±3%）", dict(dual_defense=True, exposure="graded", band=0.03)),
        ("C1 风险调整动量", dict(risk_adj=True)),
        ("C2 风险调整 + 分档", dict(risk_adj=True, exposure="graded", band=0.03)),
        ("D1 量能确认", dict(volume_filter=True)),
        ("D2 量能确认 + 分档", dict(volume_filter=True, exposure="graded", band=0.03)),
        ("E 分档 + 黄金 + 风险调整", dict(exposure="graded", band=0.03, dual_defense=True, risk_adj=True)),
    ]

    rows = []
    print("%-30s %18s %18s" % ("方案", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    for label, kw in cases:
        a = run(is_panel, is_vol, core, **kw)
        b = run(oos_panel, oos_vol, core, **kw)
        rows.append((label, a, b))
        print("%-30s  %5.1f%%/%6.1f%%/%.2f   %5.1f%%/%6.1f%%/%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    def score(a, b):
        if a["cagr"] <= 0 or b["cagr"] <= 0:
            return -9
        return 0.5 * a["calmar"] + 0.5 * b["calmar"]

    rows.sort(key=lambda r: score(r[1], r[2]), reverse=True)
    print("\n==== 综合排序（两段 Calmar 均值） ====")
    for label, a, b in rows:
        print("%-30s 综合 %5.2f ｜ 内 %.1f%%/%.1f%% 外 %.1f%%/%.1f%%" % (
            label, score(a, b), a["cagr"] * 100, a["mdd"] * 100, b["cagr"] * 100, b["mdd"] * 100))

    payload = {
        "in_sample": ["2018-06", IS_END],
        "out_sample": ["2023-12", "2026-12"],
        "results": [{"label": l,
                     "is": {k: v for k, v in a.items()},
                     "oos": {k: v for k, v in b.items()},
                     "score": score(a, b)} for l, a, b in rows],
    }
    with open(os.path.join(BASE, "backtest_v6.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v6.json")


if __name__ == "__main__":
    main()
