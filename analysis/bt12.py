import pandas as pd, numpy as np, sys, re
sys.stdout.reconfigure(encoding='utf-8')
r=pd.read_csv(r"C:\Users\user\掘金\research\auction_ref_probe.csv")
r['code']=r.sym.str.replace(r'^(SHSE|SZSE)\.','',regex=True)
r['d']=pd.to_datetime(r.d).dt.date

dh=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet",columns=['date','sym','pre_close'])
dh['code']=dh.sym.astype(str).str.extract(r'(\d{6})')[0]
dh['d']=pd.to_datetime(dh.date).dt.date
dh=dh.dropna(subset=['code','pre_close']).drop_duplicates(['code','d'])
m=r.merge(dh[['code','d','pre_close']],on=['code','d'],how='left')
print("昨收匹配率: %.1f%%"%(m.pre_close.notna().mean()*100))
m=m.dropna(subset=['pre_close','r2450'])
m['true_gap']=(m.final/m.pre_close-1)*100
m['est_gap']=(m.r2450/m.pre_close-1)*100
m['disp_bp']=(m.final/m.r2450-1)*10000

bins=[-99,-3,-2,-1,-0.4,0,0.4,99]
m['bk']=pd.cut(m.true_gap,bins)
print("\n=== 按真实跳空分档：最后10秒位移 ===")
print("真实跳空档      样本  位移均值bp  位移中位bp   该档09:24:50估算均值")
for k,g in m.groupby('bk',observed=True):
    print("%-14s %4d   %+8.2f   %+8.2f      %+7.2f"
          %(str(k),len(g),g.disp_bp.mean(),g.disp_bp.median(),g.est_gap.mean()))

sel=m[(m.est_gap<=-0.4)]
print("\n=== 按估算口径选中的券（est_gap<=-0.4%%，即策略会下单的）n=%d ==="%len(sel))
print("估算跳空均值 %+.2f%%   真实跳空均值 %+.2f%%   偏差 %+.2fbp"
      %(sel.est_gap.mean(),sel.true_gap.mean(),(sel.true_gap.mean()-sel.est_gap.mean())*100))
print("其中真实跳空仍<=-0.4%% 的占比 %.1f%%"%( (sel.true_gap<=-0.4).mean()*100))
print("被误选（估算<=-0.4%% 但真实>-0.2%%，即该档实测负收益）占比 %.1f%%"%( (sel.true_gap>-0.2).mean()*100))
print("位移: 均值 %+.2fbp 中位 %+.2fbp"%(sel.disp_bp.mean(),sel.disp_bp.median()))
print("\n选中券的真实跳空分布: 均值 %+.2f%% 中位 %+.2f%% 标准差 %.2f%%"
      %(sel.true_gap.mean(),sel.true_gap.median(),sel.true_gap.std()))
print("对比全样本真实跳空: 均值 %+.2f%% 标准差 %.2f%%"%(m.true_gap.mean(),m.true_gap.std()))
m.to_csv(r"C:\Users\user\掘金\research\auction_gap_cond.csv",index=False,encoding='utf-8-sig')
