# coding=utf-8
"""第十四轮：把"开关"改成"旋钮"。

现版的判断只有两档：指数在 52 周线上就满仓权益，跌破就 100% 国债。
震荡市里这条线被反复穿越，仓位就在 100% 和 0 之间来回跳，每次都付一次成本。
第十三轮证明了不能把开关整个拿掉（回撤从 −20.7% 飙到 −36.5%），所以换个做法：

偏离度决定仓位。指数比 52 周线低 band 以上 → 空仓；高 band 以上 → 满仓；
中间按偏离度线性铺开。再配一个变动死区，仓位挪动不够一档就不动。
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
        ("现版 二值开关", dict(regime="index")),
        ("连续 ±3%（死区10%）", dict(regime="none", graded_band=0.03, graded_step=0.10)),
        ("连续 ±5%（死区10%）", dict(regime="none", graded_band=0.05, graded_step=0.10)),
        ("连续 ±8%（死区10%）", dict(regime="none", graded_band=0.08, graded_step=0.10)),
        ("连续 ±5%（不死区）", dict(regime="none", graded_band=0.05, graded_step=0.0)),
        ("连续 ±5%（死区20%）", dict(regime="none", graded_band=0.05, graded_step=0.20)),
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

    with open(os.path.join(BASE, "backtest_v14.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
