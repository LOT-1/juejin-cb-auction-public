# -*- coding: utf-8 -*-
"""看清 01 面板 + 转债日线资产。"""
import pandas as pd
import numpy as np

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
import pyarrow.parquet as pq

f = pq.ParquetFile(P)
print("行数 %s  列数 %d  行组 %d" % (format(f.metadata.num_rows, ","), f.metadata.num_columns, f.num_row_groups))
print("列:", f.schema_arrow.names)

df = pq.read_table(P, columns=f.schema_arrow.names).to_pandas()
print("\n内存 %.0f MB" % (df.memory_usage(deep=True).sum() / 1e6))
print(df.dtypes.to_string())
print("\n前3行:")
print(df.head(3).to_string())

for c in df.columns:
    if df[c].dtype == object:
        u = df[c].nunique()
        print("\n%s: 唯一值 %s  样例 %s" % (c, u, list(df[c].dropna().unique()[:3])))

if "date" in df.columns:
    d = pd.to_datetime(df["date"])
    print("\n日期 %s ~ %s，交易日 %d" % (d.min().date(), d.max().date(), d.nunique()))
    print("每日标的数中位 %d" % df.groupby("date").size().median())

print("\n=== 转债日线 ===")
C = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet"
c = pq.read_table(C).to_pandas()
print("行数 %s  列 %s" % (format(len(c), ","), list(c.columns)))
print(c.head(2).to_string())
