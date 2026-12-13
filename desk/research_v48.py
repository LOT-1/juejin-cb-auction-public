# coding=utf-8
"""第四十八轮：核心腿换成"红利 + 200 日线闸"到底站不站得住。

上一轮冒出来的最大一件：02 稳健盘把核心从 红利60/国债25/黄金15 换成
100% 红利（跌破 200 日线那份转国债），年化 15.3%→16.5%、回撤 −9.4%→−8.1%、
卡玛 1.63→2.03。三样一起变好，太像过拟合，所以这一轮专门拆它：

  1) 均线长度 150 / 200 / 250，看是不是只有 200 好（孤点=不可信）
  2) 子区间逐年，看是不是只在某一段撑起来的
  3) 与卫星池里的 510880（红利）是否重叠，重叠了要不要剔
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
from research_v44 import core_ret, BASE14, rep, windows

RISK = "SHSE.512890"
BOND = "SHSE.511260"
GOLD = "SHSE.518880"
NO300 = [s for s in BASE14 if s != "SHSE.510300"]
NO300_880 = [s for s in NO300 if s != "SHSE.510880"]
WIN = dict(deadband=0.03, entry_up=4)


def ev(panel, syms, core, core_w, vol, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=vol, **kw))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    years = {}
    y = acct.groupby(acct.index.year).apply(lambda x: (1 + x).prod() - 1)
    for k, v in y.items():
        years[int(k)] = float(v)
    return dict(full=full, wins=wins, years=years,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"]),
                _ret=acct)


def yr(evd):
    y = evd["years"]
    return " ".join("%d %+5.1f%%" % (k, y[k] * 100) for k in sorted(y))


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    out = {}

    print("=== 一、红利腿均线长度（02 口径 cw=0.60 vol=0.22）===")
    for ma in (150, 180, 200, 220, 250):
        c = core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=ma, gold_gate=False)
        s = stats(c)
        e = ev(panel, NO300, c, 0.60, 0.22, **WIN)
        out["red200-%d" % ma] = e
        print(rep("红利%d闸 cw60" % ma, e, e["sat"]) +
              "  核心 %.1f%%/%5.1f%%/%.2f" % (s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    print("\n=== 二、均线闸值不值得（三腿 vs 两腿 vs 纯红利）===")
    variants = [
        ("现行 60/25/15", core_ret(panel)),
        ("红利200闸 60/25/15", core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=200)),
        ("纯红利无闸", core_ret(panel, parts=(1.0, 0.0, 0.0), gold_gate=False)),
        ("纯红利200闸", core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)),
        ("红利200闸85+金15", core_ret(panel, parts=(0.85, 0.0, 0.15), risk_ma=200)),
    ]
    for label, c in variants:
        s = stats(c)
        e = ev(panel, NO300, c, 0.60, 0.22, **WIN)
        out["02-" + label] = e
        print(rep(label, e, e["sat"]) +
              "  核心 %.1f%%/%5.1f%%/%.2f" % (s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    print("\n=== 三、逐年（02，看是不是只靠某一年）===")
    for label in ("现行 60/25/15", "纯红利200闸", "红利200闸 60/25/15"):
        print("  %-16s %s" % (label, yr(out["02-" + label])))

    print("\n=== 四、卫星池是否该剔 510880（与核心重叠）===")
    c = core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)
    for label, syms in [("留510880", NO300), ("剔510880", NO300_880)]:
        e = ev(panel, syms, c, 0.60, 0.22, **WIN)
        out["02-" + label] = e
        print(rep(label, e, e["sat"]))
        e1 = ev(panel, syms, core_ret(panel), 0.20, 0.30, **WIN)
        out["01-" + label] = e1
        print(rep("  (01口径) " + label, e1, e1["sat"]))

    print("\n=== 五、01 进攻盘：核心换成红利闸，值不值 ===")
    for label, c in [("现行三腿", core_ret(panel)),
                     ("纯红利200闸", core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False))]:
        for cw in (0.10, 0.20, 0.30):
            e = ev(panel, NO300, c, cw, 0.30, **WIN)
            out["01-%s-cw%.2f" % (label, cw)] = e
            print(rep("%s cw%.0f%%" % (label, cw * 100), e, e["sat"]))

    print("\n=== 六、02 波动预算（纯红利200闸 cw60）===")
    for vol in (0.18, 0.22, 0.26, 0.30):
        e = ev(panel, NO300, c, 0.60, vol, **WIN)
        out["02-vol%.2f" % vol] = e
        print(rep("vol %.2f" % vol, e, e["sat"]))

    with open(os.path.join(BASE, "research_v48.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "years": v["years"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v48.json")


if __name__ == "__main__":
    main()
