# coding=utf-8
"""第十六轮：把选标信号的"时间尺度"拉长。

现在动量打分是 4 周涨 40% + 12 周涨 60%，均线也用 12 周。12 周在震荡市里
太短，容易追在半山腰。把窗口拉到 16/20/26 周看看——这不是简单调参，是换
一个观察尺度：更长的窗口对"假突破"不敏感，代价是反应慢半拍。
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

    cases = [
        ("v9 基准 12 周", dict(regime="none", graded_band=0.02, mom_weeks=12)),
        ("16 周", dict(regime="none", graded_band=0.02, mom_weeks=16)),
        ("20 周", dict(regime="none", graded_band=0.02, mom_weeks=20)),
        ("26 周", dict(regime="none", graded_band=0.02, mom_weeks=26)),
        ("12 周 + 取 3 只", dict(regime="none", graded_band=0.02, mom_weeks=12, top_n=3)),
        ("20 周 + 取 3 只", dict(regime="none", graded_band=0.02, mom_weeks=20, top_n=3)),
    ]

    rows = []
    for name, kw in cases:
        mw = kw.pop("mom_weeks")
        full = run2(panel, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        ins = run2(IS, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        oos = run2(OOS, core, regime_weeks=52, cap=0.85, mom_weeks=mw, **kw)
        rows.append({"name": name, "cagr": round(full["cagr"], 4), "mdd": round(full["mdd"], 4),
                     "sharpe": round(full["sharpe"], 4), "trades": full["trades"],
                     "is": round(ins["cagr"], 4), "is_mdd": round(ins["mdd"], 4),
                     "oos": round(oos["cagr"], 4), "oos_mdd": round(oos["mdd"], 4)})
        print("{:<18} 全期 {:>6.1%} 回撤 {:>6.1%} 夏普 {:.2f} 调仓{:>4} | 内 {:>6.1%} 外 {:>6.1%}".format(
            name, full["cagr"], full["mdd"], full["sharpe"], full["trades"], ins["cagr"], oos["cagr"]))

    with open(os.path.join(BASE, "backtest_v16.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
