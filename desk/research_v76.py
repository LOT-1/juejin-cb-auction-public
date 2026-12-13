# -*- coding: utf-8 -*-
"""第七十六轮：把那套"强势分时七维看盘法"翻译成可计算的东西，先看它到底有没有信息。

图上的七维是：顶底、力度、均线、时间（四条原则）＋ 量能、开盘价、0 轴（三条辅助）；
顺序是：① 双顶/双底定强弱 ② 斜率 80°/45° ③ 10 点在均价线上方且辅助向上 ④ 黄白线乖离 3%。

可计算的对应：
  0 轴      = 昨收，r_T = p_T/昨收 − 1
  均线      = 分时均价线（VWAP = 累计成交额/累计成交量），黄线
  力度      = 近 30 分钟涨幅（%/30min），对应"斜率"的视觉角度
  顶底      = 当前价在当日区间的位置 + 是否创出当日新高
  时间      = 检查点 10:00 / 10:30 / 11:30 / 14:00
  量能      = 截至该时点的成交量 ÷ 过去 20 日同时段均量
  乖离      = p_T/VWAP − 1

本轮只回答一个问题：**10:00 的"强势"，能不能预测 10:00 之后到收盘的涨跌？**
如果能，它才有资格进执行层；如果不能，后面所有应用都不用谈。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

import strategy_v51 as S
from backtest_v3 import load_panel

MIN = os.path.join(BASE, "data_min")
SYMS = list(S.UNIVERSE) + [S.BENCH]
CKPTS = ["10:00", "10:30", "11:30", "14:00"]


def load_min(sym):
    p = os.path.join(MIN, sym.replace(".", "_") + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["eob"])
    df["date"] = df["eob"].dt.normalize()
    df["hm"] = df["eob"].dt.strftime("%H:%M")
    return df


def day_feats(day, ckpt, prev_close, vol_base):
    """单日单检查点的七维读数。"""
    up = day[day["hm"] <= ckpt]
    if len(up) < 5:
        return None
    p = float(up["close"].iloc[-1])
    amt = float(up["amount"].sum())
    vol = float(up["volume"].sum())
    if vol <= 0 or prev_close is None or prev_close <= 0:
        return None
    vwap = amt / vol
    hi = float(up["high"].max())
    lo = float(up["low"].min())
    # 近 30 分钟的价格与均价
    t30 = up.iloc[max(0, len(up) - 31):]
    p30 = float(t30["close"].iloc[0])
    v30 = float(t30["amount"].sum()) / max(float(t30["volume"].sum()), 1e-9)
    # 当日此前（更早 30 分钟窗口）的均价作对照
    t60 = up.iloc[max(0, len(up) - 61):max(0, len(up) - 31)]
    if len(t60) >= 5:
        v60 = float(t60["amount"].sum()) / max(float(t60["volume"].sum()), 1e-9)
    else:
        v60 = vwap
    return dict(
        p=p, vwap=vwap,
        r=p / prev_close - 1.0,                    # 0 轴距离
        dev=p / vwap - 1.0,                        # 乖离率（黄白线）
        slope=p / p30 - 1.0,                       # 力度（%/30min）
        vwap_slope=vwap / v60 - 1.0,               # 均价线方向
        pos=(p - lo) / (hi - lo) if hi > lo else 0.5,   # 区间位置（顶底）
        volr=vol / (sum(vol_base) / len(vol_base)) if vol_base else np.nan,  # 量能
    )


def build():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    rows = []
    for sym in SYMS:
        df = load_min(sym)
        if df is None:
            print("no min", sym)
            continue
        days = sorted(df["date"].unique())
        vol_hist = {}
        for d in days:
            day = df[df["date"] == d]
            prev = panel[sym].shift(1).get(pd.Timestamp(d), np.nan)
            if pd.isna(prev):
                continue
            for ck in CKPTS:
                base_v = vol_hist.get(ck)
                f = day_feats(day, ck, float(prev), base_v)
                if f is None:
                    continue
                close_day = float(day["close"].iloc[-1])
                nxt = panel[sym].index
                pos_d = nxt.get_loc(pd.Timestamp(d))
                nxt_close = float(panel[sym].iloc[pos_d + 1]) if pos_d + 1 < len(nxt) else np.nan
                nxt_open = np.nan
                try:
                    import market_data
                    pass
                except Exception:
                    pass
                f.update(symbol=sym, date=pd.Timestamp(d), ckpt=ck,
                         rest=close_day / f["p"] - 1.0,          # 检查点→当日收盘
                         day_ret=close_day / float(prev) - 1.0,  # 当日全天
                         nxt=nxt_close / close_day - 1.0)        # 次日（收盘→收盘）
                rows.append(f)
            # 记录各检查点的累计量，供次日量比使用
            for ck in CKPTS:
                sub = day[day["hm"] <= ck]
                if len(sub):
                    vol_hist.setdefault(ck, [])
                    vol_hist[ck].append(float(sub["volume"].sum()))
                    if len(vol_hist[ck]) > 20:
                        vol_hist[ck].pop(0)
    out = pd.DataFrame(rows)
    # 量比：用"此前 20 日的同检查点均量"重算（构建时 base 已按序累积，这里只保留有效值）
    return out


def main():
    df = build()
    print("样本", len(df), "只", df["symbol"].nunique(), "天", df["date"].nunique())
    df.to_csv(os.path.join(BASE, "data_min", "features.csv"), index=False)

    res = {}
    for ck in CKPTS:
        sub = df[df["ckpt"] == ck].dropna(subset=["rest", "r", "dev", "slope"])
        if len(sub) < 100:
            continue
        print("\n==== 检查点 %s（n=%d）====" % (ck, len(sub)))
        # 单因子：0 轴上下
        g = sub.groupby(sub["r"] > 0)["rest"]
        print("  0轴上方  rest均值 %+.4f%% (n=%d) | 下方 %+.4f%% (n=%d)  差 %+.4f%%"
              % (g.mean().get(True, np.nan) * 100, g.size().get(True, 0),
                 g.mean().get(False, np.nan) * 100, g.size().get(False, 0),
                 (g.mean().get(True, 0) - g.mean().get(False, 0)) * 100))
        # 均价线上下
        g2 = sub.groupby(sub["dev"] > 0)["rest"]
        print("  均价线上 rest均值 %+.4f%% | 下 %+.4f%%  差 %+.4f%%"
              % (g2.mean().get(True, 0) * 100, g2.mean().get(False, 0) * 100,
                 (g2.mean().get(True, 0) - g2.mean().get(False, 0)) * 100))
        # 力度五分位
        sub = sub.copy()
        sub["sq"] = pd.qcut(sub["slope"], 5, labels=False, duplicates="drop")
        q = sub.groupby("sq")["rest"].agg(["mean", "size"])
        print("  力度五分位 rest均值: " + " ".join("%+.3f%%" % (v * 100) for v in q["mean"]))
        # 综合分（七维打分）
        sub["score"] = ((sub["r"] > 0).astype(int) + (sub["dev"] > 0).astype(int)
                        + (sub["vwap_slope"] > 0).astype(int) + (sub["slope"] > 0.002).astype(int)
                        + (sub["pos"] > 0.7).astype(int) - (sub["dev"].abs() > 0.03).astype(int))
        sc = sub.groupby("score")["rest"].agg(["mean", "size", lambda x: (x > 0).mean()])
        sc.columns = ["mean", "n", "win"]
        print("  综合分 0~5 :")
        for k, row in sc.iterrows():
            print("     分 %d  n=%3d  rest %+.4f%%  胜率 %.1f%%"
                  % (k, row["n"], row["mean"] * 100, row["win"] * 100))
        # 相关性
        c1 = sub["score"].corr(sub["rest"], method="spearman")
        c2 = sub["score"].corr(sub["nxt"].fillna(0), method="spearman")
        print("  score~rest 斯皮尔曼 %.3f | score~次日 %.3f" % (c1, c2))
        res[ck] = dict(n=int(len(sub)), corr_rest=float(c1), corr_nxt=float(c2),
                       spread=float(sc["mean"].iloc[-1] - sc["mean"].iloc[0]))

    with open(os.path.join(BASE, "research_v76.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("\nOUT research_v76.json")


if __name__ == "__main__":
    main()
