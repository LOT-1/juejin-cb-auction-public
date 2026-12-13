# -*- coding: utf-8 -*-
"""第七十八轮：盘中止损要经得起"不偷看"——用 10:00/10:30 当时就能看到的信息做判断。

第七十七轮那个"止损日 10:00 卖比收盘卖少亏 0.56 个点"是作弊的：收盘破不破 40 日线，
10:00 时并不知道。合法的问题是：
  在 10:00（或 10:30），价格已经跌破 40 日线、且低于当日均价线，
  这时候卖，和"等收盘再说"比，谁更好？
这个条件下会包含"盘中破位、收盘又拉回来"的假信号，必须一起算进去。
"""
import json
import os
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

MIN = os.path.join(BASE, "data_min")
WIN = pd.Timestamp("2026-06-09")


def min_day(sym):
    p = os.path.join(MIN, sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p, parse_dates=["eob"])
    df["date"] = df["eob"].dt.normalize()
    df["hm"] = df["eob"].dt.strftime("%H:%M")
    return df


def px(day, ck):
    up = day[day["hm"] <= ck]
    return float(up["close"].iloc[-1]) if len(up) else np.nan


def vw(day, ck):
    up = day[day["hm"] <= ck]
    if not len(up):
        return np.nan
    v = float(up["volume"].sum())
    return float(up["amount"].sum()) / v if v > 0 else np.nan


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params("01进攻"))
    ma40 = panel.rolling(S.STOP_MA).mean().shift(1)     # 昨天的 40 日线，盘中就知道

    cache = {}
    def md(sym):
        if sym not in cache:
            cache[sym] = min_day(sym)
        return cache[sym]

    # 逐日跟踪持仓（按引擎口径：信号日次日生效，止损在收盘触发）
    held, rows = {}, []
    for dt in panel.index:
        if dt < WIN:
            continue
        for sym in list(held):
            ma = ma40.loc[dt, sym] if sym in ma40.columns else np.nan
            if pd.isna(ma):
                continue
            day = md(sym)
            d = day[day["date"] == dt]
            if len(d) < 100:
                continue
            for ck in ("10:00", "10:30", "11:30", "14:00"):
                p, v = px(d, ck), vw(d, ck)
                if pd.isna(p) or pd.isna(v):
                    continue
                below_ma = p < ma
                below_vw = p < v
                if below_ma and below_vw:
                    rows.append(dict(date=dt, sym=sym, ck=ck, p=p, close=float(d["close"].iloc[-1]),
                                     rc=float(d["close"].iloc[-1]) / p - 1,
                                     broke_close=bool(panel.loc[dt, sym] < ma)))
        if dt in r["_sig"]:
            held = {s: w for s, w in r["_sig"][dt].items() if s in S.UNIVERSE and w > 0.01}

    t = pd.DataFrame(rows)
    print("盘中触发（跌破40日线且低于均价线）次数 %d" % len(t))
    if len(t):
        for ck in ("10:00", "10:30", "11:30", "14:00"):
            s = t[t["ck"] == ck]
            if not len(s):
                continue
            print("  %s 触发 %2d 次：触发后到收盘 %+.3f%%（其中收盘真破位 %d 次 %+.3f%%，假信号 %d 次 %+.3f%%）"
                  % (ck, len(s), s["rc"].mean() * 100,
                     s["broke_close"].sum(), s.loc[s["broke_close"], "rc"].mean() * 100,
                     (~s["broke_close"]).sum(), s.loc[~s["broke_close"], "rc"].mean() * 100))
        best = t[t["ck"] == "10:00"]
        if len(best):
            print("  10:00 版：提前卖 vs 收盘卖 的差 = %+.3f%%（正=提前卖更好）"
                  % (-best["rc"].mean() * 100))

    # 组合层：把"10:00 双破位就卖"写成一个粗糙的日频覆盖，看窗口内的净值差
    def sim(intraday):
        held, rets = {}, []
        for dt in panel.index:
            base = r["_ret"].get(dt, 0.0) if dt in r["_ret"].index else 0.0
            adj = 0.0
            if intraday:
                for sym, w in list(held.items()):
                    ma = ma40.loc[dt, sym] if sym in ma40.columns else np.nan
                    if pd.isna(ma):
                        continue
                    day = md(sym)
                    d = day[day["date"] == dt]
                    if len(d) < 100:
                        continue
                    p, v = px(d, "10:00"), vw(d, "10:00")
                    if pd.isna(p) or pd.isna(v):
                        continue
                    if p < ma and p < v and panel.loc[dt, sym] >= ma:
                        # 引擎今天不卖（收盘没破），但我们 10:00 卖了：赚/亏这段价差
                        adj += w * (float(d["close"].iloc[-1]) / p - 1) * -1
            rets.append((dt, base + adj))
            if dt in r["_sig"]:
                held = {s: w for s, w in r["_sig"][dt].items() if s in S.UNIVERSE and w > 0.01}
        idx, vals = zip(*rets)
        return pd.Series(vals, index=list(idx))

    a = sim(False).loc[WIN:]
    b = sim(True).loc[WIN:]
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    for nm, rr in (("现役（收盘止损）", a), ("10:00 双破位提前止损", b)):
        acct = blend_multi([core.loc[WIN:], rr], [0.20, 0.80], COST)
        s = stats(acct)
        print("%-22s 窗口内 年化 %7.2f%%  回撤 %6.2f%%  夏普 %5.2f"
              % (nm, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    with open(os.path.join(BASE, "research_v78.json"), "w", encoding="utf-8") as f:
        json.dump({"triggers": t.to_dict("records") if len(t) else [],
                   "cum_base": float((1 + a).prod() - 1),
                   "cum_intraday": float((1 + b).prod() - 1)},
                  f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v78.json")


if __name__ == "__main__":
    main()
