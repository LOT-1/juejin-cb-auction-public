# coding=utf-8
"""检查本地转债日线是否含已退市/已强赎的券。

只做一件事：数每只券的最后一根 K 线。如果全部停在最近交易日，
说明库里只有"活着的"，回测就是幸存者样本，收益偏高；
如果有相当一批停在更早的日期，说明退市券在库里，回测的生存偏差小得多。
"""
import glob
import os
from collections import Counter

D = r'C:\Users\user\掘金\data_cb2'

last = {}
first = {}
for p in glob.glob(os.path.join(D, '*.csv')):
    sym = os.path.basename(p)[:-4]
    try:
        with open(p, 'rb') as fh:
            fh.seek(-2000, os.SEEK_END)
            tail = fh.read().decode('utf-8', 'ignore').strip().splitlines()
        for line in reversed(tail):
            if line.startswith('SHSE') or line.startswith('SZSE'):
                last[sym] = line.split(',')[-1][:10]
                break
        with open(p, 'r', encoding='utf-8', errors='ignore') as fh:
            fh.readline()
            head = fh.readline()
        if head:
            first[sym] = head.split(',')[-1][:10]
    except Exception:
        continue

print('文件数', len(last))
c = Counter(v[:7] for v in last.values() if v)
for k in sorted(c):
    print(k, c[k])
dead = {s: d for s, d in last.items() if d and d < '2026-06-01'}
print('\n最后交易日早于 2026-06 的券：', len(dead))
for s in sorted(dead)[:15]:
    print(' ', s, first.get(s), '→', dead[s])
span = [s for s, d in last.items() if d and d >= '2026-12-01']
print('活到 2026-12 的券：', len(span))
