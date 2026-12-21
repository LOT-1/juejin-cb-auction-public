# -*- coding: utf-8 -*-
"""测试同步到 v18.3，并补一条 RET1 过滤的回归。"""
import io

S = r'C:\Users\user\掘金\desk\test_v180_sizing.py'
G = r'C:\Users\user\掘金\desk\test_v181_grid.py'

s = io.open(S, encoding='utf-8').read()
reps = [
 ("check('版本号 v18.x', mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2'), mod.TAG)",
  "check('版本号 v18.x', mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.3'), mod.TAG)"),
 # build 支持 ret1
 ("""def build(gaps):
    \"\"\"gaps: {sym: gap}，昨收统一 100。\"\"\"
    uni, quotes = {}, {}
    for sym, g in gaps.items():
        pc = 100.0
        uni[sym] = {'pre_close': pc, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'price': pc}""",
  """def build(gaps, ret1=None):
    \"\"\"gaps: {sym: gap}，昨收统一 100。ret1: {sym: 昨日涨跌}，缺省 0。\"\"\"
    uni, quotes = {}, {}
    ret1 = ret1 or {}
    for sym, g in gaps.items():
        pc = 100.0
        uni[sym] = {'pre_close': pc, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'price': pc, 'ret1': ret1.get(sym, 0.0)}"""),
 # 新增第 7 组
 ("""    print('')
    if FAIL:""",
  """    print('\\n【7】v18.3 剔除接飞刀（昨日跌>5%）')
    uni, quotes = build({'SHSE.110001': -0.0300, 'SHSE.110002': -0.0300,
                         'SHSE.110003': -0.0300, 'SHSE.110004': -0.0300},
                        ret1={'SHSE.110001': -0.052, 'SHSE.110002': -0.050,
                              'SHSE.110003': -0.010, 'SHSE.110004': 0.030})
    mode, plan, ind = mod._plan(uni, quotes, 30, 0.03)
    picked = [p[0] for p in plan]
    check('昨日跌 5.2% 被剔除', 'SHSE.110001' not in picked, picked)
    check('昨日正好跌 5.0% 仍接（边界含）', 'SHSE.110002' in picked, picked)
    check('昨日小跌 1% 接', 'SHSE.110003' in picked, picked)
    check('昨日涨 3% 接', 'SHSE.110004' in picked, picked)
    check('共 3 只', len(picked) == 3, picked)
    check('RET1_FLOOR=-5%', abs(mod.RET1_FLOOR + 0.05) < 1e-12, mod.RET1_FLOOR)

    print('\\n【8】v18.3 持有期与时段')
    check('11:24 开始卖', mod.EXIT_HM == 11 * 60 + 24, mod.EXIT_HM)
    check('11:29 收工', mod.DONE_HM == 11 * 60 + 29, mod.DONE_HM)
    check('触价网 13:05 起', mod.GRID_START == 13 * 60 + 5, mod.GRID_START)

    print('')
    if FAIL:"""),
]
for a, b in reps:
    if s.count(a) != 1:
        raise SystemExit('S 匹配失败(%d): %s' % (s.count(a), a[:60]))
    s = s.replace(a, b)
io.open(S, 'w', encoding='utf-8', newline='\n').write(s)
print('test_v180_sizing.py 已同步 + 新增 2 组')

g = io.open(G, encoding='utf-8').read()
a = "check('版本号 v18.2', mod.TAG == '***ST-v18.2', mod.TAG)"
b = "check('版本号 v18.3', mod.TAG == '***ST-v18.3', mod.TAG)"
if g.count(a) != 1:
    raise SystemExit('G 匹配失败')
io.open(G, 'w', encoding='utf-8', newline='\n').write(g.replace(a, b))
print('test_v181_grid.py 已同步')
