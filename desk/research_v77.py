# -*- coding: utf-8 -*-
"""第七十七轮：把分时的信息只用在"执行"上——买的时点与卖的时点。

第七十六轮已经知道：10:00 站上 0 轴，10:00→收盘这一段平均 +0.071%，
站不上的 −0.080%，差 0.152 个百分点；站上均价线这个条件在 10:00 还没生效，
要到 10:30 之后才有（10:30 差 0.087、11:30 差 0.247、14:00 差 0.195）。

但"有信息"不等于"能赚钱"。真正能落地的是两个执行问题：
1. 止损：现役是收盘破 40 日线、次日开盘卖。如果当天 10:30 就已经"又破位又在均价线下"，
   是不是该当天就卖，少亏那一截？
2. 建仓：现役是次日开盘买。如果等到 10:00 看一眼强弱再买，代价（开盘→10:00 的价差）
   和收益（避开当天就崩的）哪个大？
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

MIN = os.path.join(BASE, "data_min")
DATA = os.path.join(BASE, "data")


def daily_ohlc(sym):
    p = os.path.join(DATA, sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date").sort_index()
    return df


def min_day(sym):
    p = os.path.join(MIN, sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p, parse_dates=["eob"])
    df["date"] = df["eob"].dt.normalize()
    df["hm"] = df["eob"].dt.strftime("%H:%M")
    return df


def price_at(day, ck):
    up = day[day["hm"] <= ck]
    if len(up) == 0:
        return np.nan
    return float(up["close"].iloc[-1])


def vwap_at(day, ck):
    up = day[day["hm"] <= ck]
    if len(up) == 0:
        return np.nan
    v = float(up["volume"].sum())
    return float(up["amount"].sum()) / v if v > 0 else np.nan


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params("01进攻"))
    ma40 = panel.rolling(S.STOP_MA).mean()

    win_start = pd.Timestamp("2026-06-09")
    # 分钟窗口内的换仓执行日
    sig_dates = sorted([d for d in r["_sig"] if d >= win_start - pd.Timedelta(days=10)])
    print("窗口内换仓信号日 %d 个：%s" % (len(sig_dates), ", ".join(d.strftime("%m-%d") for d in sig_dates)))

    min_cache = {}
    def md(sym):
        if sym not in min_cache:
            min_cache[sym] = min_day(sym)
        return min_cache[sym]

    # ---------- 1. 建仓时点 ----------
    rows = []
    for d in sig_dates:
        k = panel.index.searchsorted(d, side="right")
        if k >= len(panel.index):
            continue
        nxt = panel.index[k]
        if nxt < win_start:
            continue
        for sym, w in r["_sig"][d].items():
            if sym not in S.UNIVERSE or w <= 0.01:
                continue
            md_ = md(sym)
            day = md_[md_["date"] == nxt]
            if len(day) < 100:
                continue
            o = float(day["open"].iloc[0])
            p10 = price_at(day, "10:00")
            p30 = price_at(day, "10:30")
            c = float(day["close"].iloc[-1])
            rows.append(dict(date=nxt, sym=sym, w=w, open=o, p1000=p10, p1030=p30, close=c,
                             d10=p10 / o - 1, d30=p30 / o - 1, dc=c / o - 1))
    entry = pd.DataFrame(rows)
    print("\n==== 建仓时点（n=%d 笔）====" % len(entry))
    if len(entry):
        print("开盘→10:00  均值 %+.3f%%  中位 %+.3f%%  标准差 %.3f%%"
              % (entry["d10"].mean() * 100, entry["d10"].median() * 100, entry["d10"].std() * 100))
        print("开盘→10:30  均值 %+.3f%%  中位 %+.3f%%" % (entry["d30"].mean() * 100, entry["d30"].median() * 100))
        print("开盘→收盘   均值 %+.3f%%" % (entry["dc"].mean() * 100))
        strong = entry["d10"] > 0
        print("10:00 已强（当日涨）%d 笔，其后到收盘 %+.3f%%；10:00 弱 %d 笔，其后到收盘 %+.3f%%"
              % (strong.sum(), entry.loc[strong, "close"].div(entry.loc[strong, "p1000"]).sub(1).mean() * 100,
                 (~strong).sum(), entry.loc[~strong, "close"].div(entry.loc[~strong, "p1000"]).sub(1).mean() * 100))

    # ---------- 2. 止损时点 ----------
    srows = []
    held = {}
    for dt in panel.index:
        if dt in r["_sig"]:
            held = {s: w for s, w in r["_sig"][dt].items() if s in S.UNIVERSE and w > 0.01}
        if dt < win_start:
            continue
        for sym in list(held):
            if sym not in panel.columns or pd.isna(ma40.loc[dt, sym]):
                continue
            if panel.loc[dt, sym] < ma40.loc[dt, sym]:
                md_ = md(sym)
                day = md_[md_["date"] == dt]
                if len(day) < 100:
                    continue
                prev = panel[sym].shift(1).loc[dt]
                o = float(day["open"].iloc[0])
                p10 = price_at(day, "10:00")
                p30 = price_at(day, "10:30")
                c = float(day["close"].iloc[-1])
                v30 = vwap_at(day, "10:30")
                srows.append(dict(date=dt, sym=sym, open=o, p1000=p10, p1030=p30, close=c,
                                  r10=p10 / prev - 1, r30=p30 / prev - 1, rc=c / prev - 1,
                                  weak30=bool(p30 < v30 and p30 < prev)))
    st = pd.DataFrame(srows)
    print("\n==== 止损日（收盘破 40 日线，n=%d 个标的日子）====" % len(st))
    if len(st):
        print("若按现役（收盘卖）：%+.3f%%（当日）" % (st["rc"].mean() * 100))
        print("若 10:00 卖      ：%+.3f%%" % (st["r10"].mean() * 100))
        print("若 10:30 卖      ：%+.3f%%" % (st["r30"].mean() * 100))
        print("若 10:30 弱才卖、否则收盘卖：%+.3f%%"
              % (np.where(st["weak30"], st["r30"], st["rc"]).mean() * 100))
        print("10:30 已弱 %d 个（占 %.0f%%），这批：10:30 卖 %+.3f%% vs 收盘卖 %+.3f%%"
              % (st["weak30"].sum(), st["weak30"].mean() * 100,
                 st.loc[st["weak30"], "r30"].mean() * 100, st.loc[st["weak30"], "rc"].mean() * 100))
        print("10:30 不弱 %d 个，这批：10:30 卖 %+.3f%% vs 收盘卖 %+.3f%%"
              % ((~st["weak30"]).sum(),
                 st.loc[~st["weak30"], "r30"].mean() * 100, st.loc[~st["weak30"], "rc"].mean() * 100))

    out = dict(entry=entry.to_dict("records") if len(entry) else [],
               stop=st.to_dict("records") if len(st) else [], sig=[str(d.date()) for d in sig_dates])
    with open(os.path.join(BASE, "research_v77.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v77.json")


if __name__ == "__main__":
    main()
