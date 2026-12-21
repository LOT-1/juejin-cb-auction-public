import pandas as pd, numpy as np
p=r'C:\Users\user\掘金\desk\data_min\features.csv'
df=pd.read_csv(p)
df=df.dropna(subset=['nxt']).copy()
print('baseline',len(df),df.nxt.mean(),df.nxt.std(), (df.nxt>0).mean())
for lo in [-0.02,-0.015,-0.01,-0.007,-0.005]:
    g=df[(df.dev<=lo)&(df.slope>=-0.003)]
    if len(g):
        print('dev<=',lo,'n',len(g),'mean',round(g.nxt.mean()*100,3),'win',round((g.nxt>0).mean()*100,1),'std',round(g.nxt.std()*100,3))
print('by dev bucket')
df['bucket']=pd.cut(df.dev,[-1,-.02,-.01,-.005,0,.005,.01,.02,1])
print(df.groupby('bucket').nxt.agg(['count','mean','std']).round(4).to_string())
