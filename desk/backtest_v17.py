# coding=utf-8
"""第十七轮：检查"20 周 + 取 3 只"是不是一块平台，还是孤点。

组合参数最容易骗人：单看一个格子好看，挪一格就塌。这里在它周围铺一圈，
同时看年化、回撤、样本外三个维度。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    cases = []
    for mw in (18, 20, 22):
        for n in (2, 3, 4):
            cases.append(("{} 周 / {} 只".format(mw, n),
                          dict(regime="none", graded_band=0.02, mom_weeks=mw, top_n=n)))

    rows = []
    for name, kw in cases:
        mw = kw.pop("mom_weeks")
        full = run2(panel, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        calmar = full["cagr"] / abs(full["mdd"]) if full["mdd"] else 0
        rows.append({"name": name, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "calmar": round(calmar, 3), "sharpe": round(full["sharpe"], 4),
                     "trades": full["trades"], "is": round(ins["cagr"], 4),
                     "oos": round(oos["cagr"], 4), "oos_mdd": round(oos["mdd"], 4)})
        print("{:<14} 全期 {:>6.1%} 回撤 {:>6.1%} Calmar {:.2f} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%} 外回撤 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], calmar, full["sharpe"], full["trades"],
            ins["cagr"], oos["cagr"], oos["mdd"]))

    with open(os.path.join(BASE, "backtest_v17.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
