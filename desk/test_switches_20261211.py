# coding=utf-8
"""锁住已判死的引擎开关。

S3、S5 都有同口径的负期望证据，关掉不是随手一改，而是结论。
v22.2：生产口径 S4（昨日炸板、今日 +0.5%~4%）在 8.6M 行面板上逐笔 −0.60%、
2019–2026 逐年全负（账实 4 笔 −0.73%），也降为默认关；旧 01 账户只清仓不再开新仓。
这个测试把它钉死：默认必须关，且被关时不得下单。

S4 旧注释写的「+1.42%、八年全正」是另一套「炸板后今日封板」口径的回测，
不是生产 _entry_s4 的口径，不能用它给生产版背书。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import os
import shutil
import sys
import tempfile

MAIN = EMGM3_HOME + r'\projects\00000002-0000-4000-8000-000000000002\main.py'

API = '''
OrderSide_Buy = 1
OrderSide_Sell = 2
OrderType_Limit = 1
OrderType_Market = 2
PositionEffect_Open = 1
PositionEffect_Close = 2
PositionSide_Long = 1
PositionSide_Short = 2
ExecType_Trade = 15


def get_position(**kw):
    return []


def get_cash(**kw):
    return {'nav': 1000000.0}


def history_n(**kw):
    return None


def get_unfinished_orders_mm(**kw):
    return []


def get_unfinished_orders(**kw):
    return []


def get_execution_reports(**kw):
    return []


def order_volume(**kw):
    return {}


def order_cancel(**kw):
    return {}


def order_target_percent(**kw):
    return {}


def order_target_volume(**kw):
    return {}


def current(**kw):
    return []


def stop():
    pass
'''


def main():
    for env in ('BF_S3', 'BF_S5', 'BF_S4', 'BF_B'):
        os.environ.pop(env, None)
    root = tempfile.mkdtemp(prefix='sw_')
    pkg = os.path.join(root, 'gm')
    os.makedirs(pkg)
    open(os.path.join(pkg, '__init__.py'), 'w').write('from . import api\n')
    open(os.path.join(pkg, 'api.py'), 'w').write(API)
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    os.environ['BF01_LOG_DIR'] = logs
    sys.path.insert(0, root)

    import importlib.util
    spec = importlib.util.spec_from_file_location('m01_sw', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)

    chk(mod.S3_ENABLE is False, 'S3_ENABLE 默认应为 False')
    chk(mod.S5_ENABLE is False, 'S5_ENABLE 默认应为 False')
    chk(mod.B_ENABLE is False, 'B_ENABLE 默认应为 False')
    chk(mod.S4_ENABLE is False, 'S4_ENABLE 默认应为 False（生产口径面板证伪：-0.60%/笔）')
    chk(mod.MAX_POS == 0, 'MAX_POS 应为 0（旧 01 迁移前只清仓不开新仓）')

    # 关掉之后，_entry_s5 必须一张单都不下
    calls = []
    mod._buy = lambda *a, **k: calls.append(a) or True
    mod._positions = lambda: {}
    mod._api_pos_fail = False
    mod._index_gate = lambda: (True, 'ok')
    mod._prev_pool = lambda kind: None
    mod._tick = lambda sym: {'price': 10.0}
    st = {'positions': {}, 'pending_meta': {}, 'halt': False}
    try:
        mod._entry_s5(st)
    except Exception as exc:
        fails.append('_entry_s5 关闭态抛异常：%r' % exc)
    chk(len(calls) == 0, '_entry_s5 已关闭却下了 %d 单' % len(calls))

    print('S3=%s S5=%s S4=%s B=%s' % (mod.S3_ENABLE, mod.S5_ENABLE, mod.S4_ENABLE, mod.B_ENABLE))
    print('合计 通过 %d 失败 %d' % (6 - len(fails), len(fails)))
    for f in fails:
        print('  FAIL', f)
    shutil.rmtree(root, ignore_errors=True)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
