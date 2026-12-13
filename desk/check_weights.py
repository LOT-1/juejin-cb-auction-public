# -*- coding: utf-8 -*-
"""验算：三腿核心 + 卫星，在 e=0/0.3/0.6/1.0 四档下权重合计必须精确等于 1。"""
import importlib.util
import os

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

MODS = [("***ST", r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py'),
        ("**ST", r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py')]


class Ctx(object):
    pass


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


for tag, path in MODS:
    m = load(path, 'm_' + tag.replace('*', 's'))
    print('\n== %s  CORE_W=%.2f  CORE_PARTS=%s ==' % (tag, m.CORE_W, m.CORE_PARTS))
    for e in (0.0, 0.3, 0.6, 1.0):
        m._risk_state = (lambda e=e: (e, 4.08, 4.605, False))
        tgt, off = m._targets(Ctx())
        total = sum(w for _, w in tgt)
        bond = dict(tgt).get(m.BOND, 0.0)
        print('  e=%.1f 合计 %.6f  国债 %.3f  红利 %.3f  黄金 %.3f  卫星 %s' % (
            e, total, bond,
            dict(tgt).get(m.RISK_ASSET, 0.0), dict(tgt).get(m.GOLD, 0.0),
            ', '.join('%s %.3f' % (s, w) for s, w in tgt
                      if s not in m.CORE_SYMS) or '无'))
        assert abs(total - 1.0) < 1e-9, '合计不等于 1!'
print('\n四档全部精确为 1.000000')
