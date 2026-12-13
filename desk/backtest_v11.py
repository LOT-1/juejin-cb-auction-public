# coding=utf-8
"""第十一轮：在修好的引擎上重新验证两个关键参数。

当初把动量窗口定在 12 周、风控均线定在 40 周，用的是掺了 NaN 的周线——
40 周线在 68% 的周次里是 NaN，比较结果恒为"未跌破"，风控等于不存在。
在那套数据上选出来的"最优点"，未必是真实的最优点。

所以这一轮不引入任何新想法，只把当年那两个参数在小范围里重扫一遍：
动量窗口 8/12/16 周 × 风控均线 26/40/52 周，共 9 组。
样本内、样本外、全期三段一起看，只有两段都不差的才算数。
"""
import json
import os

from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS
from backtest_v10 import run2

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    print("%-18s %22s %22s" % ("动量/风控", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    print("-" * 66)
    rows = []
    for mw in (8, 12, 16):
        for rw in (26, 40, 52):
            kw = dict(mom_weeks=mw, regime_weeks=rw)
            a = run2(IS, core, **kw)
            b = run2(OOS, core, **kw)
            rows.append((mw, rw, a, b, kw))
            mark = "  <= 现版" if (mw, rw) == (12, 40) else ""
            print("%dw / %dw          %5.1f%%/%6.1f%%/%.2f   %5.1f%%/%6.1f%%/%.2f%s" % (
                mw, rw, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
                b["cagr"] * 100, b["mdd"] * 100, b["sharpe"], mark))

    print("\n==== 全期 ====")
    print("%-18s %7s %7s %7s %8s   %s" % ("动量/风控", "年化", "回撤", "夏普", "调仓次", "2021~2024"))
    payload = []
    for mw, rw, a, b, kw in rows:
        r = run2(panel, core, **kw)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        print("%dw / %dw          %6.1f%% %6.1f%% %7.2f %8d   %+6.1f%%" % (
            mw, rw, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"], (mid - 1) * 100))
        payload.append({"mom": mw, "regime": rw,
                        "is": {k: v for k, v in a.items() if k not in ("_ret", "_sig")},
                        "oos": {k: v for k, v in b.items() if k not in ("_ret", "_sig")},
                        "full": {k: v for k, v in r.items() if k not in ("_ret", "_sig")},
                        "mid": float(mid - 1),
                        "yearly": {str(i): float(v) for i, v in y.items()}})

    # 两段都不输现版才算改进
    base = [p for p in payload if p["mom"] == 12 and p["regime"] == 40][0]
    print("\n==== 两段都不输现版的 ====")
    found = False
    for p in payload:
        if p["is"] is base["is"]:
            continue
        if (p["is"]["cagr"] >= base["is"]["cagr"] and p["oos"]["cagr"] >= base["oos"]["cagr"]
                and p["is"]["mdd"] >= base["is"]["mdd"] and p["oos"]["mdd"] >= base["oos"]["mdd"]):
            found = True
            print("%dw/%dw 内 %.1f%% 外 %.1f%%" % (p["mom"], p["regime"],
                                                  p["is"]["cagr"] * 100, p["oos"]["cagr"] * 100))
    if not found:
        print("无。现版 12w/40w 在样本内外都处于不被占优的位置。")

    with open(os.path.join(BASE, "backtest_v11.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v11.json")


if __name__ == "__main__":
    main()
