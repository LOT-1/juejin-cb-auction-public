# -*- coding: utf-8 -*-
"""同步测试到 v18.2 口径。"""
import io

S = r'C:\Users\user\掘金\desk\test_v180_sizing.py'
G = r'C:\Users\user\掘金\desk\test_v181_grid.py'

reps_s = [
 ("check('版本号 v18.x', mod.TAG in ('***ST-v18.0', '***ST-v18.1'), mod.TAG)",
  "check('版本号 v18.x', mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2'), mod.TAG)"),
 ("check('单层 6 只', mod.ORDERS == 6, mod.ORDERS)",
  "check('单层 30 只', mod.ORDERS == 30, mod.ORDERS)"),
 ("check('每只 15%', abs(mod.ORDER_W - 0.15) < 1e-12, mod.ORDER_W)",
  "check('每只 3%', abs(mod.ORDER_W - 0.03) < 1e-12, mod.ORDER_W)"),
 ("check('闸门上沿 -0.8%', abs(mod.GAP_HI + 0.008) < 1e-12, mod.GAP_HI)",
  "check('闸门上沿 -0.6%', abs(mod.GAP_HI + 0.006) < 1e-12, mod.GAP_HI)"),
 ("""    n_m, w_m, cap = mod._sizing(1000000.0)
    check('100 万 → 6 只', n_m == 6, n_m)
    check('100 万 → 每只 15%', abs(w_m - 0.15) < 1e-12, w_m)""",
  """    n_m, w_m, cap = mod._sizing(1000000.0)
    check('100 万 → 30 只', n_m == 30, n_m)
    check('100 万 → 每只 3%', abs(w_m - 0.03) < 1e-12, w_m)"""),
 ("""    check('净值 0 不崩', mod._sizing(0.0)[0] == 6, mod._sizing(0.0))""",
  """    check('净值 0 不崩', mod._sizing(0.0)[0] == 30, mod._sizing(0.0))
    n_h, w_h, _ = mod._sizing(500000.0)
    check('50 万 → 22 只（单笔仍在 2 万上）', n_h == 22 and abs(500000 * 0.9 / 22 - 20454) < 50,
          (n_h, round(500000 * 0.9 / n_h)))"""),
 ("""    uni, quotes = build({'SHSE.110001': -0.0300, 'SHSE.110002': -0.0100,
                         'SHSE.110003': -0.0079, 'SHSE.110004': -0.0700,
                         'SHSE.110005': -0.0600, 'SHSE.110006': -0.0080})""",
  """    uni, quotes = build({'SHSE.110001': -0.0300, 'SHSE.110002': -0.0100,
                         'SHSE.110003': -0.0059, 'SHSE.110004': -0.0700,
                         'SHSE.110005': -0.0600, 'SHSE.110006': -0.0060})"""),
 ("check('-0.79% 被挡（浅于上沿）', 'SHSE.110003' not in picked, picked)",
  "check('-0.59% 被挡（浅于上沿）', 'SHSE.110003' not in picked, picked)"),
 ("check('-0.80% 入选（边界含）', 'SHSE.110006' in picked, picked)",
  "check('-0.60% 入选（边界含）', 'SHSE.110006' in picked, picked)"),
]

src = io.open(S, encoding='utf-8').read()
for a, b in reps_s:
    if src.count(a) != 1:
        raise SystemExit('S 匹配失败(%d): %s' % (src.count(a), a[:70]))
    src = src.replace(a, b)
io.open(S, 'w', encoding='utf-8', newline='\n').write(src)
print('test_v180_sizing.py 已同步')

g = io.open(G, encoding='utf-8').read()
print('\n--- test_v181_grid.py 里的沪市/深市断言 ---')
for i, ln in enumerate(g.split('\n'), 1):
    if '深市' in ln or '沪市' in ln or 'SHSE' in ln or 'SZSE' in ln:
        print(i, ln)
