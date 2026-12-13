# -*- coding: utf-8 -*-
"""
修正版：跳空用"开盘价"定义（09:30:00 首笔），入场分 09:30:05 主动 / 被动挂单。

同时实测两件此前从未验证的事：
  1) 开盘价 → 09:30:05 的 5 秒漂移（回测用开盘价、实盘 09:30:05 发单，这段是盲区）
  2) 被动挂单（挂买一 / 买一+1tick）的成交率与逆向选择
"""
import io

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = BASE + r"\tick\cb_tick_5d.parquet"
MIN = BASE + r"\hf\cb_min_all.parquet"

TICK_SIZE = 0.001
GAP_HI = -0.004
GAP_LO = -0.060
WAIT_SEC = 120
OPEN_SOD = 9 * 3600 + 30 * 60          # 09:30:00 开盘
ENTRY_SOD = OPEN_SOD + 5               # 09:30:05 发单
EXIT_SOD = 10 * 3600 + 30 * 60         # 10:30:00

out = []


def say(s=""):
    print(s)
    out.append(s)


def sod(series):
    return (series.dt.hour * 3600 + series.dt.minute * 60
            + series.dt.second + series.dt.microsecond / 1e6)


def load_prev_close():
    m = pd.read_parquet(MIN, columns=["sym", "date", "c"])
    m["sym"] = m.sym.str.replace("_", ".", regex=False)
    m["date"] = m.date.astype(str).str.slice(0, 10)
    mc = m.groupby(["sym", "date"]).c.last()

    t = pd.read_parquet(TICK, columns=["sym", "ts", "px"])
    t = t[t.px > 0].copy()
    t["date"] = t.ts.dt.strftime("%Y-%m-%d")
    s = sod(t.ts)
    tc = t[s >= 14 * 3600 + 55 * 60].groupby(["sym", "date"]).px.last()

    close = {}
    for (s_, d), v in mc.items():
        close[(s_, d)] = float(v)
    for (s_, d), v in tc.items():
        close[(s_, d)] = float(v)

    dates = sorted(set(d for _, d in close))
    prev = {}
    for s_, d in list(close):
        i = dates.index(d)
        if i > 0 and (s_, dates[i - 1]) in close:
            prev[(s_, d)] = close[(s_, dates[i - 1])]
    return prev


def main():
    d = pd.read_parquet(TICK)
    d = d[d.px > 0].copy()
    d["date"] = d.ts.dt.strftime("%Y-%m-%d")
    d["sod"] = sod(d.ts).astype(float)
    prev = load_prev_close()

    recs = []
    for (sym, dt), g in d.groupby(["sym", "date"]):
        pc = prev.get((sym, dt))
        if not pc:
            continue
        g = g.sort_values("ts")
        op = g[g.sod >= OPEN_SOD]
        if op.empty:
            continue
        r_open = op.iloc[0]
        gap = float(r_open.px) / pc - 1.0
        if not (GAP_LO <= gap <= GAP_HI):
            continue

        ent = g[g.sod >= ENTRY_SOD]
        ex = g[g.sod >= EXIT_SOD]
        if ent.empty or ex.empty:
            continue
        r0, e = ent.iloc[0], ex.iloc[0]
        px0, bp0_, ap0_ = float(r0.px), float(r0.bp0), float(r0.ap0)
        ex_bid = float(e.bp0)
        if min(ap0_, bp0_, ex_bid) <= 0:
            continue

        t0 = float(r0.sod)
        win = g[(g.sod > t0) & (g.sod <= t0 + WAIT_SEC)]

        def ff(P, strict):
            if win.empty:
                return None
            hit = win[win.px <= (P - TICK_SIZE)] if strict else win[win.px <= P]
            return (float(hit.iloc[0].sod) - t0) if not hit.empty else None

        fb = win.iloc[-1] if not win.empty else r0
        fb_ap = float(fb.ap0) if float(fb.ap0) > 0 else ap0_
        recs.append(dict(sym=sym, date=dt, gap=gap, open_px=float(r_open.px),
                         px0=px0, bp0=bp0_, ap0=ap0_, ex_bid=ex_bid,
                         t_bid=ff(bp0_, False), t_bid1=ff(bp0_ + TICK_SIZE, False),
                         fb_ap=fb_ap))

    r = pd.DataFrame(recs)
    say("A 段候选（开盘口径）：%d 个 / %d 天 / %d 只"
        % (len(r), r.date.nunique(), r.sym.nunique()))
    if r.empty:
        return

    r["drift5"] = (r.px0 / r.open_px - 1) * 1e4
    r["r_active"] = r.ex_bid / r.ap0 - 1
    r["r_pass_bid"] = np.where(r.t_bid.notna(), r.ex_bid / r.bp0 - 1, r.ex_bid / r.fb_ap - 1)
    r["r_pass_bid1"] = np.where(r.t_bid1.notna(), r.ex_bid / (r.bp0 + TICK_SIZE) - 1,
                                r.ex_bid / r.fb_ap - 1)
    r["r_pass_only"] = np.where(r.t_bid1.notna(), r.ex_bid / (r.bp0 + TICK_SIZE) - 1, np.nan)

    say("")
    say("【1】开盘 → 09:30:05 的 5 秒漂移（回测用开盘价，实盘 05 秒发单）")
    say("  均值 %+.2fbp   中位 %+.2fbp   下跌占比 %.1f%%"
        % (r.drift5.mean(), r.drift5.median(), (r.drift5 < 0).mean() * 100))
    say("  p10 %+.1f / p25 %+.1f / p75 %+.1f / p90 %+.1f"
        % tuple(r.drift5.quantile(q) for q in (0.1, 0.25, 0.75, 0.9)))
    say("  按跳空分层：")
    for lo, hi, name in [(-0.02, -0.004, "浅跳空 -2~-0.4%"),
                         (-0.04, -0.02, "中跳空 -4~-2%"),
                         (-0.06, -0.04, "深跳空 -6~-4%")]:
        s = r[(r.gap > lo) & (r.gap <= hi)]
        if len(s) >= 3:
            say("    %-18s n=%2d  漂移 %+.2fbp" % (name, len(s), s.drift5.mean()))

    say("")
    say("【2】被动挂单成交率（窗口 %d 秒）" % WAIT_SEC)
    for name, col in [("挂买一", "t_bid"), ("挂买一+1tick", "t_bid1")]:
        v = r[col]
        say("  %-14s 成交率 %5.1f%%   中位 %s 秒   p90 %s 秒"
            % (name, v.notna().mean() * 100,
               "%.0f" % v.median() if v.notna().any() else "-",
               "%.0f" % v.quantile(0.9) if v.notna().any() else "-"))

    say("")
    say("【3】逆向选择")
    for name, col in [("挂买一", "t_bid"), ("挂买一+1tick", "t_bid1")]:
        f, nf = r[r[col].notna()], r[r[col].isna()]
        if len(f) and len(nf):
            a = (f.ex_bid / f.open_px - 1).mean() * 1e4
            b = (nf.ex_bid / nf.open_px - 1).mean() * 1e4
            say("  %-14s 成交组 %+.2fbp  未成交组 %+.2fbp  差 %+.2fbp" % (name, a, b, a - b))

    say("")
    say("【4】净收益（卖出吃买一，未扣佣金）")
    say("  %-28s %9s %7s %7s %7s" % ("执行方式", "均值bp", "t值", "中位", "胜率"))
    for name, col in [("A 09:30:05 主动吃卖一（现版）", "r_active"),
                      ("B 挂买一 + 120s 兜底", "r_pass_bid"),
                      ("C 挂买一+1tick + 120s 兜底", "r_pass_bid1"),
                      ("D 挂买一+1tick，不成交则弃", "r_pass_only")]:
        s = r[col].dropna()
        if len(s) < 3:
            say("  %-28s 样本不足" % name)
            continue
        t = s.mean() / s.std(ddof=1) * np.sqrt(len(s))
        say("  %-28s %9.2f %7.2f %7.2f %6.1f%%"
            % (name, s.mean() * 1e4, t, s.median() * 1e4, (s > 0).mean() * 100))

    say("")
    say("【5】逐日")
    dd = r.groupby("date").agg(n=("sym", "size"), drift=("drift5", "mean"),
                               A=("r_active", "mean"), B=("r_pass_bid", "mean"),
                               C=("r_pass_bid1", "mean"))
    for k in ["drift", "A", "B", "C"]:
        dd[k] *= 1e4
    say("  %-12s %3s %9s %9s %9s %9s" % ("日期", "n", "5秒漂移", "A主动", "B挂买一", "C+1tick"))
    for dt, row in dd.iterrows():
        say("  %-12s %3d %9.1f %9.1f %9.1f %9.1f"
            % (dt, row.n, row.drift, row.A, row.B, row.C))

    say("")
    say("【6】成本")
    say("  主动进场吃卖一：%.2fbp" % ((r.ap0 / r.px0 - 1).mean() * 1e4))
    say("  挂买一省下的价差：%.2fbp" % ((r.px0 / r.bp0 - 1)[r.t_bid.notna()].mean() * 1e4))
    say("  10:30 卖出吃买一：%.2fbp" % ((1 - r.ex_bid / r.px0).mean() * 1e4))

    r.to_csv(BASE + r"\hf\passive_entry_v2.csv", index=False, encoding="utf-8-sig")
    say("")
    say("明细：hf\\passive_entry_v2.csv")


main()
io.open(BASE + r"\hf\passive_entry_v2.txt", "w", encoding="utf-8").write("\n".join(out))
