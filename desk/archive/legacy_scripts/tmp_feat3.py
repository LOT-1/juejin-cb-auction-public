import pandas as pd
p=r'C:\Users\user\掘金\desk\data_min\features.csv'
df=pd.read_csv(p).dropna(subset=['nxt']).copy()
for lo in [-0.030,-0.025,-0.020,-0.018,-0.015,-0.012]:
    g=df[(df.dev<=lo)&(df.slope>=-0.003)]
    print(lo,len(g),round(g.nxt.mean()*100,3),round((g.nxt>0).mean()*100,1),round((g.nxt-0.0008).mean()*100,3))
