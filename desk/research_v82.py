# -*- coding: utf-8 -*-
"""第八十二轮：能不能把成交提前到周五尾盘？先用分钟数据看"14:55 的信号"会不会翻。

前面算清了：策略的钱几乎全部产生在"周五收盘→下周一收盘"这段里，
其中周五收盘→周一开盘的跳空平均 +0.226%。现役是在周一开盘买，等于把这 0.226% 让掉。
如果周四收盘就能定信号，代价是 5.5 个点的年化（19.48% vs 25.01%）——太贵。
但 14:55 只差 5 分钟，信号翻不翻？这是能用 60 秒线直接回答的问题。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import strategy_v51 as S

MIN = os.path.join(BASE, "data_min")
DATA = os.path.join(BASE, "data")


def daily(sym):
    p = os.path.join(DATA, sym.replace(".", "_") + ".csv")
    return pd.read_csv(p, parse_dates=["eob"]).set_index("eob").sort_index()


def main():
    px_close, px_1455 = {}, {}
    for s in S.UNIVERSE:
        d = daily(s)
        px_close[s] = d["close"]
        mp = os.path.join(MIN, s.replace(".", "_") + ".csv")
        if not os.path.exists(mp):
            continue
        m = pd.read_csv(mp, parse_dates=["eob"])
        m["date"] = m["eob"].dt.normalize()
        m["hm"] = m["eob"].dt.strftime("%H:%M")
        cut = m[m["hm"] <= "14:55"].groupby("date")["close"].last()
        px_1455[s] = cut

    frame_c = pd.DataFrame(px_close).sort_index()
    frame_t = pd.DataFrame(px_1455).sort_index()
    idx = frame_t.index

    # 窗口内的周五
    fri = [d for d in idx if d.weekday() == 4]
    print("窗口内周五 %d 个" % len(fri))

    hits, rows = 0, []
    for d in fri:
        if d not in frame_c.index:
            continue
        i = frame_c.index.get_loc(d)
        if i < 62:
            continue
        # 12 周动量（60 个交易日），分别用收盘价和 14:55 价
        a = frame_c.iloc[i] / frame_c.iloc[i - 60] - 1     # 收盘口径
        if d not in frame_t.index:
            continue
        b = a.copy()
        b[d] = frame_t.loc[d].reindex(a.index) / frame_c.iloc[i - 60] - 1   # 今天换成 14:55 价
        b = b.reindex(a.index)
        if a.isna().any() or b.isna().any():
            continue
        top_a = list(a.sort_values(ascending=False).index[:2])
        top_b = list(b.sort_values(ascending=False).index[:2])
        # 排名顺序完全一致 / 选中的两只一致
        same_set = set(top_a) == set(top_b)
        hits += int(same_set)
        rows.append(dict(date=str(d.date()), a="/".join(x[-6:] for x in top_a),
                         b="/".join(x[-6:] for x in top_b), same=same_set,
                         gap=float((a - b).abs().max())))
    r = pd.DataFrame(rows)
    print("前二名一致 %d/%d = %.0f%%" % (hits, len(r), hits / max(len(r), 1) * 100))
    print("两个口径下动量差值的最大值 中位 %.4f" % r["gap"].median())
    for _, x in r.iterrows():
        print("  %s  14:55 %s | 收盘 %s  %s" % (x["date"], x["b"], x["a"], "同" if x["same"] else "**翻**"))

    with open(os.path.join(BASE, "research_v82.json"), "w", encoding="utf-8") as f:
        json.dump(dict(n=len(r), hit=int(hits), detail=r.to_dict("records")), f, ensure_ascii=False, indent=1)
    print("OUT research_v82.json")


if __name__ == "__main__":
    main()
