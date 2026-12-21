import pandas as pd, numpy as np
p=r'C:\Users\user\掘金\desk\data_min\features.csv'
df=pd.read_csv(p)
print(df.shape, df.symbol.nunique(), df.date.min(), df.date.max())
print(df.groupby('ckpt').size())
print(df[['dev','slope','vwap_slope','pos','volr','day_ret','nxt']].describe().round(3).to_string())
print('\ncorr dev/nxt by ckpt')
for ck,g in df.groupby('ckpt'):
    if len(g)>10:
        print(ck, len(g), round(g['dev'].corr(g['nxt']),4), round(g['pos'].corr(g['nxt']),4), round(g['nxt'].mean(),4))
