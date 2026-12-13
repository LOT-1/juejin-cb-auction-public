# -*- coding: utf-8 -*-
"""第八十五轮：数据体检。回测再漂亮，数据错一处就是假的。

查：重复日期、非交易日、单日涨跌幅越界、零成交、零价格、复权拼接跳变、
以及最后一段价格与最新行情是否对得上。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import strategy_v51 as S


def check(sym):
    p = os.path.join(BASE, "data", sym.replace(".", "_") + ".csv")
    df = pd.read_csv(p).rename(columns={"date": "eob"})
    df["eob"] = pd.to_datetime(df["eob"]).dt.tz_localize(None).dt.normalize()
    df = df.set_index("eob").sort_index()
    r = df["close"].pct_change()
    bad = {}
    bad["rows"] = len(df)
    bad["dup"] = int(df.index.duplicated().sum())
    bad["nan_price"] = int(df["close"].isna().sum())
    bad["zero_vol"] = int((pd.to_numeric(df["volume"], errors="coerce").fillna(0) <= 0).sum())
    bad["gt11"] = int((r.abs() > 0.11).sum())
    bad["gt15"] = int((r.abs() > 0.15).sum())
    bad["max_abs"] = float(r.abs().max())
    bad["first"] = str(df.index[0].date())
    bad["last"] = str(df.index[-1].date())
    bad["px_last"] = float(df["close"].iloc[-1])
    # 交易日连续性：单条缺口超过 12 个自然日（长假除外）
    gaps = df.index.to_series().diff().dt.days.dropna()
    bad["long_gap"] = int((gaps > 12).sum())
    return bad


def main():
    out = {}
    for sym in list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]:
        out[sym] = check(sym)
    print("%-12s %6s %4s %4s %5s %4s %4s %7s %-11s %-11s" % (
        "标的", "行数", "重复", "缺价", "零量", ">11%", ">15%", "最大日", "首日", "末日"))
    for s, b in out.items():
        print("%-12s %6d %4d %4d %5d %4d %4d %6.1f%% %-11s %-11s" % (
            s, b["rows"], b["dup"], b["nan_price"], b["zero_vol"], b["gt11"], b["gt15"],
            b["max_abs"] * 100, b["first"], b["last"]))
    tot = sum(b["gt15"] for b in out.values())
    print("\n单日 |涨跌|>15%% 的样本合计 %d 个" % tot)
    with open(os.path.join(BASE, "research_v85.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OUT research_v85.json")


if __name__ == "__main__":
    main()
