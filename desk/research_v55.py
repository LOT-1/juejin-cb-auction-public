# coding=utf-8
"""第五十五轮：归因表点了三个"占有仓位却贡献为负"的池成员，逐个摘掉看结果。

归因页显示，纳指 513100 被持有 369 天（全池第二多），却对卫星层毛收益贡献 −4.8%；
中证500 −5.7%、中证1000 −5.5%、科创50 −6.0%（后三只持有天数少，样本不足。
纳指是"拿很久还亏钱"，性质不一样——可能是 QDII 溢价、汇率、跟踪误差。

但"摘掉一个当年亏钱的标的"是典型的样本内挑樱桃，所以标准要更严：
年化提升必须 ≥ 1 个点、且两个盘同向、且回撤不能变差，才考虑采纳。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S


def run(panel, core, cw, profile, pool):
    r = bt.run2(panel, pool, **S.sat_params(profile))
    acct = blend_multi([core, r["_ret"]], [cw, 1.0 - cw], COST)
    s = stats(acct)
    return s, r["trades"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-34s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    c01 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    c02 = S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)
    base = list(S.UNIVERSE)
    out = {}

    variants = [
        ("现役 12 只", base, []),
        ("摘掉纳指 513100", [s for s in base if s != "SHSE.513100"], ["SHSE.513100"]),
        ("摘掉中证500+1000", [s for s in base if s not in ("SHSE.510500", "SHSE.512100")],
         ["SHSE.510500", "SHSE.512100"]),
        ("摘掉科创50", [s for s in base if s != "SHSE.588000"], ["SHSE.588000"]),
    ]

    for nm, pool, dropped in variants:
        print("\n=== %s ===" % nm)
        for tag, core, cw, prof in (("01", c01, 0.20, "01进攻"), ("02", c02, 0.60, "02稳健")):
            s, t = run(panel, core, cw, prof, pool)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)

    # 纳指单独对照：换成纳指ETF 159941（同一指数、不同基金），看是不是标的本身的问题
    if "SZSE.159941" in load_panel(["SZSE.159941"]).columns:
        pool = [s for s in base if s != "SHSE.513100"] + ["SZSE.159941"]
        p2 = load_panel(pool + [S.BENCH, S.RISK, S.BOND, S.GOLD])
        print("\n=== 纳指换成 159941 ===")
        for tag, parts, rma, cw, prof in (("01", (0.60, 0.25, 0.15), 0, 0.20, "01进攻"),
                                          ("02", (0.85, 0.00, 0.15), 200, 0.60, "02稳健")):
            c = S.core_ret(p2, parts=parts, risk_ma=rma, gold_ma=S.GOLD_GATE_MA)
            s, t = run(p2, c, cw, prof, pool)
            out["%s-纳指换159941" % tag] = dict(full=s, trades=t)
            show("%s 纳指换 159941" % tag, s, t)

    with open(os.path.join(BASE, "research_v55.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v55.json")


if __name__ == "__main__":
    main()
