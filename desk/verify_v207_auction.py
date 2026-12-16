# -*- coding: utf-8 -*-
"""v20.7 验证：A段主引擎 在「09:25 用真实竞价开盘价算 gap」口径下的表现
数据：cb_min_all.parquet（2026-07-01 ~ 2026-12-08，109 交易日，317 只）
入场=09:31 第一根分钟 bar 的 open（≈集合竞价开盘价），出场=10:30 收盘价
"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import numpy as np, pandas as pd

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet"
FEE_BP, SLIP_BP = 2.0, 8.0
GAP_LO, GAP_HI = -0.06, -0.004
AMT20_MIN = 2e7
P_MIN, P_MAX = 90.0, 250.0
RET1_FLOOR = -0.05
ORDERS = 5
MAX_EXPOSURE = 0.90
MAX_W_SINGLE = 0.45

df = pd.read_parquet(P, columns=["sym","date","hhmm","o","c","amt"])
df = df[(df["c"]>0)&(df["o"]>0)]
df["date"] = pd.to_datetime(df["date"]).dt.date
df = df.sort_values(["sym","date","hhmm"]).reset_index(drop=True)

# per (sym, day): op = first bar o, c1030 = close of last bar with hhmm<=1030, amt = sum
g = df.groupby(["sym","date"], sort=False)
agg = pd.DataFrame({
    "op": g["o"].first(),
    "c1030": df[df["hhmm"]<=1030].groupby(["sym","date"], sort=False)["c"].last(),
    "close": g["c"].last(),
    "amt": g["amt"].sum(),
    "n": g["hhmm"].count(),
}).reset_index()
agg = agg[agg["n"]>=30].sort_values(["sym","date"]).reset_index(drop=True)
gg = agg.groupby("sym")
agg["prev"] = gg["close"].shift(1)
agg["ret1"] = gg["close"].pct_change()*100.0
agg["mom5"] = gg["close"].pct_change(5)*100.0
agg["amt20"] = gg["amt"].transform(lambda s: s.rolling(20, min_periods=10).mean())
agg = agg.dropna(subset=["prev","mom5","amt20","c1030"]).copy()
agg["gap"] = (agg["op"]/agg["prev"]-1.0)*100.0
agg["ret1030"] = (agg["c1030"]/agg["op"]-1.0)*1e4   # bp

def zs(s):
    sd = s.std()
    return (s-s.mean())/sd if sd and sd>1e-12 else s*0.0

days = sorted(agg["date"].unique())
rows = []
for d in days:
    x = agg[agg["date"]==d]
    c = x[(x["gap"]>=GAP_LO*100)&(x["gap"]<=GAP_HI*100)&(x["amt20"]>=AMT20_MIN)&(x["prev"]>=P_MIN)&(x["prev"]<=P_MAX)&(x["ret1"]>=RET1_FLOOR*100)].copy()
    if len(c)==0:
        rows.append((d, 0, 0.0, 0.0)); continue
    sc = 0.4*zs(-c["gap"]) + 0.4*zs(c["mom5"]) + 0.2*zs(c["amt20"])
    c = c.assign(score=sc).sort_values("score", ascending=False).head(ORDERS)
    w = min(MAX_EXPOSURE/len(c), MAX_W_SINGLE)
    net = (c["ret1030"] - FEE_BP - SLIP_BP)/1e4
    rows.append((d, len(c), float((net*w).sum()), float((c["ret1030"]/1e4*w).sum())))
r = pd.DataFrame(rows, columns=["date","n","net","gross"])
v = r["net"].values
mu, sd = v.mean(), v.std(ddof=1)
cum = np.cumprod(1+v); dd = ((cum/np.maximum.accumulate(cum))-1).min()
print("交易日 %d，有信号 %d 日，平均持仓 %.1f 只" % (len(r), (r["n"]>0).sum(), r["n"].mean()))
print("组合日均 %+.4f%%  毛日均 %+.4f%%  t=%.2f  胜率 %.1f%%  最大回撤 %.2f%%  年化(244) %+.0f%%" % (
    mu*100, r["gross"].mean()*100, mu/(sd/np.sqrt(len(v))), (v>0).mean()*100, dd*100, ((1+mu)**244-1)*100))
print("单笔平均净收益 %.1f bp（=%.3f%%），日均成交 %.1f 笔" % (
    (r["gross"].sum()/max(1,r["n"].sum()))*1e4, (r["gross"].sum()/max(1,r["n"].sum()))*100, r["n"].sum()/len(r)))
print("\n逐月：")
r["m"] = pd.to_datetime(r["date"]).astype(str).str[:7]
for m, x in r.groupby("m"):
    print("  %s  日均 %+.3f%%  信号日 %d/%d" % (m, x["net"].mean()*100, (x["n"]>0).sum(), len(x)))
pairs = sorted(zip(v, r["date"]))          # 按收益排序（此前按日期排，两个榜单都错）
print("\n最差 5 日：", [(str(d), round(x*100,2)) for x,d in pairs[:5]])
print("最好 5 日：", [(str(d), round(x*100,2)) for x,d in pairs[-5:]][::-1])
