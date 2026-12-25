# coding=utf-8
"""v19.1 限价双锚测试：以开盘价为上锚。

回归点：09:30:05 现价可能已比开盘价高 1%+，只锚现价会把成交价推到回测样本之外。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import os
import sys
import tempfile

MAIN = EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'

API_SRC = '''
OrderSide_Buy = 1
OrderSide_Sell = 2
OrderType_Limit = 1
OrderType_Market = 2
PositionEffect_Open = 1
PositionEffect_Close = 2
PositionSide_Long = 1
PositionSide_Short = 2
ExecType_Trade = 15
OrderStatus_Filled = 3


def get_position(**kw):
    return []


def get_cash(**kw):
    return None


def order_volume(**kw):
    return {'cl_ord_id': 'X'}


def order_cancel(targets):
    return None


def order_target_percent(**kw):
    return {'cl_ord_id': 'T'}


def history(*a, **kw):
    return None


def current(*a, **kw):
    return None


def subscribe(*a, **kw):
    return None


def schedule(*a, **kw):
    return None


def set_token(*a, **kw):
    return None


class _Ctx(object):
    pass


def context():
    return _Ctx()
'''

FAIL = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def load():
    root = tempfile.mkdtemp(prefix='cb191_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    for p in (os.path.join(root, 'gm.py'),
              os.path.join(root, 'gm', '__init__.py'),
              os.path.join(root, 'gm', 'api.py')):
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(API_SRC if not p.endswith('__init__.py') else '')
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_v191', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def mk(price, open_px, pc=100.0):
    uni = {'X': {'pre_close': pc, 'amt20': 5e7, 'mom5': 0.0,
                 'range_prev': 0.02, 'price': pc, 'ret1': 0.0}}
    q = {'price': price, 'pre_close': pc, 'bid': price - 0.01, 'ask': price,
         'open': open_px}
    return uni, q


def main():
    mod = load()
    if getattr(mod, 'AUC_MODE', False):
        print('AUC_MODE=True，限价双锚（09:30:05 口径）已被竞价单一价撮合取代，跳过本份')
        print('对应逻辑见 test_v192_auction.py')
        return
    print('TAG=%s  OPEN_CAP=%.4f  BUY_BUFFER=%.3f'
          % (mod.TAG, mod.OPEN_CAP, mod.BUY_BUFFER))

    print('\n【1】版本与常量')
    check('版本号 v19.2', mod.TAG == '***ST-v19.2', mod.TAG)
    check('OPEN_CAP = 0.003', abs(mod.OPEN_CAP - 0.003) < 1e-12, mod.OPEN_CAP)
    check('BUY_BUFFER = 0.005', abs(mod.BUY_BUFFER - 0.005) < 1e-12, mod.BUY_BUFFER)

    # 昨收 100，开盘 95.5（-4.5%），现价冲到 96.9（比开盘高 1.47%）
    print('\n【2】冲高券：现价远高于开盘')
    uni, q = mk(96.9, 95.5)
    mode, plan, _ = mod._plan(uni, {'X': q}, 5)
    check('仍入选', mode == 'open0930' and len(plan) == 1, (mode, plan))
    if plan:
        lim = plan[0][1]
        check('限价 = 开盘×1.003（不按现价上浮）',
              abs(lim - 95.5 * 1.003) < 0.002, lim)
        check('限价低于现价（挂着等回落，不追）', lim < 96.9, (lim, 96.9))

    print('\n【3】正常券：现价低于开盘')
    uni, q = mk(94.8, 95.5)
    mode, plan, _ = mod._plan(uni, {'X': q}, 5)
    lim = plan[0][1] if plan else -1
    check('限价 = 现价×1.005（以现价为准，开盘锚不生效）',
          abs(lim - 94.8 * 1.005) < 0.002, lim)

    print('\n【4】无 open 字段：退回旧口径')
    uni, q = mk(94.8, 0.0)
    mode, plan, _ = mod._plan(uni, {'X': q}, 5)
    lim = plan[0][1] if plan else -1
    check('限价 = 现价×1.005', abs(lim - 94.8 * 1.005) < 0.002, lim)

    print('\n【5】开盘锚与现价锚取小')
    uni, q = mk(95.6, 95.5)   # 现价仅比开盘高 0.1%，开盘锚已生效
    mode, plan, _ = mod._plan(uni, {'X': q}, 5)
    lim = plan[0][1] if plan else -1
    check('取 开盘×1.003（更小）', abs(lim - 95.5 * 1.003) < 0.002, lim)

    print('\n共 %d 项，失败 %d' % (6 + 2, len(FAIL)))
    if FAIL:
        print('FAILED: ' + ', '.join(FAIL))
        sys.exit(1)


if __name__ == '__main__':
    main()
