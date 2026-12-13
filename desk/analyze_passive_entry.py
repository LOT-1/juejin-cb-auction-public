# -*- coding: utf-8 -*-
"""
被动进场实验：把"吃卖一"改成"挂买一（或买一+1tick）等成交"，
量化 (1) 成交率与等待时间 (2) 逆向选择代价 (3) 三种执行方式的净收益。

数据：tick/cb_tick_5d.parquet（3 秒五档，60 只 × 5 日）
口径：A 段（跳空 -6% ~ -0.4%），09:30:05 进场，10:30 卖出（收买一）
"""
import io
import sys

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = BASE + r"\tick\cb_tick_5d.parquet"
MIN = BASE + r"\hf\cb_min_all.parquet"

TICK_SIZE = 0.001
GAP_HI = -0.004
GAP_LO = -0.060
WAIT_SEC = 120          # 被动挂单等待上限，超时转主动
ENTRY_HM = 9 * 3600 + 30 * 60 + 5     # 09:30:05
EXIT_HM = 10 * 3600 + 30 * 60         # 10:30:00

out = []


def say(s=""):
    print(s)
    out.append(s)


def sec_of_day(series):
    return (series.dt.hour * 3600 + series.dt.minute * 60
            + series.dt.second + series.dt.microsecond / 1e6)


def load_prev_close():
    """前收盘：分钟数据（<=12-08）+ tick 末日收盘（12-09）"""
    m = pd.read_parquet(MIN, columns=["sym", "date", "c"])
    m["sym"] = m["sym"].str.replace("_", ".", regex=False)
    m["date"] = m["date"].astype(str).str.slice(0, 10)
    mc = m.groupby(["sym", "date"])["c"].last()

    t = pd.read_parquet(TICK, columns=["sym", "ts", "px"])
    t = t[t.px > 0]
    t["date"] = t.ts.dt.strftime("%Y-%m-%d")
    sod = sec_of_day(t.ts)
    tail = t[sod >= 14 * 3600 + 55 * 60]
    tc = tail.groupby(["sym", "date"])["px"].last()

    close = {}
    for (s, d), v in mc.items():
        close[(s, d)] = float(v)
    for (s, d), v in tc.items():
        close[(s, d)] = float(v)   # tick 收盘覆盖同日（更细）

    dates = sorted(set(d for _, d in close))
    prev = {}
    for s, d in list(close):
        idx = dates.index(d)
        if idx > 0:
            pd_ = dates[idx - 1]
            if (s, pd_) in close:
                prev[(s, d)] = close[(s, pd_)]
    return prev


def main():
    say("加载 tick ...")
    d = pd.read_parquet(TICK)
    d = d[d.px > 0].copy()
    d["date"] = d.ts.dt.strftime("%Y-%m-%d")
    d["sod"] = sec_of_day(d.ts).astype(float)

    prev = load_prev_close()

    recs = []
    for (sym, dt), g in d.groupby(["sym", "date"]):
        pc = prev.get((sym, dt))
        if not pc:
            continue
        g = g.sort_values("ts")
        o = g[g.sod >= ENTRY_HM]
        if o.empty:
            continue
        r0 = o.iloc[0]
        gap = r0.px / pc - 1.0
        if not (GAP_LO <= gap <= GAP_HI):
            continue

        t0 = float(r0.sod)
        px0, bp0_, ap0_ = float(r0.px), float(r0.bp0), float(r0.ap0)
        if ap0_ <= 0 or bp0_ <= 0:
            continue

        win = g[(g.sod > t0) & (g.sod <= t0 + WAIT_SEC)]
        ex = g[g.sod >= EXIT_HM]
        if ex.empty:
            continue
        e = ex.iloc[0]
        ex_bid = float(e.bp0)
        if ex_bid <= 0:
            continue

        def first_fill(P, strict):
            if win.empty:
                return None, None
            hit = win[win.px <= (P - TICK_SIZE)] if strict else win[win.px <= P]
            if hit.empty:
                return None, None
            r = hit.iloc[0]
            return float(r.sod) - t0, P

        f_bid, _ = first_fill(bp0_, False)
        f_bid1, _ = first_fill(bp0_ + TICK_SIZE, False)
        f_str, _ = first_fill(bp0_ + TICK_SIZE, True)

        # 兜底价：等待 120 秒后的卖一
        fb = win.iloc[-1] if not win.empty else r0
        fb_ap = float(fb.ap0) if float(fb.ap0) > 0 else ap0_

        recs.append(dict(
            sym=sym, date=dt, gap=gap, px0=px0, bp0=bp0_, ap0=ap0_,
            ex_bid=ex_bid, t_fill_bid=f_bid, t_fill_bid1=f_bid1,
            t_fill_strict=f_str, fb_ap=fb_ap,
        ))

    r = pd.DataFrame(recs)
    say("A 段候选：%d 个（%d 天 / %d 只）" % (len(r), r.date.nunique(), r.sym.nunique()))
    if r.empty:
        return

    r["r_active"] = r.ex_bid / r.ap0 - 1.0
    bp_ = r.bp0
    r["r_pass_bid"] = np.where(r.t_fill_bid.notna(), r.ex_bid / bp_ - 1.0,
                               r.ex_bid / r.fb_ap - 1.0)
    r["r_pass_bid1"] = np.where(r.t_fill_bid1.notna(), r.ex_bid / (bp_ + TICK_SIZE) - 1.0,
                                r.ex_bid / r.fb_ap - 1.0)
    r["r_pass_only"] = np.where(r.t_fill_bid1.notna(), r.ex_bid / (bp_ + TICK_SIZE) - 1.0, np.nan)

    say("")
    say("【1】成交率与等待（窗口 %d 秒）" % WAIT_SEC)
    for name, col in [("挂买一", "t_fill_bid"), ("挂买一+1tick", "t_fill_bid1"),
                      ("买一+1tick 严格穿透", "t_fill_strict")]:
        v = r[col]
        say("  %-18s 成交率 %5.1f%%   中位等 %s 秒   p90 %s 秒"
            % (name, v.notna().mean() * 100,
               "%.0f" % v.median() if v.notna().any() else "-",
               "%.0f" % v.quantile(0.9) if v.notna().any() else "-"))

    say("")
    say("【2】逆向选择：挂单成交的是不是都跌得更狠")
    for name, col in [("挂买一", "t_fill_bid"), ("挂买一+1tick", "t_fill_bid1")]:
        f = r[r[col].notna()]
        nf = r[r[col].isna()]
        if len(f) and len(nf):
            say("  %-14s 成交组 %.2fbp   未成交组 %.2fbp   差 %+.2fbp"
                % (name,
                   (f.ex_bid / f.px0 - 1).mean() * 1e4,
                   (nf.ex_bid / nf.px0 - 1).mean() * 1e4,
                   ((f.ex_bid / f.px0 - 1).mean() - (nf.ex_bid / nf.px0 - 1).mean()) * 1e4))
        elif len(f):
            say("  %-14s 全部成交，无未成交对照" % name)

    say("")
    say("【3】净收益（已含卖出吃买一，未扣佣金）")
    say("  %-26s %10s %8s %8s" % ("执行方式", "日均bp", "t值", "胜率"))
    for name, col in [("A 主动吃卖一（现 v19.0）", "r_active"),
                      ("B 挂买一 + 120s 兜底", "r_pass_bid"),
                      ("C 挂买一+1tick + 120s 兜底", "r_pass_bid1"),
                      ("D 挂买一+1tick，不成交则放弃", "r_pass_only")]:
        s = r[col].dropna()
        if len(s) < 3:
            say("  %-26s 样本不足" % name)
            continue
        t = s.mean() / s.std(ddof=1) * np.sqrt(len(s))
        say("  %-26s %10.2f %8.2f %7.1f%%"
            % (name, s.mean() * 1e4, t, (s > 0).mean() * 100))

    say("")
    say("【4】逐日（净收益 bp，按执行方式）")
    dd = r.groupby("date").agg(n=("sym", "size"),
                               A=("r_active", "mean"),
                               B=("r_pass_bid", "mean"),
                               C=("r_pass_bid1", "mean"))
    for k in ["A", "B", "C"]:
        dd[k] *= 1e4
    say("  %-12s %3s %9s %9s %9s" % ("日期", "n", "A主动", "B挂买一", "C+1tick"))
    for dt, row in dd.iterrows():
        say("  %-12s %3d %9.1f %9.1f %9.1f" % (dt, row.n, row.A, row.B, row.C))

    say("")
    say("【5】成本拆解（bp）")
    say("  主动进场吃卖一：%.2f" % ((r.ap0 / r.px0 - 1).mean() * 1e4))
    say("  被动挂买一省下：%.2f" % ((r.px0 / r.bp0 - 1)[r.t_fill_bid.notna()].mean() * 1e4))
    say("  卖出吃买一（10:30）：%.2f" % ((1 - r.ex_bid / r.px0).mean() * 1e4))

    r.to_csv(BASE + r"\hf\passive_entry.csv", index=False, encoding="utf-8-sig")
    say("")
    say("明细已存 hf\\passive_entry.csv")


main()
io.open(BASE + r"\hf\passive_entry_report.txt", "w", encoding="utf-8").write("\n".join(out))
