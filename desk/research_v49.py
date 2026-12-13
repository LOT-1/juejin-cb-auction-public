# coding=utf-8
"""第四十九轮：定稿前的四个"抗打击"检查。

改了三件事：入场要近 4 周为正、卫星池剔掉与核心重叠的红利 ETF、
02 的核心换成"红利 + 200 日线闸"。前两件事在历史上都是正面的，
但历史正面不等于未来能用。这一轮只做四件事：

  1) 成本翻倍 / 三倍：edge 是不是靠低费率撑的
  2) 延后一天执行：信号是不是偷看了收盘价
  3) 逐年：是不是只靠某一年
  4) 01 的核心要不要也换成红利闸（保持两盘逻辑一致）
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
POOL = [s for s in BASE14 if s not in ("SHSE.510300", "SHSE.510880")]
WIN = dict(deadband=0.03, entry_up=4)


def ev(panel, core, core_w, vol, syms=POOL, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=vol, **kw))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    y = acct.groupby(acct.index.year).apply(lambda x: (1 + x).prod() - 1)
    return dict(full=full, wins=wins, years={int(k): float(v) for k, v in y.items()},
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"]),
                _ret=acct)


def yr(e):
    y = e["years"]
    return " ".join("%d %+5.1f%%" % (k, y[k] * 100) for k in sorted(y))


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    c3 = core_ret(panel)
    cred = core_ret(panel, parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)
    out = {}

    print("=== 一、01 进攻盘：三腿核心 vs 红利闸核心（卫星池已剔 300/880）===")
    for label, c, cw in [("三腿60/25/15 cw20", c3, 0.20),
                         ("三腿60/25/15 cw30", c3, 0.30),
                         ("红利200闸 cw20", cred, 0.20),
                         ("红利200闸 cw30", cred, 0.30)]:
        e = ev(panel, c, cw, 0.30)
        out["01-" + label] = e
        print(rep(label, e, e["sat"]))

    print("\n=== 二、02 稳健盘定稿（红利200闸 cw60 vol22）===")
    e02 = ev(panel, cred, 0.60, 0.22)
    out["02-定稿"] = e02
    print(rep("02 定稿", e02, e02["sat"]))
    print("  逐年 " + yr(e02))

    print("\n=== 三、成本抗压（01 三腿cw20 与 02 定稿）===")
    for mult, cost in ((1.0, COST), (1.5, COST * 1.5), (2.0, COST * 2.0), (3.0, COST * 3.0)):
        e1 = ev(panel, c3, 0.20, 0.30, cost=cost)
        e2 = ev(panel, cred, 0.60, 0.22, cost=cost)
        out["cost%.1f-01" % mult] = e1
        out["cost%.1f-02" % mult] = e2
        print("  成本×%.1f  01 %5.1f%%/%6.1f%%  02 %5.1f%%/%6.1f%%" % (
            mult, e1["full"]["cagr"] * 100, e1["full"]["mdd"] * 100,
            e2["full"]["cagr"] * 100, e2["full"]["mdd"] * 100))

    print("\n=== 四、延后一天执行（lag=2）===")
    e1 = ev(panel, c3, 0.20, 0.30, lag=2)
    e2 = ev(panel, cred, 0.60, 0.22, lag=2)
    out["lag2-01"] = e1
    out["lag2-02"] = e2
    print(rep("01 lag2", e1, e1["sat"]))
    print(rep("02 lag2", e2, e2["sat"]))

    print("\n=== 五、逐年（01 三腿cw20）===")
    print("  " + yr(out["01-三腿60/25/15 cw20"]))

    print("\n=== 六、与现行版逐项对照 ===")
    base1 = ev(panel, c3, 0.20, 0.30, syms=BASE14, entry_up=0, deadband=0.0)
    base2 = ev(panel, c3, 0.60, 0.22, syms=BASE14, entry_up=0, deadband=0.0)
    out["base-01"] = base1
    out["base-02"] = base2
    print(rep("01 现行", base1, base1["sat"]))
    print(rep("01 升级", out["01-三腿60/25/15 cw20"], out["01-三腿60/25/15 cw20"]["sat"]))
    print(rep("02 现行", base2, base2["sat"]))
    print(rep("02 升级", e02, e02["sat"]))

    with open(os.path.join(BASE, "research_v49.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "years": v["years"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v49.json")


if __name__ == "__main__":
    main()
