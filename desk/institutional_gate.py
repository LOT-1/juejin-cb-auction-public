# coding=utf-8
"""研究治理：试验账本校验、PBO、DSR、按日聚类 t 与块状 bootstrap 门控。

与理论仓 lab/cpcv_gate.py 同一统计口径，补上三处：
1. 门控显式检查块状 bootstrap 95% 区间不含 0；
2. 显式检查 n_trials 与最小样本量；
3. 支持读取 trial_ledger.csv，统计历史试验次数与缺失字段。

输入 CSV 长表：date,strategy,ret（ret 为小数）。
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import math
import os
import sys
from itertools import combinations
from statistics import NormalDist

import numpy as np

ANNUAL = 252.0
GAMMA = 0.5772156649015329
ND = NormalDist()


def sharpe(r, annual=ANNUAL):
    r = np.asarray(r, dtype=float)
    if r.size < 2:
        return float("nan")
    sd = float(np.std(r, ddof=1))
    if sd <= 0 or not np.isfinite(sd):
        return float("nan")
    return float(np.mean(r) / sd * math.sqrt(annual))


def skew_kurt(r):
    r = np.asarray(r, dtype=float)
    sd = float(np.std(r, ddof=1))
    if sd <= 0:
        return 0.0, 3.0
    z = (r - np.mean(r)) / sd
    return float(np.mean(z ** 3)), float(np.mean(z ** 4))


def deflated_sharpe(sr_obs, sr_variance, n_trials, skew, kurt, n_obs, risk_free=0.0):
    if n_trials is None or int(n_trials) < 1:
        raise ValueError("n_trials 必须显式给出")
    if sr_variance is None or not np.isfinite(sr_variance) or sr_variance < 0:
        raise ValueError("sr_variance 必须是非负有限值")
    n = max(int(n_trials), 2)
    z1 = ND.inv_cdf(1.0 - 1.0 / n)
    z2 = ND.inv_cdf(1.0 - 1.0 / (n * math.e))
    sr0 = math.sqrt(sr_variance) * ((1.0 - GAMMA) * z1 + GAMMA * z2)
    sr = float(sr_obs) - float(risk_free)
    denom = math.sqrt(max(1e-12, 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr))
    t_stat = (sr - sr0) * math.sqrt(max(1, int(n_obs) - 1)) / denom
    return float(ND.cdf(t_stat))


def clustered_t(r, cluster):
    """按簇等权汇总的均值 t 统计量；分子分母均基于簇均值。"""
    r = np.asarray(r, dtype=float)
    cluster = np.asarray(cluster)
    if r.size == 0:
        return float("nan")
    _, inv = np.unique(cluster, return_inverse=True)
    sums = np.bincount(inv, weights=r)
    counts = np.bincount(inv)
    means = sums / np.maximum(counts, 1)
    if means.size < 2:
        return float("nan")
    se = float(np.std(means, ddof=1) / math.sqrt(means.size))
    if se <= 0:
        return float("nan")
    return float(np.mean(means) / se)


def block_bootstrap_ci(r, block=10, n_boot=1000, alpha=0.05, seed=7):
    r = np.asarray(r, dtype=float)
    n = r.size
    block = min(max(1, int(block)), max(1, n))
    rng = np.random.default_rng(seed)
    draws = int(math.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(n_boot, draws))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    boot = np.mean(r[idx], axis=1)
    lo, hi = np.percentile(boot, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return {"point": float(np.mean(r)), "lo": float(lo), "hi": float(hi),
            "block": int(block), "n_boot": int(n_boot)}


def _groups(n_obs, n_groups):
    edges = np.linspace(0, n_obs, n_groups + 1).astype(int)
    return [np.arange(edges[i], edges[i + 1]) for i in range(n_groups)
            if edges[i + 1] > edges[i]]


def cscv_paths(series, n_groups=8, k=2, embargo=5):
    names = sorted(series.keys())
    arrays = {nm: np.asarray(series[nm], dtype=float) for nm in names}
    n_obs = len(arrays[names[0]])
    if any(len(a) != n_obs for a in arrays.values()):
        raise ValueError("所有策略序列长度必须一致")
    if n_groups < 3 or k < 1 or k >= n_groups:
        raise ValueError("要求 n_groups >= 3 且 1 <= k < n_groups")
    groups = _groups(n_obs, n_groups)
    ng = len(groups)
    combos = list(combinations(range(ng), k))
    rows = []
    for test in combos:
        test_idx = np.concatenate([groups[i] for i in test])
        is_idx = np.concatenate([groups[i] for i in range(ng) if i not in test])
        if embargo > 0 and is_idx.size:
            lo, hi = int(test_idx.min()), int(test_idx.max())
            is_eval = is_idx[(is_idx < lo - embargo) | (is_idx > hi + embargo)]
        else:
            is_eval = is_idx
        if is_eval.size < 5 or test_idx.size < 5:
            continue
        is_sr = {nm: sharpe(arrays[nm][is_eval]) for nm in names}
        best = max(names, key=lambda nm: (is_sr[nm] if np.isfinite(is_sr[nm]) else -1e9))
        oos_sr = {nm: sharpe(arrays[nm][test_idx]) for nm in names}
        ranked = sorted(names, key=lambda nm: (oos_sr[nm] if np.isfinite(oos_sr[nm]) else -1e9))
        rank_pct = (ranked.index(best) + 1) / len(ranked)
        rows.append({
            "test_groups": list(test), "is_best": best,
            "is_sr": is_sr[best], "oos_rank_pct": rank_pct,
            "oos_sr_best": oos_sr[best],
            "oos_sr_median": float(np.median([v for v in oos_sr.values() if np.isfinite(v)])),
        })
    pbo = float(np.mean([1.0 if row["oos_rank_pct"] < 0.5 else 0.0 for row in rows])) if rows else float("nan")
    return {"n_obs": n_obs, "n_groups": ng, "k": k, "embargo": embargo,
            "n_combos": len(rows), "pbo": pbo, "combos": rows}


def gate(series, n_trials, n_groups=8, k=2, embargo=5, cost_bp=0.0,
         pbo_max=0.05, dsr_min=0.95, cluster=None, block=10, seed=7,
         min_obs=60):
    if not series:
        raise ValueError("至少需要一个策略序列")
    names = sorted(series.keys())
    arrays = {nm: np.asarray(series[nm], dtype=float) for nm in names}
    if cost_bp:
        arrays = {nm: v - float(cost_bp) / 10000.0 for nm, v in arrays.items()}
    res = cscv_paths(arrays, n_groups=n_groups, k=k, embargo=embargo)
    r = arrays[max(names, key=lambda nm: sharpe(arrays[nm]))]
    skew, kurt = skew_kurt(r)
    # 用候选族各策略路径的 Sharpe 方差近似 sr_variance；单序列时退回 Lo (2002) 近似。
    path_srs = [sharpe(v) for v in arrays.values() if np.isfinite(sharpe(v))]
    sr_var = float(np.var(path_srs, ddof=1)) if len(path_srs) > 1 else 1.0 / max(r.size, 2)
    approx = len(path_srs) <= 1
    dsr = None
    if n_trials is not None and int(n_trials) >= 1:
        dsr = deflated_sharpe(sharpe(r), sr_var, int(n_trials), skew, kurt, r.size)
    cl = cluster if cluster is not None else np.arange(r.size)
    ct = clustered_t(r, cl)
    ci = block_bootstrap_ci(r, block=block, seed=seed)
    reasons = []
    if n_trials is None or int(n_trials) < 1:
        reasons.append("n_trials 未显式记账，无法计算 DSR")
    if r.size < min_obs:
        reasons.append("样本量 %d < min_obs %d" % (r.size, min_obs))
    if not np.isfinite(res["pbo"]) or not (res["pbo"] < pbo_max):
        reasons.append("PBO=%.3f >= %.3f" % (res["pbo"], pbo_max))
    if dsr is None or dsr < dsr_min:
        reasons.append("DSR=%s < %.3f" % ("NA" if dsr is None else "%.3f" % dsr, dsr_min))
    if not np.isfinite(ct) or ct <= 1.96:
        reasons.append("按簇 t=%.3f <= 1.96" % ct)
    if not (ci["lo"] > 0 or ci["hi"] < 0):
        reasons.append("块状 bootstrap 95%% 区间跨 0: [%.6f, %.6f]" % (ci["lo"], ci["hi"]))
    return {
        "selected": max(names, key=lambda nm: sharpe(arrays[nm])),
        "n_trials": n_trials,
        "n_obs": int(r.size),
        "sharpe_observed": sharpe(r),
        "sr_variance": sr_var,
        "approx_sr_variance": approx,
        "skew": skew, "kurtosis": kurt,
        "pbo": res["pbo"], "n_combos": res["n_combos"],
        "dsr": dsr,
        "clustered_t": ct,
        "bootstrap_ci": ci,
        "cost_bp": float(cost_bp),
        "gate": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
        "per_strategy_sharpe": {nm: sharpe(arrays[nm]) for nm in names},
    }


def load_long_csv(path):
    dates, strategies, raw = set(), set(), {}
    with io.open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            d = row["date"].strip()
            s = row["strategy"].strip()
            dates.add(d)
            strategies.add(s)
            raw[(d, s)] = float(row["ret"])
    ds = sorted(dates)
    ss = sorted(strategies)
    series = {s: np.array([raw.get((d, s), np.nan) for d in ds]) for s in ss}
    valid = np.all([np.isfinite(v) for v in series.values()], axis=0)
    return {s: v[valid] for s, v in series.items()}, np.array([d for d in ds])[valid]


def ledger_summary(path):
    required = ["trial_id", "date", "hypothesis", "script", "n_trials_so_far", "outcome"]
    with io.open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    missing = []
    for i, row in enumerate(rows, 1):
        for col in required:
            if col not in row or not str(row.get(col, "")).strip():
                missing.append({"row": i, "trial_id": row.get("trial_id", ""), "missing": col})
    outcomes = {}
    for row in rows:
        key = str(row.get("outcome", "")).strip() or "(empty)"
        outcomes[key] = outcomes.get(key, 0) + 1
    return {"n_rows": len(rows), "outcomes": outcomes, "missing_fields": missing[:50],
            "n_missing_fields": len(missing), "historical_floor_ok": len(rows) >= 18}


def self_test():
    rng = np.random.default_rng(20261225)
    n = 1008
    base = rng.normal(0.0, 0.01, n)
    good = {"s1": base + 0.0018, "s2": base * 0.9 + 0.0012, "s3": base * 1.1 + 0.0006}
    noise = {("n%d" % i): rng.normal(0.0, 0.01, n) for i in range(5)}
    out = {
        "good": gate(good, n_trials=23),
        "no_n_trials": gate(good, n_trials=None),
        "noise": gate(noise, n_trials=23),
    }
    assert out["good"]["gate"] == "PASS", out["good"]
    assert out["no_n_trials"]["gate"] == "FAIL"
    assert out["noise"]["gate"] == "FAIL"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="研究治理门控")
    ap.add_argument("--csv", help="长表 date,strategy,ret")
    ap.add_argument("--n-trials", type=int, default=None)
    ap.add_argument("--cost-bp", type=float, default=0.0)
    ap.add_argument("--n-groups", type=int, default=8)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--embargo", type=int, default=5)
    ap.add_argument("--ledger", help="trial_ledger.csv 路径")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        rep = self_test()
    elif args.ledger:
        rep = ledger_summary(args.ledger)
    else:
        if not args.csv:
            ap.error("需要 --csv、--ledger 或 --self-test")
        series, dates = load_long_csv(args.csv)
        rep = gate(series, n_trials=args.n_trials, n_groups=args.n_groups,
                   k=args.k, embargo=args.embargo, cost_bp=args.cost_bp,
                   cluster=dates)
    txt = json.dumps(rep, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt + "\n")
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())