# coding=utf-8
"""v20.7 集合竞价进场测试（重写自 v19.2 版）。

钉死的事（v20.7 口径，2026-12-16 夜改）：
  1) 时点：09:24:56 抓定盘前基准快照 → 09:25:01 起轮询到定盘价推送 → 报单，
     09:30:30 撤未成交，10:30 出场；
  2) 09:24:52 的盘口是假盘口（price 恒等于昨收、中价恒贴昨收 ±0.35%、open 还是昨日值），
     所以跳空必须用 09:25 定盘后的 open 算（= 回测里的 op），不再用中价；
  3) 没有 open 的标的直接不入池，不拿中价/现价兜底；
  4) 限价仍是昨收 × 1.000 —— 09:25 之后报出，09:30 开盘按市价成交。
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


def q(price, open_px, bid=99.98, ask=99.99, pc=100.0):
    """v20.7 快照口径：price 停在昨收（09:24:52 实测 244/244 price==昨收），open 是定盘价。"""
    return {'price': price, 'pre_close': pc, 'open': open_px,
            'quotes': [{'bid_p': bid, 'ask_p': ask}]}


def uni(n):
    return dict((s, {'pre_close': 100.0, 'amt20': 5e7, 'range_prev': 0.02, 'ret1': 0.0,
                     'mom5': 0.0})
                for s in n)


def main():
    mod = load()
    print('TAG=%s  SEND_AT=%d  CANCEL_AT=%d  EXIT_HM=%d  AUC_MODE=%s'
          % (mod.TAG, mod.SEND_AT, mod.CANCEL_AT, mod.EXIT_HM,
             getattr(mod, 'AUC_MODE', 'MISSING')))

    print('\n【1】版本与时点')
    check('版本号 v20.8', mod.TAG == '***ST-v20.8', mod.TAG)
    check('SEND_AT = 09:24:56', mod.SEND_AT == 9 * 3600 + 24 * 60 + 56, mod.SEND_AT)
    check('AUC_SNAP_AT = 09:25:01', mod.AUC_SNAP_AT == 9 * 3600 + 25 * 60 + 1, mod.AUC_SNAP_AT)
    check('AUC_LANDED_DEADLINE = 09:26:40',
          mod.AUC_LANDED_DEADLINE == 9 * 3600 + 26 * 60 + 40, mod.AUC_LANDED_DEADLINE)
    check('SEND_AT < AUC_SNAP_AT < AUC_LANDED_DEADLINE',
          mod.SEND_AT < mod.AUC_SNAP_AT < mod.AUC_LANDED_DEADLINE)
    check('CANCEL_AT = 09:30:30', mod.CANCEL_AT == 9 * 3600 + 30 * 60 + 30, mod.CANCEL_AT)
    check('撤单晚于 09:30 连续竞价', mod.CANCEL_AT > 9 * 3600 + 30 * 60)
    check('撤单早于 10:30 出场', mod.CANCEL_AT < 10 * 3600 + 30 * 60)
    check('EXIT_HM = 10:30（v20.4）', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)
    check('AUC_MODE 开启', getattr(mod, 'AUC_MODE', False) is True)

    print('\n【2】跳空 = 定盘 open / 昨收 - 1；中价再怎么动都不算数')
    u = uni(['X', 'Y', 'Z', 'M'])
    quotes = {
        'X': q(100.0, 97.00),    # 真跳空 -3.00%
        'Y': q(100.0, 99.00),    # 真跳空 -1.00%
        'Z': q(100.0, 100.40),   # 高开 +0.40%，不该入选
        'M': q(100.0, 101.50, bid=98.90, ask=99.00),  # 中价说 -1.05%，定盘 open 却 +1.5%（12-14 的 113703 就是这样被误买的）
    }
    mode, plan, ind = mod._plan(u, quotes, 10)
    check('入选 2 只', mode == 'open0930' and len(plan) == 2, (mode, plan))
    check('X 的 gap = open/昨收-1 = -3%', abs(ind['X'] + 0.03) < 1e-9, ind.get('X'))
    check('跌最深排第一', [p[0] for p in plan] == ['X', 'Y'], plan)
    check('中价为负但 open 高开的 M 不入选', 'M' not in [p[0] for p in plan], plan)
    _exp = {'X': 100.0 * (1 + mod.AUC_LIM_PREM),
            'Y': 100.0 * (1 + mod.AUC_LIM_PREM)}
    check('限价 = 昨收×1.000',
          all(abs(p[1] - mod._floor_px(_exp[p[0]])) < 1e-9 for p in plan), plan)

    print('\n【3】全部高开：一只都不买')
    quotes2 = {'X': q(100.0, 100.3), 'Y': q(100.0, 100.1), 'Z': q(100.0, 100.0)}
    mode2, plan2, _ = mod._plan(u, quotes2, 10)
    check('空计划', mode2 == 'empty' and not plan2, (mode2, plan2))

    print('\n【4】没有 open（= 定盘价未推送）的标的不入池，不拿中价/现价兜底')
    quotes3 = {'X': {'price': 96.8, 'pre_close': 100.0, 'open': 0.0},
               'Y': {'price': 98.8, 'pre_close': 100.0, 'open': 0.0,
                     'quotes': [{'bid_p': None, 'ask_p': None}]},
               'Z': {'price': 100.2, 'pre_close': 100.0, 'open': 0.0}}
    mode3, plan3, ind3 = mod._plan(u, quotes3, 10)
    check('open=0 全部出局（不再用 price 兜底）', mode3 == 'empty' and not plan3, (mode3, plan3))
    check('没有 open 的券不写进 ind', 'X' not in ind3 and 'Y' not in ind3, ind3)

    print('\n【5】昨日暴跌的券仍然不接（接飞刀闸）')
    u4 = uni(['W'])
    u4['W']['ret1'] = -0.08
    quotes4 = {'W': q(100.0, 95.0)}
    mode4, plan4, _ = mod._plan(u4, quotes4, 10)
    check('ret1=-8% 被剔除', mode4 == 'empty' and not plan4, (mode4, plan4))

    print('\n【6】open 脏值（昨日 open 级别的离谱值）被量级校验挡掉')
    u6 = uni(['D'])
    quotes6 = {'D': q(100.0, 0.5)}       # 0.5 倍昨收以下 → 视为脏值
    mode6, _, ind6 = mod._plan(u6, quotes6, 10)
    check('0.5×昨收 以下的 open 不入池', 'D' not in ind6, ind6)
    quotes7 = {'D': q(100.0, 300.0)}     # 3 倍昨收 → 视为脏值
    _, _, ind7 = mod._plan(u6, quotes7, 10)
    check('2×昨收 以上的 open 不入池', 'D' not in ind7, ind7)

    print('\n共 %d 项，失败 %d' % (10 + 4 + 1 + 2 + 1 + 2, len(FAIL)))
    if FAIL:
        print('FAILED: ' + ', '.join(FAIL))
        sys.exit(1)


if __name__ == '__main__':
    main()