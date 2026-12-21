# -*- coding: utf-8 -*-
"""test_v181_grid 同步到 v18.2：深市现在要接。"""
import io

G = r'C:\Users\user\掘金\desk\test_v181_grid.py'
g = io.open(G, encoding='utf-8').read()

reps = [
 ("    只扫沪市（SHSE.110/111/113），深市即便跌到 -6% 也不接（1‰ 费率把这段吃干）",
  "    沪深全扫（v18.2：万0.5 后深市每笔 +26.4bp，不再排除）"),
 ("""    st = setup(mod, {'SZSE.123001': 93.0})
    mod._grid_cycle(st)
    check('深市 -7% 也不接', len(mod._SENT) == 0, len(mod._SENT))""",
  """    st = setup(mod, {'SZSE.123001': 93.0})
    mod._grid_cycle(st)
    check('深市 -7% 也接（万0.5 后）', len(mod._SENT) == 1, len(mod._SENT))

    st = setup(mod, {'SZSE.123001': 100.0, 'SZSE.128001': 96.0})
    mod._grid_cycle(st)
    check('深市未跌破 -5.5% 不接', len(mod._SENT) == 0, len(mod._SENT))"""),
]

for a, b in reps:
    if g.count(a) != 1:
        raise SystemExit('匹配失败(%d): %s' % (g.count(a), a[:60]))
    g = g.replace(a, b)

io.open(G, 'w', encoding='utf-8', newline='\n').write(g)
print('test_v181_grid.py 已同步')
