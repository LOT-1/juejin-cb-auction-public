# coding=utf-8
"""策略衰减监控：滚动 Sharpe、回撤、CUSUM、近期收益与相关性预警。

输入为宽表 CSV：date,sleeve_a,sleeve_b,...；收益为小数。
输出每个 sleeve 的当前状态和预警列表，不修改任何生产参数。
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

TRADING_DAYS = 252.0


def _finite(x):
    try:
        v = float(x)
    except Exception:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def _fmt_date(x):
    return x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)


def _rolling_sharpe(r, window):
    mean = r.rolling(window, min_periods=max(5, window // 2)).mean() * TRADING_DAYS
    vol = r.rolling(window, min_periods=max(5, window // 2)).std(ddof=1) * math.sqrt(TRADING_DAYS)
    return mean / vol.replace(0, np.nan)


def _rolling_drawdown(r, window):
    eq = (1.0 + r).cumprod()
    peak = eq.rolling(window, min_periods=1).max()
    return eq / peak - 1.0


def evaluate_sleeve(r, window=60, dd_limit=-0.10, bench=None):
    r = pd.Series(r, dtype=float).dropna()
    out = {"n_days": int(len(r))}
    if len(r) < 5:
        out["warnings"] = ["样本少于 5 日"]
        return out
    eq = (1.0 + r).cumprod()
    peak = np.maximum.accumulate(eq.values)
    dd = eq.values / peak - 1.0
    current_dd = float(dd[-1])
    max_dd = float(dd.min())

    w = min(int(window), len(r))
    recent = r.iloc[-w:]
    mean = float(recent.mean())
    vol = float(recent.std(ddof=1)) if len(recent) > 1 else 0.0
    t_stat = mean / (vol / math.sqrt(len(recent))) if vol > 0 else None
    sharpe = mean / vol * math.sqrt(TRADING_DAYS) if vol > 0 else None
    win_rate = float((recent > 0).mean())
    ret20 = float((1.0 + r.iloc[-min(20, len(r)):]).prod() - 1.0)
    ret60 = float((1.0 + r.iloc[-min(60, len(r)):]).prod() - 1.0)

    rs60 = _rolling_sharpe(r, 60)
    rs120 = _rolling_sharpe(r, 120)
    current_rs60 = _finite(rs60.iloc[-1]) if len(rs60) else None
    current_rs120 = _finite(rs120.iloc[-1]) if len(rs120) else None

    z = (r.values - 0.0) / max(float(r.std(ddof=1)), 1e-12)
    cusum = np.cumsum(z)
    cusum_end = float(cusum[-1])
    cusum_min = float(cusum.min())
    cusum_norm = cusum_end / math.sqrt(len(r))

    warnings = []
    if current_rs60 is not None and current_rs60 < 0:
        warnings.append("滚动60日Sharpe为负")
    if t_stat is not None and t_stat <= -1.5:
        warnings.append("滚动t统计量<=-1.5")
    if current_dd <= dd_limit:
        warnings.append("当前回撤超过阈值")
    if vol > 0 and ret20 < -2.0 * vol * math.sqrt(20):
        warnings.append("近20日跌幅超过2倍波动阈值")
    if cusum_norm < -2.0:
        warnings.append("CUSUM负向漂移超过2倍标准差")

    out.update({
        "window": w,
        "rolling_mean_daily": _finite(mean),
        "rolling_vol_ann": _finite(vol * math.sqrt(TRADING_DAYS)),
        "rolling_sharpe": _finite(sharpe),
        "rolling_t": _finite(t_stat),
        "rolling_win_rate": _finite(win_rate),
        "return_20d": _finite(ret20),
        "return_60d": _finite(ret60),
        "current_drawdown": _finite(current_dd),
        "max_drawdown": _finite(max_dd),
        "rolling_sharpe_60_current": current_rs60,
        "rolling_sharpe_60_min": _finite(rs60.min()) if len(rs60) else None,
        "rolling_sharpe_120_current": current_rs120,
        "cusum_end": _finite(cusum_end),
        "cusum_min": _finite(cusum_min),
        "cusum_normalized": _finite(cusum_norm),
        "warnings": warnings,
    })
    if bench is not None:
        common = pd.concat([r, pd.Series(bench, dtype=float)], axis=1).dropna()
        if len(common) > 10:
            out["correlation_to_benchmark"] = _finite(common.iloc[:, 0].corr(common.iloc[:, 1]))
    return out


def build_report(ret_df, window=60, dd_limit=-0.10, benchmark_col=None):
    bench = ret_df[benchmark_col] if benchmark_col and benchmark_col in ret_df.columns else None
    out = {
        "meta": {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "start": _fmt_date(ret_df.index[0]),
            "end": _fmt_date(ret_df.index[-1]),
            "n_days": int(len(ret_df)),
            "window": int(window),
            "dd_limit": float(dd_limit),
            "benchmark": benchmark_col,
        },
        "sleeves": {},
        "alerts": [],
    }
    for col in ret_df.columns:
        res = evaluate_sleeve(ret_df[col], window=window, dd_limit=dd_limit, bench=bench)
        out["sleeves"][col] = res
        for w in res.get("warnings", []):
            out["alerts"].append("%s: %s" % (col, w))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="策略衰减监控")
    ap.add_argument("--returns", required=True)
    ap.add_argument("--window", type=int, default=60)
    ap.add_argument("--dd-limit", type=float, default=-0.10)
    ap.add_argument("--benchmark-col", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    df = pd.read_csv(args.returns, parse_dates=["date"]).sort_values("date").set_index("date")
    df = df.apply(pd.to_numeric, errors="coerce").fillna(0.0)
    rep = build_report(df, window=args.window, dd_limit=args.dd_limit,
                       benchmark_col=args.benchmark_col or None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt + "\n")
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())