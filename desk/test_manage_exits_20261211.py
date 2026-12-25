# coding=utf-8
"""_manage_exits 启动分支的回归测试。

2026-12-10 14:09 之后 02 每次 09:35/13:05 的 algo 进程都以 code=1 退出，
原因就是 _manage_exits 里 `au.get('date') == today` 用了未定义的 today。
py_compile 查不出来，只有这一行真的被执行才炸；而它只在"竞价没处理完"时执行，
普通测试全用 done=True 的桩，正好绕过去。

三个用例：
  1. 09:35 竞价未处理、无委托  → 不重复挂单，也不许抛异常
  2. 09:35 竞价未处理、有委托  → 必须进竞价阶段撤单核对
  3. 09:26 竞价未处理、无委托  → 开盘前，正常挂单
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import json
import os
import shutil
import sys
import tempfile

MAIN = os.environ.get('CB2_MAIN') or \
    EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'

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


def stop():
    pass
'''


def load(sec):
    root = tempfile.mkdtemp(prefix='mx_')
    pkg = os.path.join(root, 'gm')
    os.makedirs(pkg)
    open(os.path.join(pkg, '__init__.py'), 'w').write('from . import api\n')
    open(os.path.join(pkg, 'api.py'), 'w').write(API)
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)

    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_mx', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs
    mod._sec = lambda: sec
    mod._hm = lambda: sec // 60
    mod._today = lambda: '2026-12-11'
    mod._log = lambda *a, **k: None
    mod._save = lambda s: None
    mod._nav = lambda: 1000000.0
    mod._positions = lambda: {}
    mod._sync = lambda s: None
    mod._poll_fills = lambda s: None
    mod.LOOP_END = sec // 60          # 让主循环一次都不进，只测启动分支
    return mod, root


def run(kind):
    sec = {'a': 9 * 3600 + 35 * 60, 'b': 9 * 3600 + 35 * 60, 'c': 9 * 3600 + 26 * 60}[kind]
    mod, root = load(sec)
    st = {'date': '2026-12-11', 'positions': {}, 'halt': False, 'auction': {}}
    if kind == 'b':
        st['auction'] = {'date': '2026-12-11', 'sending': True, 'done': False,
                         'orders': {'SHSE.110001': {'limit': 100.0, 'volume': 100}}}
    mod._fresh_state = lambda: json.loads(json.dumps(st))
    called = {'n': 0}

    def fake_auction():
        called['n'] += 1

    mod._auction_phase = fake_auction
    fails = []
    try:
        mod._manage_exits()
    except Exception as exc:
        fails.append('%s 抛异常：%r' % (kind, exc))

    if kind == 'a':
        if called['n'] != 0:
            fails.append('a 不该重挂竞价单，实际进了 %d 次' % called['n'])
    if kind == 'b':
        if called['n'] != 1:
            fails.append('b 有未撤委托却没进竞价阶段（%d 次）' % called['n'])
    if kind == 'c':
        if called['n'] != 1:
            fails.append('c 开盘前应挂单，实际 %d 次' % called['n'])
    shutil.rmtree(root, ignore_errors=True)
    return fails


if __name__ == '__main__':
    bad = []
    for k, desc in [('a', '09:35 未处理无委托'), ('b', '09:35 有遗留委托'), ('c', '09:26 开盘前')]:
        f = run(k)
        print('%-22s %s %s' % (desc, 'OK' if not f else 'FAIL', '; '.join(f)))
        bad += f
    print('合计 通过 %d 失败 %d' % (3 - len(bad), len(bad)))
    sys.exit(1 if bad else 0)
