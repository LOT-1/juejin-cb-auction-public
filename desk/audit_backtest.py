# -*- coding: utf-8 -*-
"""策略体检台：任何一次"升级"在写进生产之前，先过这四问。

1. 全期年化 / 回撤（这是大家最爱引用的那个数，也是最容易被池子污染的）
2. 拿掉最好的两年还剩下多少（2020、2025）
3. 换成一个能事先声明的池子（窄基行业 / 流动性前 N），还剩多少
4. 池子固定，只把排序换成随机，动量到底赢多少

用法：
    python audit_backtest.py                 # 体检现役配置
    python audit_backtest.py --draws 30      # 多抽几次
"""
import argparse
import json
import os
import random
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import backtest_v10 as bt
import strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats

BAD = ("债", "货币", "黄金", "白银", "豆粕", "原油", "能源化工", "有色期货")
BROAD = ("沪深300", "上证50", "中证500", "中证1000", "上证180", "中证800", "深证100",
         "中证100", "全指", "综指", "A50", "创业板", "科创50", "上证综指", "中证A",
         "180", "380", "MSCI", "标普")
START = pd.Timestamp("2019-01-21")
LUCKY = (2020, 2025)


def cg(x):
    if len(x) < 100:
        return float("nan")
    n = (x.index[-1] - x.index[0]).days / 365.25
    return float((1 + x).prod() ** (1 / n) - 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=20)
    ap.add_argument("--tag", default="current")
    ap.add_argument("--profile", default="01进攻")
    a = ap.parse_args()

    d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
    d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
    nm = dict(zip(d.symbol, d.sec_name))
    syms = [s for s in d.symbol if os.path.exists(
        os.path.join(BASE, "data", s.replace(".", "_") + ".csv"))]
    panel = load_panel(list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK])))
    amt = {}
    for s in syms:
        p = os.path.join(BASE, "data", s.replace(".", "_") + ".csv")
        df = pd.read_csv(p).rename(columns={"date": "eob"}).set_index("eob").sort_index()
        amt[s] = float((pd.to_numeric(df["volume"], errors="coerce")
                        * pd.to_numeric(df["close"], errors="coerce")).tail(250).mean())
    am = pd.Series(amt)
    pool = [s for s in syms if am.get(s, 0) >= 1e7
            and not any(k in str(nm.get(s, "")) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    narrow = [s for s in pool if not any(k in str(nm.get(s, "")) for k in BROAD)]

    prof = S.PROFILES[a.profile]
    cw = prof["core_w"]
    base = dict(S.sat_params(a.profile))
    core = S.core_ret(panel.loc[START:], parts=prof["parts"], risk_ma=prof["risk_ma"],
                      gold_ma=S.GOLD_GATE_MA)

    def one(univ, **kw):
        r = bt.run2(panel.loc[START:], univ, **{**base, **kw})
        return r["_ret"]

    def blended(ret):
        return stats(blend_multi([core, ret], [cw, 1 - cw], COST))

    r0 = one(list(S.UNIVERSE))
    s0 = blended(r0)
    y = r0.groupby(r0.index.year).apply(lambda x: (1 + x).prod() - 1)
    keep = [i for i in y.index if i not in LUCKY]
    p = 1.0
    for i in keep:
        p *= 1 + y[i]
    yrs = sum(1.0 for _ in keep) * 0  # placeholder
    span = (r0.index[-1] - r0.index[0]).days / 365.25 - 2.0
    ex = p ** (1 / span) - 1

    print("=" * 62)
    print("策略体检  %s" % a.tag)
    print("=" * 62)
    print("① 全期          年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f"
          % (s0["cagr"] * 100, s0["mdd"] * 100, s0["cagr"] / abs(s0["mdd"])))
    print("② 拿掉 2020/2025 卫星年化 %6.2f%%（其余 %.1f 年）" % (ex * 100, span))

    s_n = blended(one(narrow))
    s_a = blended(one(pool))
    print("③ 可声明池：窄基 %d 只 %6.2f%% / 全池 %d 只 %6.2f%%"
          % (len(narrow), s_n["cagr"] * 100, len(pool), s_a["cagr"] * 100))

    random.seed(20261206)
    np.random.seed(20261206)
    pool_draws = [blended(one(random.sample(pool, 11)))["cagr"] for _ in range(a.draws)]
    mon = [blended(one(list(S.UNIVERSE), rand_seed=5000 + i))["cagr"] for i in range(a.draws)]
    print("④ 随机池 %d 次：中位 %5.2f%%  最好 %5.2f%%   现役 %5.2f%%  超过 %d/%d"
          % (a.draws, np.median(pool_draws) * 100, max(pool_draws) * 100, s0["cagr"] * 100,
             sum(1 for x in pool_draws if x < s0["cagr"]), a.draws))
    print("⑤ 随机排序 %d 次：中位 %5.2f%%  90 分位 %5.2f%%  现役 %5.2f%%  超过 %d/%d"
          % (a.draws, np.median(mon) * 100, np.percentile(mon, 90) * 100, s0["cagr"] * 100,
             sum(1 for x in mon if x < s0["cagr"]), a.draws))
    verdict = "可复现" if s0["cagr"] < max(pool_draws) else "不可复现（池子贡献过大）"
    print("-" * 62)
    print("结论：%s" % verdict)
    out = dict(tag=a.tag, full=float(s0["cagr"]), mdd=float(s0["mdd"]),
               ex_lucky=float(ex), narrow=float(s_n["cagr"]), pool=float(s_a["cagr"]),
               pool_draws=[float(x) for x in pool_draws],
               monkey=[float(x) for x in mon], verdict=verdict)
    with open(os.path.join(BASE, "audit_%s.json" % a.tag), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT audit_%s.json" % a.tag)


if __name__ == "__main__":
    main()
