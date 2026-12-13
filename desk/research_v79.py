# -*- coding: utf-8 -*-
"""第七十九轮（修正版）：用 60 秒线逐日重放卫星腿，只换执行方式、不换选股信号。

  E0 现役：信号日次日开盘买；收盘跌破 40 日线，当日收盘卖
  E1 +盘中止损：10:30 已跌破 40 日线且低于当日均价线，就 10:30 卖（当天剩余时间空仓）
  E2 只加买入复核：10:00 新买入标的既不在均价线上、也不在昨收上方，等到收盘再买
  E3 E1+E2
核心腿不参与，最后按 20/80 合成。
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
DEF = S.RISK
EV = []


def load_min(sym):
    p = os.path.join(MIN, sym.replace(".", "_") + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["eob"])
    df["date"] = df["eob"].dt.normalize()
    df["hm"] = df["eob"].dt.strftime("%H:%M")
    return df


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params("01进攻"))
    ma40 = panel.rolling(S.STOP_MA).mean().shift(1)
    prev_close = panel.shift(1)

    syms = list(S.UNIVERSE) + [DEF]
    bars = {}
    for s in syms:
        d = load_min(s)
        if d is None:
            print("缺分钟数据 %s" % s)
            continue
        bars[s] = {dt: g for dt, g in d.groupby("date")}

    days = [d for d in panel.index if d >= WIN]
    sigs = {d: r["_sig"][d] for d in r["_sig"]}

    def q(sym, dt, ck):
        g = bars.get(sym, {}).get(dt)
        if g is None or not len(g):
            return np.nan
        if ck == "open":
            return float(g["open"].iloc[0])
        if ck == "close":
            return float(g["close"].iloc[-1])
        up = g[g["hm"] <= ck]
        return float(up["close"].iloc[-1]) if len(up) else np.nan

    def vw(sym, dt, ck):
        g = bars.get(sym, {}).get(dt)
        if g is None or not len(g):
            return np.nan
        up = g[g["hm"] <= ck]
        v = float(up["volume"].sum())
        return float(up["amount"].sum()) / v if v > 0 else np.nan

    def run(stop_intraday, buy_check):
        w = {s: 0.0 for s in syms}
        pend = None
        rets, dates = [], []
        for dt in days:
            delay = {}
            if pend is not None:
                turn = sum(abs(pend.get(s, 0.0) - w.get(s, 0.0)) for s in syms)
                eqcost = COST * turn
                if buy_check:
                    for s in syms:
                        if pend.get(s, 0.0) > w.get(s, 0.0) + 1e-9:
                            po, p10, pc = q(s, dt, "open"), q(s, dt, "10:00"), q(s, dt, "close")
                            v, pv = vw(s, dt, "10:00"), prev_close[s].loc[dt]
                            if not (pd.isna(po) or pd.isna(p10) or pd.isna(pc) or pd.isna(v) or pd.isna(pv)):
                                if p10 < v and p10 < pv:
                                    delay[s] = (po, pc)
                w = {s: pend.get(s, 0.0) for s in syms}
                pend = None
            else:
                eqcost = 0.0

            r_day = 0.0
            for s in syms:
                ww = w.get(s, 0.0)
                if ww <= 0:
                    continue
                po, p30, pc = q(s, dt, "open"), q(s, dt, "10:30"), q(s, dt, "close")
                if pd.isna(po) or pd.isna(pc) or po <= 0:
                    continue
                ma = ma40.loc[dt, s] if s in ma40.columns else np.nan
                if stop_intraday and not pd.isna(ma) and not pd.isna(p30):
                    v = vw(s, dt, "10:30")
                    if not pd.isna(v) and p30 < ma and p30 < v:
                        r_day += ww * (p30 / po - 1)
                        w[s] = 0.0
                        w[DEF] = w.get(DEF, 0.0) + ww
                        EV.append(dict(kind="exit", date=str(dt.date()), sym=s, w=ww,
                                       rest=pc / p30 - 1))
                        continue
                if s in delay:
                    r_day += 0.0
                else:
                    r_day += ww * (pc / po - 1)

            for s in syms:
                if s == DEF or w.get(s, 0.0) <= 0:
                    continue
                ma = ma40.loc[dt, s] if s in ma40.columns else np.nan
                pc = q(s, dt, "close")
                if pd.isna(ma) or pd.isna(pc):
                    continue
                if pc < ma:
                    eqcost += COST * w[s] * 2
                    w[DEF] = w.get(DEF, 0.0) + w[s]
                    w[s] = 0.0

            if dt in sigs:
                pend = dict(sigs[dt])
            rets.append(r_day - eqcost)
            dates.append(dt)
        return pd.Series(rets, index=dates)

    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    res = {}
    for so, bc, nm in ((False, False, "E0 现役"), (True, False, "E1 +盘中止损"),
                       (False, True, "E2 +买入复核"), (True, True, "E3 两者都加")):
        rr = run(so, bc)
        acct = blend_multi([core.loc[WIN:], rr], [0.20, 0.80], COST)
        s = stats(acct)
        res[nm] = dict(sat_cum=float((1 + rr).prod() - 1), cagr=s["cagr"], mdd=s["mdd"], sharpe=s["sharpe"])
        print("%-16s 卫星累计 %+7.2f%% | 合成 年化 %7.2f%% 回撤 %6.2f%% 夏普 %5.2f"
              % (nm, res[nm]["sat_cum"] * 100, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    e = pd.DataFrame([x for x in EV if x["kind"] == "exit"])
    if len(e):
        e = e.drop_duplicates(subset=["date", "sym"])
        print("\n盘中止损事件 %d 个：卖后到收盘 %+.3f%%（正=卖对了），平均权重 %.2f"
              % (len(e), e["rest"].mean() * 100, e["w"].mean()))
        for _, x in e.iterrows():
            print("   %s %-10s w=%.2f 之后 %+6.3f%%" % (x["date"], x["sym"], x["w"], x["rest"] * 100))

    with open(os.path.join(BASE, "research_v79.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("OUT research_v79.json")


if __name__ == "__main__":
    main()
