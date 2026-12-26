# coding=utf-8
"""执行质量、平方根冲击校准与容量曲线。

输入成交流水 CSV，至少包含：
date,strategy,symbol,side,signal_price,fill_price,filled_qty
可选列：
order_qty,adv20,vol20,decision_price,fees_bp

口径：
- side: buy/sell，或 买/卖。
- slippage_bps 为正表示相对 signal_price 变差（买入更高、卖出更低）。
- delay_bps 为正表示 decision_price 到 signal_price 的不利变动。
- participation = filled_qty / adv20，要求同一单位（股）。
- vol20 为日波动率小数；若大于 1 则按百分数处理并除以 100。
"""
from __future__ import print_function

import argparse
import io
import json
import math
import sys
from datetime import datetime

import numpy as np
import pandas as pd

DEFAULT_ALPHA = 0.60


def _finite(x):
    try:
        v = float(x)
    except Exception:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def _norm_side(x):
    s = str(x).strip().lower()
    if s in ("buy", "b", "买", "买入", "long", "1"):
        return "buy"
    if s in ("sell", "s", "卖", "卖出", "short", "-1"):
        return "sell"
    raise ValueError("未知 side: %r" % x)


def prepare_fills(df):
    req = ["date", "strategy", "symbol", "side", "signal_price", "fill_price", "filled_qty"]
    missing = [c for c in req if c not in df.columns]
    if missing:
        raise ValueError("成交流水缺少列: %s" % ",".join(missing))
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"])
    d["side"] = d["side"].map(_norm_side)
    for col in ["signal_price", "fill_price", "filled_qty", "order_qty",
                "adv20", "vol20", "decision_price", "fees_bp"]:
        if col in d.columns:
            d[col] = pd.to_numeric(d[col], errors="coerce")
        else:
            d[col] = np.nan
    d = d[d["signal_price"] > 0]
    d = d[d["fill_price"] > 0]
    d = d.dropna(subset=["signal_price", "fill_price", "filled_qty"])
    sign = np.where(d["side"].values == "buy", 1.0, -1.0)
    d["side_sign"] = sign
    d["slippage_bps"] = (d["fill_price"] - d["signal_price"]) / d["signal_price"] * 10000.0 * sign
    if d["decision_price"].notna().any():
        d["delay_bps"] = ((d["signal_price"] - d["decision_price"]) /
                          d["decision_price"] * 10000.0 * sign).fillna(0.0)
    else:
        d["delay_bps"] = 0.0
    d["fees_bp"] = d["fees_bp"].fillna(0.0)
    d["total_bps"] = d["slippage_bps"] + d["delay_bps"] + d["fees_bp"]
    if "order_qty" in d.columns and d["order_qty"].notna().any():
        d["fill_rate"] = (d["filled_qty"] / d["order_qty"]).clip(upper=1.0)
    else:
        d["fill_rate"] = 1.0
    if "adv20" in d.columns and d["adv20"].notna().any():
        d["participation"] = d["filled_qty"] / d["adv20"].replace(0, np.nan)
    else:
        d["participation"] = np.nan
    if "vol20" in d.columns and d["vol20"].notna().any():
        v = d["vol20"].astype(float)
        d["sigma_daily"] = np.where(v > 1.0, v / 100.0, v)
    else:
        d["sigma_daily"] = np.nan
    d["notional"] = d["filled_qty"] * d["fill_price"]
    return d


def _weighted_mean(values, weights):
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    mask = np.isfinite(values) & np.isfinite(weights)
    if not np.any(mask):
        return None
    w = weights[mask]
    if w.sum() <= 0:
        return _finite(np.mean(values[mask]))
    return _finite(np.sum(values[mask] * w) / w.sum())


def summarize_group(g):
    n = int(len(g))
    if n == 0:
        return {}
    total_notional = float(g["notional"].sum())
    return {
        "n": n,
        "days": int(g["date"].nunique()),
        "total_notional": _finite(total_notional),
        "avg_notional": _finite(g["notional"].mean()),
        "fill_rate_mean": _finite(g["fill_rate"].mean()),
        "slippage_bps_mean": _finite(g["slippage_bps"].mean()),
        "slippage_bps_median": _finite(g["slippage_bps"].median()),
        "slippage_bps_p90": _finite(g["slippage_bps"].quantile(0.90)),
        "slippage_bps_weighted": _weighted_mean(g["slippage_bps"], g["notional"]),
        "delay_bps_weighted": _weighted_mean(g["delay_bps"], g["notional"]),
        "total_bps_weighted": _weighted_mean(g["total_bps"], g["notional"]),
        "participation_weighted": _weighted_mean(g["participation"], g["notional"]),
        "participation_median": _finite(g["participation"].median()),
    }


def summarize(df):
    out = {"overall": summarize_group(df), "by_strategy": {}}
    for name, g in df.groupby("strategy"):
        out["by_strategy"][str(name)] = summarize_group(g)
    return out


def calibrate_impact(df):
    valid = df.dropna(subset=["participation", "sigma_daily", "slippage_bps"]).copy()
    valid = valid[(valid["participation"] > 0) & (valid["sigma_daily"] > 0)]
    n = int(len(valid))
    if n < 5:
        return {
            "calibrated": False,
            "n": n,
            "alpha": DEFAULT_ALPHA,
            "alpha_bps": DEFAULT_ALPHA * 10000.0,
            "intercept_bps": 0.0,
            "r2": None,
            "reason": "有效成交少于 5 笔，使用平方根冲击默认系数 %.2f" % DEFAULT_ALPHA,
        }
    x = valid["sigma_daily"].values * np.sqrt(valid["participation"].values)
    y = valid["slippage_bps"].values
    xmat = np.column_stack([np.ones(n), x])
    coef = np.linalg.lstsq(xmat, y, rcond=None)[0]
    pred = xmat @ coef
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else None
    return {
        "calibrated": True,
        "n": n,
        "alpha": _finite(coef[1] / 10000.0),
        "alpha_bps": _finite(coef[1]),
        "intercept_bps": _finite(coef[0]),
        "r2": _finite(r2),
        "median_sigma_daily": _finite(valid["sigma_daily"].median()),
        "median_participation": _finite(valid["participation"].median()),
    }


def _predict_bps(model, p, sigma):
    # 冲击以价格比例计：alpha * sigma * sqrt(p)，换算为 bp 需乘 10000。
    return (float(model.get("intercept_bps") or 0.0)
            + float(model.get("alpha") or 0.0) * 10000.0 * float(sigma)
            * math.sqrt(max(float(p), 0.0)))


def capacity_group(g, model, target_participation=0.02, gross_edge_bp=None):
    n_days = max(int(g["date"].nunique()), 1)
    total_notional = float(g["notional"].sum())
    avg_daily_notional = total_notional / n_days
    obs_p = _weighted_mean(g["participation"], g["notional"])
    adv_med = _finite(g["adv20"].median()) if g["adv20"].notna().any() else None
    avg_price = _finite(_weighted_mean(g["fill_price"], g["notional"]))
    adv_notional = adv_med * avg_price if (adv_med is not None and avg_price is not None) else None
    trades_per_day = float(len(g)) / n_days
    sigma = _finite(g["sigma_daily"].median()) if g["sigma_daily"].notna().any() else None
    if sigma is None:
        sigma = float(model.get("median_sigma_daily") or 0.015)

    cap_obs = None
    if obs_p and obs_p > 0:
        cap_obs = avg_daily_notional * float(target_participation) / float(obs_p)
    cap_adv = None
    if adv_notional is not None:
        cap_adv = adv_notional * float(target_participation) * trades_per_day
    capacity = cap_obs if cap_obs is not None else cap_adv

    predicted = _predict_bps(model, target_participation, sigma)
    out = {
        "n_trades": int(len(g)),
        "n_days": n_days,
        "avg_daily_notional_observed": _finite(avg_daily_notional),
        "observed_participation_weighted": _finite(obs_p),
        "median_adv": adv_med,
        "avg_price": avg_price,
        "median_adv_notional": _finite(adv_notional),
        "trades_per_day": _finite(trades_per_day),
        "target_participation": float(target_participation),
        "predicted_cost_bps": _finite(predicted),
        "capacity_observed_scaling": _finite(cap_obs),
        "capacity_adv_estimate": _finite(cap_adv),
        "capacity_conservative": _finite(min([x for x in (cap_obs, cap_adv) if x is not None])) if (cap_obs is not None or cap_adv is not None) else None,
    }
    if gross_edge_bp is not None:
        alpha = float(model.get("alpha") or 0.0)
        intercept = float(model.get("intercept_bps") or 0.0)
        p_star = 0.0
        if alpha > 0:
            # gross_edge_bp 与 intercept 以 bp 计，alpha 为价格比例系数，需乘 10000。
            x = (float(gross_edge_bp) - intercept) / (alpha * 10000.0)
            if x > 0:
                p_star = (x / max(sigma, 1e-12)) ** 2
        cap_be = None
        if p_star > 0:
            if obs_p and obs_p > 0:
                cap_be = avg_daily_notional * p_star / float(obs_p)
            elif adv_notional is not None:
                cap_be = adv_notional * p_star * trades_per_day
        out["gross_edge_bp"] = float(gross_edge_bp)
        out["break_even_participation"] = _finite(p_star)
        out["capacity_at_zero_net_edge"] = _finite(cap_be)
        out["net_edge_bps_at_target"] = _finite(float(gross_edge_bp) - predicted)

    curve = []
    for p in (0.001, 0.0025, 0.005, 0.01, 0.02, 0.05, 0.10):
        cost = _predict_bps(model, p, sigma)
        cap = (avg_daily_notional * p / float(obs_p)) if (obs_p and obs_p > 0) else (
            adv_notional * p * trades_per_day if adv_notional is not None else None)
        row = {
            "participation": p,
            "predicted_cost_bps": _finite(cost),
            "capacity": _finite(cap),
        }
        if gross_edge_bp is not None:
            row["net_edge_bps"] = _finite(float(gross_edge_bp) - cost)
        curve.append(row)
    out["capacity_curve"] = curve
    return out


def analyze(df, target_participation=0.02, gross_edge_bp=None, model=None):
    prepared = prepare_fills(df)
    if model is None:
        model = calibrate_impact(prepared)
    out = {
        "meta": {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "n_fills": int(len(prepared)),
            "target_participation": float(target_participation),
            "gross_edge_bp": gross_edge_bp,
        },
        "summary": summarize(prepared),
        "impact_model": model,
        "capacity": {},
    }
    for name, g in prepared.groupby("strategy"):
        out["capacity"][str(name)] = capacity_group(
            g, model, target_participation=target_participation, gross_edge_bp=gross_edge_bp)
    out["capacity"]["ALL"] = capacity_group(
        prepared, model, target_participation=target_participation, gross_edge_bp=gross_edge_bp)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="执行质量与容量曲线")
    ap.add_argument("--fills", required=True, help="成交流水 CSV")
    ap.add_argument("--target-participation", type=float, default=0.02)
    ap.add_argument("--gross-edge-bp", type=float, default=None)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    df = pd.read_csv(args.fills)
    rep = analyze(df, target_participation=args.target_participation,
                  gross_edge_bp=args.gross_edge_bp)
    txt = json.dumps(rep, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt + "\n")
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())