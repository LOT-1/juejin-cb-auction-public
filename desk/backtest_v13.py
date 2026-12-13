# coding=utf-8
"""第十三轮：动那根"熊市就换 100% 国债"的总开关。

前十二轮改的是参数和选标方向，这根开关一直没动过。它的副作用很明确：
沪深300 跌破 52 周线就无脑切国债，震荡市里反复穿越、反复切，2021~2024
的绝对收益就是被它磨平的。

三个替代方案：
  A 跨资产排名：取消开关，把国债也放进候选池，让动量排名自己决定拿什么。
    熊市里债券的动量天然最高，会自己胜出，不靠人为切换。
  B 防守轮动：开关保留，但"防守"不再是十年国债一个答案，在
    国债 / 短债 / 货币 / 黄金 里挑动量最强的那个。
  D 三标的：现版只持两只，分散度可能不够。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
BOND_ALL = [s for s, _ in BONDS]


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    cases = [
        ("现版 指数开关/两标的", dict(regime="index", top_n=2)),
        ("A 跨资产排名/两标的", dict(regime="none", top_n=2, extra_cand=BOND_ALL)),
        ("B 防守轮动/两标的", dict(regime="index", top_n=2, off_pick="best")),
        ("D 指数开关/三标的", dict(regime="index", top_n=3)),
        ("A+D 跨资产/三标的", dict(regime="none", top_n=3, extra_cand=BOND_ALL)),
        ("B+D 防守轮动/三标的", dict(regime="index", top_n=3, off_pick="best")),
    ]

    rows = []
    for name, kw in cases:
        full = run2(panel, core, regime_weeks=52, cap=0.85, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, **kw)
        rows.append({"name": name, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "sharpe": round(full["sharpe"], 3), "trades": full["trades"],
                     "is": round(ins["cagr"], 4), "is_mdd": round(ins["mdd"], 4),
                     "oos": round(oos["cagr"], 4), "oos_mdd": round(oos["mdd"], 4)})
        print("{:<22} 全期 {:>6.1%} 回撤 {:>6.1%} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], full["sharpe"], full["trades"], ins["cagr"], oos["cagr"]))

    with open(os.path.join(BASE, "backtest_v13.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
