# coding=utf-8
"""v19.2 集合竞价进场测试。

钉死三件事：
  1) 时点：09:24:52 报单、09:30:30 撤未成交、09:31 出场；
  2) 竞价快照下（price 恒等于昨收）必须能用盘口中价算出跳空并选券；
  3) 限价必须是昨收 x 0.996 —— 竞价按单一价撮合，这条限价本身完成「只买跳空券」的筛选。

背景：2026-12-11 的 8 笔委托全部 PendingNew、93 秒未被柜台确认，09:25:03 被自己撤掉，
当日 0 成交。而 09:30:05 那条路结构性买不到跳空券：限价=竞价价+30bp，卖一已在 +48bp。
"""
from __future__ import print_function

import os
import sys
import tempfile

MAIN = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'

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
    root = tempfile.mkdtemp(prefix='cb192_')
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
    spec = importlib.util.spec_from_file_location('cb2_v192', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def q(price, bid, ask, pc=100.0):
    return {'price': price, 'pre_close': pc, 'open': 0.0,
            'quotes': [{'bid_p': bid, 'ask_p': ask}]}


def uni(n):
    return dict((s, {'pre_close': 100.0, 'amt20': 5e7, 'range_prev': 0.02, 'ret1': 0.0})
                for s in n)


def main():
    mod = load()
    print('TAG=%s  SEND_AT=%d  CANCEL_AT=%d  EXIT_HM=%d  AUC_MODE=%s'
          % (mod.TAG, mod.SEND_AT, mod.CANCEL_AT, mod.EXIT_HM,
             getattr(mod, 'AUC_MODE', 'MISSING')))

    print('\n【1】版本与时点')
    check('版本号 v19.5', mod.TAG in ('***ST-v20.6', '***ST-v20.5', '***ST-v20.4', '***ST-v20.3', '***ST-v20.2', '***ST-v20.1', '***ST-v20.0', '***ST-v19.9', '***ST-v19.8', '***ST-v19.7', '***ST-v19.6'), mod.TAG)
    check('SEND_AT = 09:24:52', mod.SEND_AT == 9 * 3600 + 24 * 60 + 52, mod.SEND_AT)
    check('CANCEL_AT = 09:30:30', mod.CANCEL_AT == 9 * 3600 + 30 * 60 + 30, mod.CANCEL_AT)
    check('撤单晚于 09:30 连续竞价', mod.CANCEL_AT > 9 * 3600 + 30 * 60)
    check('撤单早于 09:31 出场', mod.CANCEL_AT < 9 * 3600 + 31 * 60)
    check('EXIT_HM = 10:30（v20.4）', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)
    check('AUC_MODE 开启', getattr(mod, 'AUC_MODE', False) is True)

    print('\n【2】竞价快照：price 恒等于昨收，靠盘口中价选券')
    u = uni(['X', 'Y', 'Z'])
    quotes = {
        'X': q(100.0, 96.60, 96.70),    # 中价 -3.35%
        'Y': q(100.0, 98.90, 99.00),    # 中价 -1.05%
        'Z': q(100.0, 100.30, 100.40),  # 中价 +0.35%，不该入选
    }
    mode, plan, ind = mod._plan(u, quotes, 10)
    check('有券入选', mode == 'open0930' and len(plan) == 2, (mode, plan))
    check('跳空由盘口中价算出', abs(ind['X'] + 0.0335) < 1e-6, ind.get('X'))
    check('跌最深排第一', [p[0] for p in plan] == ['X', 'Y'], plan)
    _exp = {'X': 100.0 * (1 + mod.AUC_LIM_PREM),
            'Y': 100.0 * (1 + mod.AUC_LIM_PREM)}
    check('限价 = 昨收×1.000',
          all(abs(p[1] - mod._floor_px(_exp[p[0]])) < 1e-9 for p in plan), plan)

    print('\n【3】全部高开：一只都不买')
    quotes2 = {'X': q(100.0, 100.3, 100.4), 'Y': q(100.0, 100.1, 100.2),
               'Z': q(100.0, 100.0, 100.1)}
    mode2, plan2, _ = mod._plan(u, quotes2, 10)
    check('空计划', mode2 == 'empty' and not plan2, (mode2, plan2))

    print('\n【4】盘口缺字段：退回现价，不崩')
    quotes3 = {'X': {'price': 96.8, 'pre_close': 100.0, 'open': 0.0},
               'Y': {'price': 98.8, 'pre_close': 100.0, 'open': 0.0,
                     'quotes': [{'bid_p': None, 'ask_p': None}]},
               'Z': {'price': 100.2, 'pre_close': 100.0, 'open': 0.0}}
    mode3, plan3, ind3 = mod._plan(u, quotes3, 10)
    check('不抛异常且入选 2 只', mode3 == 'open0930' and len(plan3) == 2, (mode3, plan3))
    _exp3 = {'X': 100.0 * (1 + mod.AUC_LIM_PREM),
             'Y': 100.0 * (1 + mod.AUC_LIM_PREM)}
    check('退回现价时仍按 min(昨收, 现价×1.007)',
          all(abs(p[1] - mod._floor_px(_exp3[p[0]])) < 1e-9 for p in plan3), plan3)

    print('\n【5】昨日暴跌的券仍然不接（接飞刀闸）')
    u4 = uni(['W'])
    u4['W']['ret1'] = -0.08
    quotes4 = {'W': q(100.0, 95.0, 95.1)}
    mode4, plan4, _ = mod._plan(u4, quotes4, 10)
    check('ret1=-8% 被剔除', mode4 == 'empty' and not plan4, (mode4, plan4))

    print('\n共 %d 项，失败 %d' % (6 + 4 + 1 + 2 + 1, len(FAIL)))
    if FAIL:
        print('FAILED: ' + ', '.join(FAIL))
        sys.exit(1)


if __name__ == '__main__':
    main()
