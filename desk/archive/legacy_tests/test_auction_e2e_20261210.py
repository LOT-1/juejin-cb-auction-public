# coding=utf-8
"""02 v14 竞价全链路演练：09:23 挂单 → 09:25 撤单 → 09:30 对齐 → 10:30 卖出 → 10:40 收工。

前面 28 项接口测试测的是零件，这个脚本测整条流水线：用假时钟把一天推过去，
柜台用内存桩替代，检查发了几单、张数对不对、撤了哪些、成交几只、卖了几笔、
有没有重复发单。改动任何一处时序逻辑，这里会先炸。
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
from datetime import datetime, timedelta

import pandas as pd

import _testenv  # noqa: F401  必须早于 main.py 加载，否则日志写进生产目录

BASE = r'C:\Users\user\掘金'
MAIN = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
sys.path.insert(0, BASE)

PASS = []
FAIL = []


def check(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('PASS {} {}'.format(name, detail))
    else:
        FAIL.append(name)
        print('FAIL {} {}'.format(name, detail))


class Clock(object):
    def __init__(self, dt):
        self.dt = dt

    def now(self):
        return self.dt

    def advance(self, sec):
        self.dt = self.dt + timedelta(seconds=sec)


class FakeTime(object):
    def __init__(self, clock):
        self.clock = clock

    def sleep(self, sec):
        self.clock.advance(sec)

    def time(self):
        return (self.clock.dt - datetime(1970, 1, 1)).total_seconds()


CLOCK = Clock(datetime(2026, 12, 10, 9, 23, 0))
ORDERS = []
OPEN = []
REPORTS = []
POS = {}
CASH = {'nav': 1000000.0, 'available': 1000000.0}
SEQ = [0]


def _oid():
    SEQ[0] += 1
    return 'OID%04d' % SEQ[0]


class Ret(object):
    def __init__(self, oid):
        self.oid = oid

    def __str__(self):
        return 'Order(cl_ord_id=%s)' % self.oid


def api_stub():
    api = types.ModuleType('gm.api')
    api.OrderSide_Buy = 1
    api.OrderSide_Sell = 2
    api.PositionEffect_Open = 1
    api.PositionEffect_Close = 2
    api.OrderType_Limit = 1
    api.OrderType_Market = 2
    api.PositionSide_Long = 1
    api.ExecType_Trade = 15

    def get_cash(account_id=None):
        return dict(CASH)

    def get_position(account_id=None):
        return [dict(v) for v in POS.values()]

    def order_volume(symbol=None, volume=0, side=1, order_type=1, position_effect=1,
                     price=0, account=None, **kw):
        oid = _oid()
        ORDERS.append({'symbol': symbol, 'volume': volume, 'side': side,
                       'price': price, 'cl_ord_id': oid, 'account_id': account})
        if side == 2:
            # 卖出即刻成交：从持仓里拿掉，并补一条成交回报
            POS.pop(symbol, None)
            REPORTS.append({'account_id': account, 'symbol': symbol, 'side': 2,
                            'volume': volume, 'price': price, 'exec_type': 15,
                            'created_at': CLOCK.now().strftime('%Y-%m-%d %H:%M:%S')})
        else:
            OPEN.append({'symbol': symbol, 'cl_ord_id': oid, 'side': 1,
                         'account_id': account, 'volume': volume})
        return Ret(oid)

    def order_target_percent(**kw):
        raise RuntimeError('本演练不应走到百分比下单')

    def order_cancel(targets):
        ids = set(t.get('cl_ord_id') for t in targets)
        for o in list(OPEN):
            if o['cl_ord_id'] in ids:
                OPEN.remove(o)

    def get_unfinished_orders():
        return [dict(o) for o in OPEN]

    def get_unfinished_orders_mm(account_id=None):
        return []

    def get_execution_reports():
        return [dict(r) for r in REPORTS]

    api.get_cash = get_cash
    api.get_position = get_position
    api.order_volume = order_volume
    api.order_target_percent = order_target_percent
    api.order_cancel = order_cancel
    api.get_unfinished_orders = get_unfinished_orders
    api.get_unfinished_orders_mm = get_unfinished_orders_mm
    api.get_execution_reports = get_execution_reports
    api.stop = lambda *a, **k: None

    gm = types.ModuleType('gm')
    gm.api = api
    sys.modules['gm'] = gm
    sys.modules['gm.api'] = api


PRES = [100.0, 110.0, 120.0, 105.0, 95.0, 130.0, 115.0, 102.0, 125.0, 108.0, 98.0, 118.0]
# v17.0 闸门是 [-6%, -0.8%]（相对当日横截面中位数），且限价 = 昨收×(1-0.8%+med)
# 必须不低于入选标的的指示价，等价于 gap ≤ med - 0.8%。
# 夹具：前 6 只 -7.0%~-3.8%（全部 ≤ med-0.8%），后 6 只一律 -2.0% 与中位数持平。
# 中位数 = (-3.8% + -2.0%)/2 = -2.9%；前 6 只去均值后为
# [-4.1, -3.3, -2.6, -1.9, -1.4, -0.9]%，全部在闸内；后 6 只去均值 +0.9%，全部出局。
GAPS = [-0.070, -0.062, -0.055, -0.048, -0.043, -0.038,
        -0.020, -0.020, -0.020, -0.020, -0.020, -0.020]


def live_feed_stub():
    mod = types.ModuleType('live_feed')

    def cb_universe(n=160):
        return ['SHSE.1100%02d' % i for i in range(len(PRES))]

    def cb_snapshot(syms):
        out = {}
        for s in syms:
            i = int(s[-2:])
            px = round(PRES[i] * (1 + GAPS[i]), 3)
            if s in POS:
                px = POS[s]['vwap']
            out[s] = {'price': px, 'open': px,
                      'quotes': [{'bid_p': round(px * 0.999, 3), 'ask_p': round(px * 1.001, 3)}]}
        return out

    mod.cb_universe = cb_universe
    mod.cb_snapshot = cb_snapshot
    sys.modules['live_feed'] = mod


def history_stub(api_mod):
    def history_n(symbol=None, frequency='1d', count=30, fields='', df=True):
        i = int(symbol[-2:])
        end = datetime(2026, 12, 9)
        rows = []
        for k in range(29, -1, -1):
            d = end - timedelta(days=k)
            pc = PRES[i]
            rows.append({'open': pc, 'close': pc, 'high': pc * 1.01, 'low': pc * 0.99,
                         'volume': 10000.0, 'amount': 1e8, 'eob': d})
        return pd.DataFrame(rows)

    api_mod.history_n = history_n


def load_module(tmp):
    path = os.path.join(tmp, 'main_v14.py')
    shutil.copy(MAIN, path)
    spec = importlib.util.spec_from_file_location('m02', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.STATE_PATH = os.path.join(tmp, 'state.json')
    m.CACHE_PATH = os.path.join(tmp, 'cache.json')
    m.LOG_PATH = os.path.join(tmp, 'log.txt')
    m.AUDIT_PATH = os.path.join(tmp, 'audit.jsonl')
    m.FAST_BEAT = os.path.join(tmp, 'beat.txt')
    m.KILL_PATH = os.path.join(tmp, 'off')
    m._now = CLOCK.now
    m.time = FakeTime(CLOCK)
    m._load = lambda p=None: json.load(open(p or m.STATE_PATH, encoding='utf-8')) \
        if os.path.exists(p or m.STATE_PATH) else {}
    return m


def read_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def main():
    api_stub()
    live_feed_stub()
    history_stub(sys.modules['gm.api'])
    tmp = tempfile.mkdtemp(prefix='cb2_e2e_')
    m = load_module(tmp)

    m._auction_phase()

    buys = [o for o in ORDERS if o['side'] == 1]
    # v17.2：夹具里恰好 6 只过闸门，挂单数 = min(MAX_NAMES, 6)
    NB = min(m.MAX_NAMES, 6)
    check('竞价发出 %d 单' % NB, len(buys) == NB, len(buys))
    want = []
    tws = m._sized_weights(NB)   # v17.2：核心 4 只吃满 + 卫星 2%，归一后下单
    # v16.1：限价随当日中位跳空平移，先按生产口径算出限价再用它折算张数
    _med = m._PLAN_MED[0]
    for j, o in enumerate(buys[:NB]):
        i = int(o['symbol'][-2:])
        # 必须复用生产 _floor_px（带 1e-6 容差）。手写 int(x*1000)/1000 在
        # 105.93 这类值上会因为二进制表示少 1 厘，属于测试自身的算法错误。
        lim = m._floor_px(PRES[i] * (1 + m.GAP_HI + _med))
        want.append(int((1000000 * tws[j] / lim) // 10) * 10)
    check('每单张数=净值权重折算', [o['volume'] for o in buys[:NB]] == want,
          ([(o['volume']) for o in buys[:NB]], want))
    check('限价=昨收×(1-0.8%+中位跳空)',
          all(abs(o['price'] - m._floor_px(PRES[int(o['symbol'][-2:])] * (1 + m.GAP_HI + _med))) < 1e-9
              for o in buys), (m.GAP_HI, _med))

    st = read_json(m.STATE_PATH)
    au = st.get('auction') or {}
    check('竞价已收尾 done', au.get('done') is True and au.get('mode') == 'indicative',
          {k: au.get(k) for k in ('done', 'mode', 'filled', 'cancel_left')})
    check('撤单撤干净', au.get('cancel_left') == 0, au.get('cancel_left'))
    check('未成交单未撤错', len(OPEN) == 0, len(OPEN))

    kinds = [json.loads(x)['kind'] for x in open(m.AUDIT_PATH, encoding='utf-8')]
    check('核对记录 quote×%d fill×%d' % (len(PRES), NB),
          kinds.count('quote') == len(PRES) and kinds.count('fill') == NB,
          {k: kinds.count(k) for k in set(kinds)})

    # 模拟 2 只成交（第 0、1 只），其余不成交
    orig_positions = m._positions
    m._positions = lambda: {s: {'symbol': s, 'volume': 900.0, 'available': 900.0,
                                'vwap': round(PRES[int(s[-2:])] * 0.97, 3)}
                            for s in ('SHSE.110000', 'SHSE.110001')}
    m._POS_EMPTY = {'n': 2, 'since': 0.0}
    POS['SHSE.110000'] = {'symbol': 'SHSE.110000', 'volume': 900.0,
                          'available': 900.0, 'vwap': round(PRES[0] * 0.97, 3)}
    POS['SHSE.110001'] = {'symbol': 'SHSE.110001', 'volume': 900.0,
                          'available': 900.0, 'vwap': round(PRES[1] * 0.97, 3)}

    m._sync(m._fresh_state())
    m._positions = orig_positions
    st = read_json(m.STATE_PATH)
    check('对齐补登记 2 只', len(st['positions']) == 2, list(st['positions']))

    m._trading_day = lambda: True
    m.init(None)  # 直接跑主流程，直到 10:40 收工

    st = read_json(m.STATE_PATH)
    trades = st.get('trades') or []
    check('卖出并记 2 笔交易', len(trades) == 2, [(t['symbol'], round(t['ret'], 4)) for t in trades])
    check('交易模块=auction', all(t['module'] == 'auction' for t in trades), [t['module'] for t in trades])
    check('收盘空仓', st.get('positions') == {}, st.get('positions'))
    sells = [o for o in ORDERS if o['side'] == 2]
    check('卖出按量委托 2 笔', len(sells) == 2 and all(o['volume'] % 10 == 0 for o in sells),
          [(o['symbol'], o['volume']) for o in sells])

    # 崩溃窗口演练：发完单、没撤单就重启，不能重新发单
    before = len([o for o in ORDERS if o['side'] == 1])
    st = read_json(m.STATE_PATH)
    st['auction'] = {'date': '2026-12-10', 'sending': False, 'sent': True, 'done': False,
                     'mode': 'indicative',
                     'orders': {s: {'limit': 1.0, 'weight': 0.1, 'volume': 100,
                                    'pre_close': 100.0, 'ind_gap': -0.03, 'sent_at': '09:23:31'}
                                for s in ('SHSE.110000',)}}
    with open(m.STATE_PATH, 'w', encoding='utf-8') as fh:
        json.dump(st, fh, ensure_ascii=False)
    m._auction_phase()
    after = len([o for o in ORDERS if o['side'] == 1])
    check('重启不重复发单', after == before, (before, after))

    # 关闭开关
    open(m.KILL_PATH, 'w').close()
    st['auction'] = {}
    with open(m.STATE_PATH, 'w', encoding='utf-8') as fh:
        json.dump(st, fh, ensure_ascii=False)
    m._auction_phase()
    check('开关生效不发单', len([o for o in ORDERS if o['side'] == 1]) == after,
          len([o for o in ORDERS if o['side'] == 1]))

    print('\n合计 通过 {} 失败 {}'.format(len(PASS), len(FAIL)))
    print('临时目录 {}'.format(tmp))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())

