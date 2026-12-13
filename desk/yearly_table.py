# coding=utf-8
"""把 52 周版本的逐年收益和沪深300 摆在一起，看清"不够好"到底差在哪。"""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2, BENCH
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))


def yearly(ret):
    eq = (1 + ret).cumprod()
    by_year = eq.groupby([d.year for d in eq.index]).last()
    return by_year / by_year.shift(1).fillna(1) - 1


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    res = run2(panel, core, regime_weeks=52, mom_weeks=12)
    strat = yearly(res["_ret"])

    px = panel[BENCH].dropna()
    by_year = px.groupby([d.year for d in px.index]).last()
    idx = by_year / by_year.shift(1).fillna(px.iloc[0]) - 1

    rows = []
    for y, s in strat.items():
        i = float(idx.loc[y]) if y in idx.index else None
        rows.append({"year": int(y), "strategy": round(float(s), 4),
                     "index": round(i, 4) if i is not None else None,
                     "excess": round(float(s) - i, 4) if i is not None else None})

    print("全期 年化 {:.1%} ｜ 最大回撤 {:.1%} ｜ 夏普 {:.2f} ｜ 调仓 {} 次".format(
        res["cagr"], res["mdd"], res["sharpe"], res["trades"]))
    print("{:<6}{:>10}{:>10}{:>10}".format("年份", "策略", "沪深300", "超额"))
    for r in rows:
        i = "{:+.1%}".format(r["index"]) if r["index"] is not None else "—"
        e = "{:+.1%}".format(r["excess"]) if r["excess"] is not None else "—"
        print("{:<6}{:>10}{:>10}{:>10}".format(r["year"], "{:+.1%}".format(r["strategy"]), i, e))

    with open(os.path.join(BASE, "yearly_table.json"), "w", encoding="utf-8") as f:
        json.dump({"overall": {k: res[k] for k in ("cagr", "mdd", "sharpe", "trades")},
                   "rows": rows}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
