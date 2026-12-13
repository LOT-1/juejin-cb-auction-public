# -*- coding: utf-8 -*-
"""第八十轮：用 13 年日线给"盘中止损"估一个最坏情况的代价。

分钟的样本只有 180 天、8 次触发，不足以定生死。但"盘中破位、收盘又拉回来"
这种情况在日线上就是：最低价跌破 40 日线、收盘却站回去。
用 2013-2026 的日线数一下这种日子多不多、如果在最低点附近卖掉、亏多少。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import strategy_v51 as S

DATA = os.path.join(BASE, "data_long")


def load(sym):
    p = os.path.join(DATA, sym.replace(".", "_") + ".csv")
    if not os.path.exists(p):
        p = os.path.join(BASE, "data", sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p, parse_dates=["eob"]).set_index("eob").sort_index()
    return df


def main():
    out = {}
    allrows = []
    for sym in S.UNIVERSE:
        df = load(sym)
        if "low" not in df.columns:
            continue
        ma = df["close"].rolling(S.STOP_MA).mean().shift(1)
        hold = df["close"] > ma
        brk = df["low"] < ma * 0.995
        # A：引擎持有、但盘中已经破位（潜在的"假触发"）
        mask = hold & brk & ma.notna()
        sub = df[mask].copy()
        sub["cost_low"] = sub["close"] / sub["low"] - 1
        sub["nxt"] = df["close"].shift(-1)[mask] / sub["close"] - 1
        n_hold = int((hold & ma.notna()).sum())
        allrows.append(dict(sym=sym, n_hold=n_hold, n_false=int(mask.sum()),
                            rate=float(mask.sum()) / max(n_hold, 1),
                            cost=float(sub["cost_low"].mean()) if len(sub) else np.nan,
                            nxt=float(sub["nxt"].mean()) if len(sub) else np.nan))
    t = pd.DataFrame(allrows)
    print("=== 引擎持有、但盘中跌破 40 日线（潜在假触发）2013-2026 ===")
    print(t.to_string(index=False, float_format=lambda x: "%.4f" % x))
    w = t["n_false"].sum() / max(t["n_hold"].sum(), 1)
    print("\n合计：持有日 %d，其中盘中破位 %d，占 %.2f%%"
          % (t["n_hold"].sum(), t["n_false"].sum(), w * 100))
    print("这些日子从最低价到收盘平均 %+.2f%%（若在破位那一刻卖，就丢掉这么多）"
          % (t["cost"].mean() * 100))
    print("次日平均 %+.3f%%（卖了之后没有立刻反弹的证据）" % (t["nxt"].mean() * 100))
    print("每个持有日的期望损耗 ≈ %.4f%%（%d/%d × %.2f%%），一年约 %.2f%%"
          % (w * t["cost"].mean() * 100, t["n_false"].sum(), t["n_hold"].sum(),
             t["cost"].mean() * 100, w * t["cost"].mean() * 244 * 100))
    out = dict(per_symbol=t.to_dict("records"),
               rate=float(w), cost=float(t["cost"].mean()), nxt=float(t["nxt"].mean()))
    with open(os.path.join(BASE, "research_v80.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v80.json")


if __name__ == "__main__":
    main()
