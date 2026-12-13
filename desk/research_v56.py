# coding=utf-8
"""第五十六轮：把"摘掉纳指"这件事按抗压口径再验一遍，够硬才改代码。

v55 里摘掉 513100 后 01 从 24.1%/−13.9% 变成 25.0%/−11.2%，02 也从 18.7% 到 19.2%。
但"摘掉一个当年亏钱的标的"很容易是样本内挑樱桃，所以要过四关：
  1. 逐年拆：提升是不是只来自某一年；
  2. 成本 ×2 / ×3：edge 是不是靠低费率；
  3. 滞后一天：是不是靠当天成交；
  4. 换一只纳指 ETF（159941）做对照：到底是"纳指"不行，还是"513100"这只基金不行。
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


def acct_ret(panel, core, cw, profile, pool, **kw):
    p = S.sat_params(profile)
    p.update(kw)
    r = bt.run2(panel, pool, **p)
    return blend_multi([core, r["_ret"]], [cw, 1.0 - cw], COST), r["trades"]


def show(name, s, trades=None):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-30s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f%s"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar,
             "" if trades is None else "  调仓 %4d" % trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    p11 = [s for s in S.UNIVERSE if s != "SHSE.513100"]
    c01 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    c02 = S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)
    out = {}

    for tag, core, cw, prof, tgt in (("01", c01, 0.20, "01进攻", 0.20),
                                     ("02", c02, 0.60, "02稳健", 0.60)):
        print("\n=== %s 逐年拆（现役 12 只 → 11 只）===" % tag)
        a12, _ = acct_ret(panel, core, cw, prof, list(S.UNIVERSE))
        a11, t11 = acct_ret(panel, core, cw, prof, p11)
        rows = []
        for y in sorted(set(a12.index.year)):
            r12 = (1 + a12[a12.index.year == y]).prod() - 1
            r11 = (1 + a11[a11.index.year == y]).prod() - 1
            rows.append((y, r12 * 100, r11 * 100, (r11 - r12) * 100))
            print("  %d  12只 %+7.1f%%  11只 %+7.1f%%  差 %+6.1f" % rows[-1])
        out[tag + "-years"] = rows

        print("\n=== %s 抗压 ===" % tag)
        for nm, kw in (("基准 11 只", {}), ("成本 ×2", dict(cost=COST * 2)),
                       ("成本 ×3", dict(cost=COST * 3)), ("滞后一天", dict(lag=2))):
            a, t = acct_ret(panel, core, cw, prof, p11, **kw)
            s = stats(a)
            out["%s-%s" % (tag, nm)] = s
            show("%s %s" % (tag, nm), s, t)

    with open(os.path.join(BASE, "research_v56.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v56.json")


if __name__ == "__main__":
    main()
