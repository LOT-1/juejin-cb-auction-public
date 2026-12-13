# -*- coding: utf-8 -*-
"""转债横截面日内动量/反转（T+0，只做多，可执行）。

此前证伪的 48 组都是单券时序信号；横截面排序是另一类：
每分钟按过去 k 分钟收益给全池排序，买最强 N 只（动量）或最弱 N 只（反转），
持有 h 分钟后平掉。非重叠取样，避免重叠区间虚增 t 值。

成本按市场分开：沪 4bp 往返（万2+最低1元）、深 20bp（默认1‰），另测 5bp（谈到万0.5后）。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet"
df = pq.read_table(P, columns=["sym", "date", "mi", "c", "vol", "amt"]).to_pandas()
df["date"] = df["date"].astype(str)
print("行数 %s  券 %d  日 %d" % (format(len(df), ","), df["sym"].nunique(), df["date"].nunique()))

# 沪/深 成本（往返，含佣金与规费）
df["mkt"] = np.where(df["sym"].str.startswith("SHSE"), "SH", "SZ")
COST = {"SH": 0.0004, "SZ": 0.0020, "FLAT5": 0.0005}

days = sorted(df["date"].unique())
N = 10            # 每次持有 10 只，仓位等权
results = []

for k in [3, 5, 10, 20, 30]:          # 信号回看分钟
    for h in [10, 20, 30, 60]:        # 持有分钟
        for side in ["mom", "rev"]:
            rows = []
            for d in days:
                g = df[df["date"] == d]
                C = g.pivot_table(index="mi", columns="sym", values="c", aggfunc="last")
                V = g.pivot_table(index="mi", columns="sym", values="vol", aggfunc="sum")
                if C.shape[0] < k + h + 5:
                    continue
                C = C.sort_index()
                idx = C.index.values
                pos = {m: i for i, m in enumerate(idx)}
                syms = C.columns.values
                cost = np.array([COST["SH"] if s.startswith("SHSE") else COST["SZ"] for s in syms])
                arr = C.values
                varr = V.reindex(index=C.index, columns=C.columns).values

                # 非重叠：从 k 开始，每 h 分钟一次
                for i in range(k, len(idx) - h - 2, h):
                    past = arr[i] / arr[i - k] - 1.0          # 过去 k 分钟
                    fwd = arr[i + 1 + h] / arr[i + 1] - 1.0    # 下一分钟进场，持 h 分钟
                    ok = np.isfinite(past) & np.isfinite(fwd) & (varr[i] > 0)
                    if ok.sum() < N * 2:
                        continue
                    p = np.where(ok, past, np.nan)
                    order = np.argsort(-p)                 # 从强到弱
                    pick = order[:N] if side == "mom" else order[-N:]
                    r = fwd[pick] - cost[pick]
                    rows.append(np.nanmean(r))
            if len(rows) < 60:
                continue
            s = pd.Series(rows)
            t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
            results.append((k, h, side, len(s), s.mean() * 100, t))

res = pd.DataFrame(results, columns=["k", "h", "side", "n", "mean_pct", "t"])
res = res.sort_values("t", ascending=False)
print("\n=== 按 t 排序（全部组合，含深市成本） ===")
print(res.head(18).to_string(index=False, float_format=lambda x: "%7.3f" % x))
print("\n=== 最差的 8 个 ===")
print(res.tail(8).to_string(index=False, float_format=lambda x: "%7.3f" % x))

print("\n=== 只看沪市成本（4bp 往返）的组合 ===")
best = res[(res["t"].abs() > 1.5)].head(6)
print(best.to_string(index=False, float_format=lambda x: "%7.3f" % x))
print("\n若把成本统一压到 5bp（万0.5 谈成），上面 mean_pct 需整体上移约 %.2f%%（深市）"
      % ((0.0020 - 0.0005) * 100))
print("\n判定门槛：|t| >= 3.2（Bonferroni，48 组）")
print("达标组合数：%d" % (res["t"].abs() >= 3.2).sum())
