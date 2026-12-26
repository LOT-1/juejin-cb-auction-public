# coding=utf-8
"""组合层风险模型：收益统计、相关性、风险贡献、风险平价、波动率目标与压力测试。

输入为宽表 CSV：date,sleeve_a,sleeve_b,...；收益为小数（0.01 表示 1%）。
本模块只做风险计算，不修改生产策略、账户、参数或调度。
"""
from __future__ import print_function

import argparse
import io
import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

TRADING_DAYS = 252.0


def _finite(x):
    try:
        v = float(x)
    except Exception:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def load_returns(path, fill_missing=0.0):
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.sort_values("date").set_index("date")
    df = df.apply(pd.to_numeric, errors="coerce")
    if fill_missing is not None:
        df = df.fillna(float(fill_missing))
    df = df.dropna(how="any")
    return df


def performance_stats(r, periods=TRADING_DAYS):
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    n = int(len(r))
    if n < 2:
        return {"n": n}
    eq = np.cumprod(1.0 + r)
    total = float(eq[-1] - 1.0)
    years = n / periods
    if eq[-1] > 0 and years > 0:
        cagr = float(eq[-1] ** (1.0 / years) - 1.0)
    else:
        cagr = -1.0
    ann_mean = float(np.mean(r) * periods)
    ann_vol = float(np.std(r, ddof=1) * math.sqrt(periods))
    sharpe = ann_mean / ann_vol if ann_vol > 0 else None
    neg = r[r < 0]
    downside_vol = float(np.std(neg, ddof=1) * math.sqrt(periods)) if len(neg) > 1 else 0.0
    sortino = ann_mean / downside_vol if downside_vol > 0 else None
    peak = np.maximum.accumulate(eq)
    dd = eq / peak - 1.0
    mdd = float(np.min(dd))
    calmar = cagr / abs(mdd) if mdd < 0 else None
    var95 = float(np.percentile(r, 5))
    tail = r[r <= var95]
    cvar95 = float(np.mean(tail)) if len(tail) else var95
    return {
        "n": n,
        "total_return": _finite(total),
        "cagr": _finite(cagr),
        "ann_mean": _finite(ann_mean),
        "ann_vol": _finite(ann_vol),
        "sharpe": _finite(sharpe),
        "sortino": _finite(sortino),
        "max_drawdown": _finite(mdd),
        "calmar": _finite(calmar),
        "var95": _finite(var95),
        "cvar95": _finite(cvar95),
        "worst_day": _finite(np.min(r)),
        "best_day": _finite(np.max(r)),
        "positive_day_rate": _finite(np.mean(r > 0)),
        "skew": _finite(pd.Series(r).skew()),
        "kurtosis": _finite(pd.Series(r).kurt()),
    }


def annual_cov(ret_df, shrink=0.1):
    x = ret_df.values.astype(float)
    n_assets = x.shape[1]
    if n_assets == 1:
        cov = np.array([[np.var(x[:, 0], ddof=1)]])
    else:
        cov = np.cov(x, rowvar=False, ddof=1)
    cov = np.atleast_2d(cov)
    target = np.diag(np.diag(cov))
    s = max(0.0, min(1.0, float(shrink)))
    cov = (1.0 - s) * cov + s * target
    cov = cov * TRADING_DAYS
    vals, vecs = np.linalg.eigh(cov)
    vals = np.clip(vals, 1e-12, None)
    cov = vecs @ np.diag(vals) @ vecs.T
    cov = 0.5 * (cov + cov.T)
    return pd.DataFrame(cov, index=ret_df.columns, columns=ret_df.columns)


def risk_contributions(weights, cov):
    w = np.asarray(weights, dtype=float)
    c = cov.values if hasattr(cov, "values") else np.asarray(cov, dtype=float)
    port_var = float(w @ c @ w)
    port_vol = math.sqrt(max(port_var, 1e-18))
    marginal = c @ w / port_vol
    total = w * marginal
    pct = total / port_vol
    return {
        "portfolio_vol": _finite(port_vol),
        "marginal": [_finite(v) for v in marginal],
        "total": [_finite(v) for v in total],
        "pct": [_finite(v) for v in pct],
    }


def _risk_parity_core(c, b=None):
    c = np.atleast_2d(np.asarray(c, dtype=float))
    n = c.shape[0]
    if b is None:
        b = np.ones(n) / n
    w = 1.0 / np.sqrt(np.maximum(np.diag(c), 1e-12))
    for _ in range(10000):
        old = w.copy()
        for i in range(n):
            a = float(c[i, i])
            if a <= 0:
                continue
            cross = float(c[i] @ w - a * w[i])
            wi = (-cross + math.sqrt(max(cross * cross + 4.0 * a * b[i], 0.0))) / (2.0 * a)
            w[i] = max(wi, 1e-12)
        if np.max(np.abs(w - old)) < 1e-12 * max(1.0, float(np.max(w))):
            break
    return w / w.sum()


def risk_parity_weights(cov, max_weight=1.0, min_weight=0.0):
    c = cov.values if hasattr(cov, "values") else np.asarray(cov, dtype=float)
    c = np.atleast_2d(c).astype(float)
    n = c.shape[0]
    if n == 1:
        return np.array([1.0])
    if max_weight * n < 1.0 - 1e-12:
        raise ValueError("max_weight 不可行：n * max_weight 必须不小于 1")
    w = _risk_parity_core(c)
    if np.max(w) <= max_weight + 1e-10 and np.min(w) >= min_weight - 1e-10:
        w = np.maximum(w, min_weight)
        return w / w.sum()

    # 有约束时直接解风险贡献相等问题；失败再退回截断归一。
    try:
        from scipy.optimize import minimize

        def rc(w):
            var = max(float(w @ c @ w), 1e-18)
            return w * (c @ w) / var

        cons = [{"type": "eq", "fun": lambda x: float(np.sum(x) - 1.0)}]
        for i in range(1, n):
            cons.append({"type": "eq", "fun": lambda x, i=i: float(rc(x)[i] - rc(x)[0])})
        x0 = np.clip(w, max(min_weight, 1e-9), max_weight)
        x0 = x0 / x0.sum()
        bounds = [(max(min_weight, 1e-9), max_weight) for _ in range(n)]
        res = minimize(lambda x: float(x @ c @ x), x0, method="SLSQP",
                       bounds=bounds, constraints=cons,
                       options={"maxiter": 2000, "ftol": 1e-14})
        if res.success and abs(float(np.sum(res.x)) - 1.0) < 1e-6:
            return np.maximum(res.x, 0.0) / np.sum(np.maximum(res.x, 0.0))
    except Exception:
        pass

    for _ in range(200):
        w = np.minimum(np.maximum(w, min_weight), max_weight)
        gap = 1.0 - w.sum()
        if abs(gap) <= 1e-12:
            break
        free = (w < max_weight - 1e-12) if gap > 0 else (w > max(min_weight, 1e-12) + 1e-12)
        if not np.any(free):
            break
        w[free] += gap * w[free] / w[free].sum()
    w = np.maximum(w, min_weight)
    return w / w.sum()


def target_vol_weights(weights, cov, target_vol=0.10, max_leverage=1.0):
    w = np.asarray(weights, dtype=float)
    c = cov.values if hasattr(cov, "values") else np.asarray(cov, dtype=float)
    vol = math.sqrt(max(float(w @ c @ w), 1e-18))
    scale = min(float(max_leverage), float(target_vol) / vol) if vol > 0 else 0.0
    scaled = w * scale
    return {
        "ex_ante_vol": _finite(vol),
        "scale": _finite(scale),
        "weights": [_finite(v) for v in scaled],
        "gross_exposure": _finite(scaled.sum()),
        "cash_weight": _finite(1.0 - scaled.sum()),
    }


def _fmt_date(x):
    return x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)


def _worst_window(eq, h):
    if len(eq) <= h:
        return None
    roll = eq / eq.shift(h) - 1.0
    idx = roll.idxmin()
    return {"return": _finite(roll.loc[idx]), "end": _fmt_date(idx)}


def stress_tests(ret_df, weights, shock_map=None):
    w = np.asarray(weights, dtype=float)
    port = ret_df.values @ w
    s = pd.Series(port, index=ret_df.index)
    eq = (1.0 + s).cumprod()
    out = {}
    for h in (1, 5, 10, 20):
        out["worst_%dd" % h] = _worst_window(eq, h)
    vols = ret_df.std(ddof=1) * math.sqrt(TRADING_DAYS)
    corr1_vol = float(np.sum(w * vols.values))
    out["corr_one_vol"] = _finite(corr1_vol)
    out["corr_one_1d_var95"] = _finite(-1.645 * corr1_vol / math.sqrt(TRADING_DAYS))
    out["concentration_hhi"] = _finite(float(np.sum(w * w)))
    out["effective_n"] = _finite(1.0 / max(float(np.sum(w * w)), 1e-18))
    if shock_map:
        labels = list(ret_df.columns)
        missing = [k for k in shock_map if k not in labels]
        if missing:
            raise ValueError("shock_map 含未知 sleeve: %s" % ",".join(missing))
        sr = sum(float(w[i]) * float(shock_map.get(labels[i], 0.0)) for i in range(len(labels)))
        out["scenario"] = {"shocks": dict(shock_map), "portfolio_return": _finite(sr)}
    return out


def build_report(ret_df, weights=None, target_vol=0.10, max_leverage=1.0,
                 shrink=0.1, shock_map=None):
    if ret_df.empty or ret_df.shape[1] == 0:
        raise ValueError("收益表为空")
    labels = list(ret_df.columns)
    n = len(labels)
    if weights is None:
        w = np.ones(n) / n
        weights_input_sum = 1.0
    else:
        w = np.asarray(weights, dtype=float)
        if len(w) != n:
            raise ValueError("weights 长度 %d 与资产数 %d 不一致" % (len(w), n))
        weights_input_sum = float(w.sum())
        if weights_input_sum <= 0:
            raise ValueError("weights 之和必须为正")
        w = w / weights_input_sum
    cov = annual_cov(ret_df, shrink=shrink)
    corr = ret_df.corr()
    port_ret = ret_df.values @ w
    rp = risk_parity_weights(cov)
    report = {
        "meta": {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "start": _fmt_date(ret_df.index[0]),
            "end": _fmt_date(ret_df.index[-1]),
            "n_days": int(len(ret_df)),
            "sleeves": labels,
            "weights_input_sum": weights_input_sum,
            "cov_shrinkage": float(shrink),
            "target_vol": float(target_vol),
        },
        "metrics": {
            "portfolio_current": performance_stats(port_ret),
            "portfolio_risk_parity": performance_stats(ret_df.values @ rp),
            "sleeves": {col: performance_stats(ret_df[col].values) for col in labels},
        },
        "correlation": {col: {k: _finite(v) for k, v in row.items()} for col, row in corr.iterrows()},
        "average_pairwise_correlation": _finite(
            float((corr.values.sum() - n) / max(n * (n - 1), 1))),
        "current": {
            "weights": [_finite(v) for v in w],
            "risk": risk_contributions(w, cov),
            "vol_target": target_vol_weights(w, cov, target_vol, max_leverage),
        },
        "risk_parity": {
            "weights": [_finite(v) for v in rp],
            "risk": risk_contributions(rp, cov),
            "vol_target": target_vol_weights(rp, cov, target_vol, max_leverage),
        },
        "stress": stress_tests(ret_df, w, shock_map=shock_map),
    }
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="组合层风险模型")
    ap.add_argument("--returns", required=True, help="宽表 CSV：date,sleeve_a,sleeve_b,...")
    ap.add_argument("--weights", default="", help="逗号分隔权重，缺省等权")
    ap.add_argument("--target-vol", type=float, default=0.10)
    ap.add_argument("--max-leverage", type=float, default=1.0)
    ap.add_argument("--shrink", type=float, default=0.1)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    df = load_returns(args.returns)
    weights = None
    if args.weights.strip():
        weights = [float(x) for x in args.weights.split(",")]
    rep = build_report(df, weights=weights, target_vol=args.target_vol,
                       max_leverage=args.max_leverage, shrink=args.shrink)
    txt = json.dumps(rep, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt + "\n")
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())