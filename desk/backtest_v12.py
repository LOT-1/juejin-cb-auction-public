# coding=utf-8
"""第十二轮：前十轮改的都是"买什么、何时买"，从没动过"买多少"。

绝对收益上不去，最直接的解释是仓位被两把锁压着：
  单只上限 65%、组合波动预算 22%。回撤是压住了，钱也被压在国债里。
这一轮就把这两把锁松开几档，看每多承担 1 个点回撤能换回几个点年化。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v10 import run2
from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))

CASES = [
    ("现版 65% / 波动22%", 0.65, 0.22),
    ("70% / 26%", 0.70, 0.26),
    ("80% / 30%", 0.80, 0.30),
    ("100% / 30%", 1.00, 0.30),
    ("100% / 22%", 1.00, 0.22),
    ("100% / 不控波动", 1.00, 9.9),
]


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    rows = []
    for name, cap, vol in CASES:
        full = run2(panel, core, regime_weeks=52, mom_weeks=12, cap=cap, target_vol=vol)
        ins = run2(IS, core, regime_weeks=52, mom_weeks=12, cap=cap, target_vol=vol)
        oos = run2(OOS, core, regime_weeks=52, mom_weeks=12, cap=cap, target_vol=vol)
        rows.append({
            "name": name, "cap": cap, "vol": vol,
            "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
            "sharpe": round(full["sharpe"], 3), "calmar": round(full["calmar"], 3),
            "trades": full["trades"],
            "is": round(ins["cagr"], 4), "is_mdd": round(ins["mdd"], 4),
            "oos": round(oos["cagr"], 4), "oos_mdd": round(oos["mdd"], 4),
        })
        print("{:<18} 全期 {:>6.1%} / 回撤 {:>6.1%} / 夏普 {:.2f} ｜ 样本内 {:>6.1%} ｜ 样本外 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], full["sharpe"], ins["cagr"], oos["cagr"]))

    with open(os.path.join(BASE, "backtest_v12.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
