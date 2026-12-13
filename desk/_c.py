import os,glob,pandas as pd
bad=[]
for p in glob.glob("data/*.csv"):
    with open(p,encoding="utf-8") as f:
        h=f.readline().strip()
    if not h.startswith("eob"):
        bad.append((os.path.basename(p),h))
print(len(bad))
for b in bad[:15]: print(b)
