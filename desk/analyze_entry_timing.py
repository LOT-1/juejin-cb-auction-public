# -*- coding: utf-8 -*-
"""
入场时点决战：09:25 集合竞价价 == 09:30 开盘价吗？
若相等，则在 09:29:58 按竞价价挂单，成交价即开盘价，可根除 09:30:05 的 5 秒漂移。

同时做入场价上限（相对开盘价）的阈值扫描。
"""
import io

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = BASE + r"\tick\cb_tick_5d.parquet"
MIN = BASE + r"\hf\cb_min_all.parquet"

AUCTION_SOD = 9 * 3600 + 25 * 60      # 09:25 竞价结果
OPEN_SOD = 9 * 3600 + 30 * 60
ENTRY_SOD = OPEN_SOD + 5
EXIT_SOD = 10 * 3600 + 30 * 60
GAP_HI, GAP_LO = -0.004, -0.060

out = []


def say(s=""):
    print(s)
    out.append(s)


def sod(x):
    return (x.dt.hour * 3600 + x.dt.minute * 60 + x.dt.second
            + x.dt.microsecond / 1e6).astype(float)


def prev_close():
    m = pd.read_parquet(MIN, columns=["sym", "date", "c"])
    m["sym"] = m.sym.str.replace("_", ".", regex=False)
    m["date"] = m.date.astype(str).str.slice(0, 10)
    mc = m.groupby(["sym", "date"]).c.last()
    t = pd.read_parquet(TICK, columns=["sym", "ts", "px"])
    t = t[t.px > 0].copy()
    t["date"] = t.ts.dt.strftime("%Y-%m-%d")
    tc = t[sod(t.ts) >= 14 * 3600 + 55 * 60].groupby(["sym", "date"]).px.last()
    close = {(a, b): float(v) for (a, b), v in mc.items()}
    close.update({(a, b): float(v) for (a, b), v in tc.items()})
    ds = sorted(set(d for _, d in close))
    pv = {}
    for s_, d in list(close):
        i = ds.index(d)
        if i > 0 and (s_, ds[i - 1]) in close:
            pv[(s_, d)] = close[(s_, ds[i - 1])]
    return pv


def main():
    d = pd.read_parquet(TICK)
    d = d[d.px > 0].copy()
    d["date"] = d.ts.dt.strftime("%Y-%m-%d")
    d["sod"] = sod(d.ts)
    pv = prev_close()

    rows = []
    for (sym, dt), g in d.groupby(["sym", "date"]):
        pc = pv.get((sym, dt))
        if not pc:
            continue
        g = g.sort_values("ts")
        au = g[(g.sod >= AUCTION_SOD) & (g.sod < OPEN_SOD)]
        op = g[g.sod >= OPEN_SOD]
        ent = g[g.sod >= ENTRY_SOD]
        ex = g[g.sod >= EXIT_SOD]
        if au.empty or op.empty or ent.empty or ex.empty:
            continue
        auc = float(au.iloc[-1].px)
        o = float(op.iloc[0].px)
        r0, e = ent.iloc[0], ex.iloc[0]
        if min(auc, o, float(r0.ap0), float(e.bp0)) <= 0:
            continue
        rows.append(dict(sym=sym, date=dt, auc=auc, open_px=o, pc=pc,
                         px0=float(r0.px), ap0=float(r0.ap0), bp0=float(r0.bp0),
                         ex_bid=float(e.bp0)))
    a = pd.DataFrame(rows)
    say("样本：%d 条 / %d 天 / %d 只" % (len(a), a.date.nunique(), a.sym.nunique()))

    a["auc_gap"] = a.auc / a.pc - 1
    a["open_gap"] = a.open_px / a.pc - 1
    a["auc_vs_open"] = (a.auc / a.open_px - 1) * 1e4

    say("")
    say("【核心】09:25 竞价价 vs 09:30 开盘价（bp）")
    say("  完全相等占比 %.1f%%" % ((a.auc_vs_open.abs() < 1e-9).mean() * 100))
    say("  |差| <= 5bp 占比 %.1f%%   <= 20bp %.1f%%"
        % ((a.auc_vs_open.abs() <= 5).mean() * 100,
           (a.auc_vs_open.abs() <= 20).mean() * 100))
    say("  均值 %+.2fbp  中位 %+.2fbp  p5 %+.1f  p95 %+.1f"
        % (a.auc_vs_open.mean(), a.auc_vs_open.median(),
           a.auc_vs_open.quantile(0.05), a.auc_vs_open.quantile(0.95)))
    say("  两种跳空口径的差异：均值 %+.2fbp，最大 %.0fbp"
        % (((a.auc_gap - a.open_gap) * 1e4).mean(),
           ((a.auc_gap - a.open_gap) * 1e4).abs().max()))

    # A 段
    s = a[(a.open_gap <= GAP_HI) & (a.open_gap >= GAP_LO)].copy()
    say("")
    say("【A 段候选】%d 个 / %d 天 / %d 只" % (len(s), s.date.nunique(), s.sym.nunique()))
    if len(s) < 5:
        return
    s["drift"] = (s.px0 / s.open_px - 1) * 1e4
    s["r_now"] = (s.ex_bid / s.ap0 - 1) * 1e4     # 现版：09:30:05 吃卖一
    s["r_open"] = (s.ex_bid / s.open_px - 1) * 1e4  # 理论：按开盘价成交
    say("  5 秒漂移 均值 %+.2fbp 中位 %+.2f p10 %+.1f p90 %+.1f"
        % (s.drift.mean(), s.drift.median(), s.drift.quantile(0.1), s.drift.quantile(0.9)))
    say("  现版（05 秒吃卖一）%+.2fbp   理论（开盘价）%+.2fbp   差 %+.2fbp"
        % (s.r_now.mean(), s.r_open.mean(), s.r_now.mean() - s.r_open.mean()))

    say("")
    say("【入场价上限扫描】超过 open×(1+cap) 就放弃，不追")
    say("  %6s %6s %9s %9s %9s" % ("上限", "成交数", "单笔均值", "机会总数", "放弃率"))
    base_n = len(s)
    base_sum = s.r_now.sum()
    for cap in [0.001, 0.002, 0.003, 0.005, 0.010]:
        ok = s[s.ap0 <= s.open_px * (1 + cap)]
        if len(ok) < 3:
            say("  %5.1f%% %6d 样本不足" % (cap * 100, len(ok)))
            continue
        say("  %5.1f%% %6d %9.2f %9.1f %8.1f%%"
            % (cap * 100, len(ok), ok.r_now.mean(), ok.r_now.sum(),
               (1 - len(ok) / base_n) * 100))
    say("  （机会总数 = 该规则下所有成交单的 bp 之和，衡量总收益）")

    say("")
    say("【按竞价价挂单 vs 现版】")
    s["r_auc"] = (s.ex_bid / s.auc - 1) * 1e4
    for name, col in [("现版 09:30:05 吃卖一", "r_now"),
                      ("09:29:58 按竞价价挂（=开盘价）", "r_auc"),
                      ("09:29:58 挂竞价价×1.002", None)]:
        if col:
            v = s[col]
            t = v.mean() / v.std(ddof=1) * np.sqrt(len(v))
            say("  %-30s %+8.2fbp  t=%+.2f  胜率 %.0f%%"
                % (name, v.mean(), t, (v > 0).mean() * 100))
        else:
            v = (s.ex_bid / (s.auc * 1.002) - 1) * 1e4
            t = v.mean() / v.std(ddof=1) * np.sqrt(len(v))
            say("  %-30s %+8.2fbp  t=%+.2f  胜率 %.0f%%"
                % (name, v.mean(), t, (v > 0).mean() * 100))

    say("")
    say("【逐日】")
    g = s.groupby("date").agg(n=("sym", "size"), drift=("drift", "mean"),
                              now=("r_now", "mean"), auc=("r_auc", "mean"))
    say("  %-12s %3s %9s %9s %9s" % ("日期", "n", "5秒漂移", "现版", "竞价挂单"))
    for dt, x in g.iterrows():
        say("  %-12s %3d %9.1f %9.1f %9.1f" % (dt, x.n, x.drift, x.now, x.auc))

    s.to_csv(BASE + r"\hf\entry_timing.csv", index=False, encoding="utf-8-sig")
    say("")
    say("明细：hf\\entry_timing.csv")


main()
io.open(BASE + r"\hf\entry_timing.txt", "w", encoding="utf-8").write("\n".join(out))
