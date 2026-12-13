# coding=utf-8
"""第二轮：聚焦核心池，做波动率目标与回撤保险的细调，并打印稳健性分段。"""
import json
import os

import pandas as pd

from backtest_v2 import POOL, BONDS, run, load_panel, NAME

BASE = os.path.dirname(os.path.abspath(__file__))


def show(label, r):
    print("%-38s CAGR %6.2f%%  MDD %7.2f%%  Sharpe %.2f  Calmar %.2f  前半段 %6.2f%%/%7.2f%%  后半段 %6.2f%%/%7.2f%%" % (
        label, r["cagr"] * 100, r["max_drawdown"] * 100, r["sharpe"], r["calmar"],
        r["seg1"][0] * 100, r["seg1"][1] * 100, r["seg2"][0] * 100, r["seg2"][1] * 100))


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    alls = [s for s, _ in POOL if s in panel.columns]

    variants = [
        ("原版 双标的 等权 40周", dict(eq_symbols=core, top_n=2, weight="equal", regime_ma=40)),
        ("三标的 波动率 40周", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=40)),
        ("三标的 波动率 目标20%", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=40, target_vol=0.20)),
        ("三标的 波动率 目标22%", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=40, target_vol=0.22)),
        ("三标的 波动率 目标25%", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=40, target_vol=0.25)),
        ("双标的 波动率 目标22%", dict(eq_symbols=core, top_n=2, weight="invvol", regime_ma=40, target_vol=0.22)),
        ("双标的 波动率 目标25%", dict(eq_symbols=core, top_n=2, weight="invvol", regime_ma=40, target_vol=0.25)),
        ("三标的 波动率 30周线", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=30)),
        ("三标的 等权 30周线", dict(eq_symbols=core, top_n=3, weight="equal", regime_ma=30)),
        ("三标的 波动率 40周+回撤12%减半", dict(eq_symbols=core, top_n=3, weight="invvol", regime_ma=40,
                                       dd_stop=0.12, dd_scale=0.5)),
        ("四标的 波动率 40周", dict(eq_symbols=core, top_n=4, weight="invvol", regime_ma=40)),
        ("扩展池 三标的 波动率 目标20%", dict(eq_symbols=alls, top_n=3, weight="invvol", regime_ma=40, target_vol=0.20)),
    ]

    out = []
    for label, kw in variants:
        r = run(panel, **kw)
        r["label"] = label
        out.append(r)
        show(label, r)

    base = out[0]
    print()
    print("原版年度:", {k: round(v * 100, 1) for k, v in base["annual"].items()})
    best = max(out[1:], key=lambda x: x["calmar"])
    print("候选年度:", best["label"], {k: round(v * 100, 1) for k, v in best["annual"].items()})

    # 选：Calmar 最优且回撤优于原版 6 个百分点以上
    cand = [r for r in out[1:] if r["max_drawdown"] > base["max_drawdown"] + 0.06]
    pick = max(cand or out[1:], key=lambda x: x["calmar"])
    print("PICK", pick["label"], pick["cagr"], pick["max_drawdown"], pick["sharpe"], pick["calmar"])

    with open(os.path.join(BASE, "backtest_v2_round2.json"), "w", encoding="utf-8") as f:
        json.dump({"variants": [{k: v for k, v in r.items() if k != "equity"} for r in out],
                   "pick": pick["label"]}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
