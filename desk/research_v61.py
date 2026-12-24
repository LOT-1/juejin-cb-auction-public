# coding=utf-8
"""第六十一轮：单只加池——一只一只试，不搞"一次加七只"那种混在一起看不清的。

历史上"扩池 7 只"整体只有 15.3%，说明加一堆会把动量摊薄。但单只加进去不一样：
只有当它真的挤进前二时才会改变持仓，其余时间它只是多了一个候选。
标准（比摘标的更严，因为加池天然有样本内挑樱桃的风险）：
两个盘年化都要 +≥0.8 个点、回撤都不能变差，才算候选；候选再单独立项做抗压。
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

PARTS = {"01": ((0.60, 0.25, 0.15), 0, 0.20, "01进攻"),
         "02": ((0.85, 0.00, 0.15), 200, 0.60, "02稳健")}

CAND = ["SHSE.512400", "SHSE.515220", "SHSE.512660", "SHSE.512800",
        "SHSE.159928", "SHSE.512170", "SHSE.516160", "SHSE.159611",
        "SHSE.159869", "SHSE.513330", "SHSE.159985", "SHSE.513520",
        "SHSE.511380"]


def go(panel, tag, pool):
    core = S.core_ret(panel, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
    r = bt.run2(panel, pool, **S.sat_params(PARTS[tag][3]))
    return stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST)), r["trades"]


def main():
    base = list(S.UNIVERSE)
    need = base + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    probe = load_panel(need + CAND).loc[:S.RESEARCH_END]
    have = [c for c in CAND if c in probe.columns]
    print("有数据可试：%d 只：%s" % (len(have), " ".join(have)))
    panel = load_panel(need + have).loc[:S.RESEARCH_END]
    base_s = {t: go(panel, t, base)[0] for t in ("01", "02")}
    for t in ("01", "02"):
        s = base_s[t]
        print("基线 %s 年化 %.2f%% 回撤 %.2f%% 卡玛 %.2f" %
              (t, s["cagr"] * 100, s["mdd"] * 100, s["cagr"] / abs(s["mdd"])))

    out = {}
    for c in have:
        res = {}
        for t in ("01", "02"):
            s, tr = go(panel, t, base + [c])
            res[t] = s
        d1 = (res["01"]["cagr"] - base_s["01"]["cagr"]) * 100
        d2 = (res["02"]["cagr"] - base_s["02"]["cagr"]) * 100
        dd1 = (res["01"]["mdd"] - base_s["01"]["mdd"]) * 100
        dd2 = (res["02"]["mdd"] - base_s["02"]["mdd"]) * 100
        flag = "  <<< 候选" if (d1 >= 0.8 and d2 >= 0.8 and dd1 <= 0.05 and dd2 <= 0.05) else ""
        print("加 %-12s 01 %6.2f%%(%+5.2f) 回撤 %6.2f%%(%+5.2f) | 02 %6.2f%%(%+5.2f) 回撤 %6.2f%%(%+5.2f)%s"
              % (c, res["01"]["cagr"] * 100, d1, res["01"]["mdd"] * 100, dd1,
                 res["02"]["cagr"] * 100, d2, res["02"]["mdd"] * 100, dd2, flag))
        out[c] = {t: dict(full=res[t]) for t in ("01", "02")}

    with open(os.path.join(BASE, "research_v61_add.json"), "w", encoding="utf-8") as f:
        json.dump({"base": {t: dict(full=base_s[t]) for t in ("01", "02")}, "add": out},
                  f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v61_add.json")


if __name__ == "__main__":
    main()
