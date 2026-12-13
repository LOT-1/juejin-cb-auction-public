# -*- coding: utf-8 -*-
"""周一开盘预演：把 09:22→09:31 的竞价阶段离线跑一遍。

最重要的一场戏是"竞价值没落地"——12-11 就是这么归零的。
本脚本用可控时钟 + 模拟柜台，验证 v18.4 会自己切到 Plan B 并在 09:30:02 之后发单。
"""
from __future__ import print_function

import os
import shutil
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

_ORDERS = []


def get_position(**kw):
    return []


def get_cash(**kw):
    return None


def order_volume(**kw):
    _ORDERS.append(kw)
    return {'cl_ord_id': 'X%d' % len(_ORDERS)}


def order_cancel(targets):
    return None


def order_target_percent(**kw):
    _ORDERS.append(kw)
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


class Clock(object):
    """每次读时间前进 1.2 秒，让 while 循环一定能退出。"""

    def __init__(self, start):
        self.t = float(start)

    def __call__(self):
        self.t += 1.2
        return self.t


def load(tmp):
    root = os.path.join(tmp, 'root')
    os.makedirs(root)
    with open(os.path.join(root, 'gm.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.makedirs(os.path.join(root, 'gm'))
    with open(os.path.join(root, 'gm', '__init__.py'), 'w', encoding='utf-8') as fh:
        fh.write('')
    with open(os.path.join(root, 'gm', 'api.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.environ['CB2_LOG_DIR'] = os.path.join(tmp, 'logs')
    os.makedirs(os.path.join(tmp, 'logs'))
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_dry', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def scenario(ready_always, label):
    """ready_always=True：09:25 就有竞价价；False：一直读不到，逼到 Plan B。"""
    tmp = tempfile.mkdtemp(prefix='cb2dry_')
    mod = load(tmp)
    mod.time.sleep = lambda *a, **k: None

    uni = {}
    for i in range(60):
        sym = 'SHSE.11%04d' % (1000 + i)
        uni[sym] = {'pre_close': 100.0, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'ret1': 0.0}
    # 前 40 只低开 -3.5% ~ -0.75%（要 ≥OPEN_READY_MIN=20 只才认定"价已落地"），其余平开
    gaps = {}
    for i, sym in enumerate(sorted(uni)):
        gaps[sym] = (-0.035 + 0.0007 * i) if i < 40 else 0.0

    clock = Clock(9 * 3600 + 21 * 60)
    mod._sec = lambda: clock()
    mod._now = lambda: __import__('datetime').datetime(2026, 12, 14,
                                                       int(min(clock.t, 23 * 3600) // 3600),
                                                       int(min(clock.t, 23 * 3600) % 3600 // 60),
                                                       int(min(clock.t, 23 * 3600) % 60))
    mod._fast_beat = lambda *a, **k: None
    logs = []

    def _lg(m, *a):
        try:
            logs.append(m % a if a else m)
        except Exception:
            logs.append(str(m))
    mod._log = _lg
    mod._daily_cache = lambda: {}
    mod._universe = lambda daily: dict(uni)
    mod._nav = lambda: 1000000.0
    mod._positions = lambda: {}
    mod._sizing = lambda nav: (30, 0.03, 0.90)
    mod._audit = lambda *a, **k: None
    mod._cancel_ours = lambda syms: 0
    mod._heal = lambda *a, **k: None

    sent = []

    def snap(syms):
        out = {}
        t = clock.t
        for s in syms:
            pc = 100.0
            # 竞价价：09:25:05 之后才更新；ready_always=False 时永远不更新
            if ready_always and t >= 9 * 3600 + 25 * 60 + 5:
                px = pc * (1 + gaps.get(s, 0.0))
            elif (not ready_always) and t >= 9 * 3600 + 30 * 60 + 2:
                px = pc * (1 + gaps.get(s, 0.0))
            else:
                px = pc
            out[s] = {'price': px, 'open': pc, 'quotes': [
                {'bid_p': px * 0.9995, 'ask_p': px * 1.0005}]}
        return out

    mod._snapshot = snap
    mod.order_volume = lambda **kw: (sent.append(kw), {'cl_ord_id': 'X'})[1]

    ok = True
    err = ''
    try:
        mod._auction_phase()
    except Exception as exc:
        import traceback
        err = traceback.format_exc()
        ok = False

    st = {}
    try:
        import json
        with open(mod.STATE_PATH, encoding='utf-8') as fh:
            st = json.load(fh)
    except Exception:
        pass
    au = st.get('auction') or {}

    print('\n=== %s ===' % label)
    if not ok:
        print('  抛异常：')
        print(err[-1200:])
    print('  发单 {} 笔'.format(len(sent)))
    if sent:
        px = [o.get('price') for o in sent][:5]
        print('  前 5 笔限价 {}'.format(['%.3f' % p for p in px]))
        print('  价格分布：最低 %.3f 最高 %.3f' % (min(o['price'] for o in sent),
                                              max(o['price'] for o in sent)))
        # 低开 -3.5% 的券限价应约 96.5*1.005，绝不会是 100*0.995
        wrong = [o['price'] for o in sent if abs(o['price'] / 100.0 - 0.995) < 0.0005]
        print('  按昨收×0.995 算出来的废单：{} 笔（应为 0）'.format(len(wrong)))
    print('  state.auction.mode = {}  plan_b = {}  done = {}  skipped = {}'.format(
        au.get('mode'), au.get('plan_b'), au.get('done'), au.get('skipped')))
    print('  日志 {} 行，最后 10 行：'.format(len(logs)))
    for x in logs[-10:]:
        print('     ', x[:160])
    shutil.rmtree(tmp, ignore_errors=True)
    return len(sent), au


a = scenario(True, '场景A：09:25 竞价价正常落地（Plan A）')
b = scenario(False, '场景B：竞价值一直读不到（12-11 的情形）→ 应走 Plan B')

print('\n--- 判定 ---')


def chk(name, cond):
    print('  {} {}'.format('ok  ' if cond else 'FAIL', name))


chk('场景A 有发单', a[0] > 0)
chk('场景A 有竞价价阶段的结果', a[1].get('done') is True)
chk('场景A 未启用 Plan B', not a[1].get('plan_b'))
chk('场景B 有发单（没归零）', b[0] > 0)
chk('场景B 标记 plan_b', bool(b[1].get('plan_b')))
chk('场景B 没被跳过', not b[1].get('skipped'))
