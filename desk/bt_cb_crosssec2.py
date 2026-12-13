# -*- coding: utf-8 -*-
"""转债横截面日内动量/反转 v2：先缓存每日矩阵，再跑组合。"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet"
df = pq.read_table(P, columns=["sym", "date", "mi", "c", "vol"]).to_pandas()
df["date"] = df["date"].astype(str)
print("行数 %s  券 %d  日 %d" % (format(len(df), ","), df["sym"].nunique(), df["date"].nunique()), flush=True)

# ---- 一次性缓存：每日 (T x S) 价格矩阵与成交量矩阵 ----
cache = []
for d, g in df.groupby("date", sort=True):
    C = g.pivot_table(index="mi", columns="sym", values="c", aggfunc="last").sort_index()
    V = g.pivot_table(index="mi", columns="sym", values="vol", aggfunc="sum").reindex(
        index=C.index, columns=C.columns)
    syms = np.array(C.columns)
    cost = np.where(pd.Index(syms).str.startswith("SHSE"), 0.0004, 0.0020)
    cache.append((C.values.astype(np.float64), V.values.astype(np.float64), cost))
    print("  缓存 %s  %d x %d" % (d, C.shape[0], C.shape[1]), flush=True)
print("缓存完成 %d 天" % len(cache), flush=True)

N = 10
results = []
for k in [3, 5, 10, 20, 30]:
    for h in [10, 20, 30, 60]:
        for side in ["mom", "rev"]:
            rows = []
            for arr, varr, cost in cache:
                T = arr.shape[0]
                if T < k + h + 3:
                    continue
                for i in range(k, T - h - 2, h):
                    past = arr[i] / arr[i - k] - 1.0
                    fwd = arr[i + 1 + h] / arr[i + 1] - 1.0
                    ok = np.isfinite(past) & np.isfinite(fwd) & (varr[i] > 0)
                    if ok.sum() < N * 2:
                        continue
                    p = np.where(ok, past, np.nan)
                    order = np.argsort(-p)
                    pick = order[:N] if side == "mom" else order[-N:]
                    rows.append(np.mean(fwd[pick] - cost[pick]))
            if len(rows) < 60:
                continue
            s = pd.Series(rows)
            t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
            results.append((k, h, side, len(s), s.mean() * 100, t))
            print("k=%-2d h=%-2d %s  n=%-4d %+7.3f%% t=%6.2f"
                  % (k, h, side, len(s), s.mean() * 100, t), flush=True)

res = pd.DataFrame(results, columns=["k", "h", "side", "n", "mean_pct", "t"]).sort_values("t", ascending=False)
print("\n=== 前 12 ===")
print(res.head(12).to_string(index=False, float_format=lambda x: "%7.3f" % x))
print("\n达标 |t|>=3.2 的组合数：%d / %d" % ((res["t"].abs() >= 3.2).sum(), len(res)))
res.to_csv(r"C:\Users\user\掘金\desk\cb_crosssec_result.csv", index=False, encoding="utf-8-sig")
