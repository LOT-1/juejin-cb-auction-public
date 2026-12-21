# -*- coding: utf-8 -*-
import io

D = r"C:\Users\user\掘金\说明.md"
d = io.open(D, encoding="utf-8").read()
d = d.replace("***ST-v19.0", "***ST-v19.1")

anchor = "| 02 选券口径 |"
i = d.index(anchor)
row = ("| 02 限价双锚 | **v19.1**：限价 = min(现价×1.005, **开盘价×1.003**)。"
       "实测 09:30:05 的现价相对开盘价 p10 −56bp / p90 +74bp / 最大 +200bp，"
       "只锚现价会把冲高 1.4% 的券按开盘价×1.019 买入，完全在回测样本外；"
       "以开盘价为上锚后，最多只付开盘价+30bp |\n")
d = d[:i] + row + d[i:]
io.open(D, "w", encoding="utf-8", newline="\n").write(d)
print("说明.md 已同步 v19.1")
