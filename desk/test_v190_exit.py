# coding=utf-8
"""v19.x 关键常量闸：把 v19.0/v19.1 的设计决策钉死在测试里。

改动任一常量都会立刻红，防止"改了参数忘了回测口径"。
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
    root = tempfile.mkdtemp(prefix='cb190_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    for p in (os.path.join(root, 'gm.py'),
              os.path.join(root, 'gm', '__init__.py'),
              os.path.join(root, 'gm', 'api.py')):
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write('' if p.endswith('__init__.py') else API_SRC)
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_v190', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def main():
    mod = load()
    print('TAG=%s' % mod.TAG)
    print('\n【1】出场与完成线')
    check('EXIT_HM = 10:30（v20.4）', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)
    check('DONE_HM = 11:29', mod.DONE_HM == 11 * 60 + 29, mod.DONE_HM)
    check('EXIT_HM 早于 DONE_HM', mod.EXIT_HM < mod.DONE_HM)

    print('\n【2】选券口径')
    check('GAP_HI = -0.2%（v20.9）', abs(mod.GAP_HI + 0.002) < 1e-12, mod.GAP_HI)
    check('GAP_LO = -6%', abs(mod.GAP_LO + 0.060) < 1e-12, mod.GAP_LO)
    check('ORDERS = 5（v20.2）', mod.ORDERS == 5, mod.ORDERS)
    check('MAX_EXPOSURE = 0.90', abs(mod.MAX_EXPOSURE - 0.90) < 1e-12, mod.MAX_EXPOSURE)
    check('MAX_W_SINGLE = 0.45（v20.1 稀缺日补满）', abs(mod.MAX_W_SINGLE - 0.45) < 1e-12, mod.MAX_W_SINGLE)
    check('ORDER_W = 敞口/只数',
          abs(mod.ORDER_W - mod.MAX_EXPOSURE / mod.ORDERS) < 1e-12, mod.ORDER_W)

    print('\n【3】执行口径')
    check('BUY_BUFFER = 0.5%', abs(mod.BUY_BUFFER - 0.005) < 1e-12, mod.BUY_BUFFER)
    check('OPEN_CAP = 0.3%', abs(mod.OPEN_CAP - 0.003) < 1e-12, mod.OPEN_CAP)
    check('OPEN_CAP 小于 BUY_BUFFER', mod.OPEN_CAP < mod.BUY_BUFFER)
    check('SEND_AT = 09:24:56（v20.7 定盘前基准快照）', mod.SEND_AT == 9 * 3600 + 24 * 60 + 56, mod.SEND_AT)
    if getattr(mod, 'AUC_MODE', False):
        # 12-14 实测：柜台 09:25 不撮合、09:30 才成交，撤单必须晚于开盘
        check('CANCEL_AT 不早于 09:30 开盘', mod.CANCEL_AT >= 9 * 3600 + 30 * 60, mod.CANCEL_AT)
        check('CANCEL_AT 早于 09:31 出场', mod.CANCEL_AT < 9 * 3600 + 31 * 60, mod.CANCEL_AT)
        check('CANCEL_AT 晚于 SEND_AT', mod.CANCEL_AT > mod.SEND_AT, mod.CANCEL_AT)
    else:
        check('CANCEL_AT 晚于 SEND_LAST', mod.CANCEL_AT > mod.SEND_LAST)

    print('\n【4】已关停模块')
    check('SR_ON = False', mod.SR_ON is False, mod.SR_ON)
    # v20.7：做市 197 轮合计 -233.81 元、均 -5.39bp/轮（恒负），关停；A 段修复后由它承担持续交易
    check('MM_ON = False（v20.7 关停做市）', mod.MM_ON is False, mod.MM_ON)

    print('\n【5】版本')
    check('TAG 为 v19/v20 系列', mod.TAG.startswith(('***ST-v19', '***ST-v20')), mod.TAG)

    n = 19
    print('\n共 %d 项，失败 %d' % (n, len(FAIL)))
    if FAIL:
        print('FAILED: ' + ', '.join(FAIL))
        sys.exit(1)


if __name__ == '__main__':
    main()
