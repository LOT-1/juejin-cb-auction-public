# coding=utf-8
"""v18.4 做市模块的单元测试。

被测规则（main.py::_mm_cycle）：
    价差 < MM_MIN_SPREAD(8bp) 一律不挂
    只挂买一价，不追价
    有库存就挂卖一价（被动，不是 _sell 的吃 bid）
    浮亏 <= -1% 或持有 >= 20 分钟 或 14:50 之后 → 主动出
    最多 MM_MAX 只同时做；熔断后不再开新仓
    09:31 之前不挂单（避开 A 段 09:30:20 的撤单）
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
    root = tempfile.mkdtemp(prefix='cb184_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    with open(os.path.join(root, 'gm.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.makedirs(os.path.join(root, 'gm'), exist_ok=True)
    with open(os.path.join(root, 'gm', '__init__.py'), 'w', encoding='utf-8') as fh:
        fh.write('')
    with open(os.path.join(root, 'gm', 'api.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_v184', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def setup(mod, books, held=None, mm=None, halt=False, hm=10 * 60):
    """books: {sym: (bid, ask)}。held: {sym: pos}。"""
    st = {'date': mod._today(), 'uni': {}, 'mm': mm or {}, 'halt': halt,
          'day_start_nav': 1000000.0}
    for sym, (b, a) in books.items():
        st['uni'][sym] = {'pre_close': 100.0, 'amt20': 5e7, 'mom5': 0.0,
                          'range_prev': 0.02, 'ret1': 0.0}
    mod._SENT = []
    mod._SOLD = []
    mod._HELD = dict(held or {})
    mod._HM = hm

    def snap(syms):
        return {s: {'price': books[s][0], 'quotes': [{'bid_p': books[s][0],
                                                      'ask_p': books[s][1]}]}
                for s in syms if s in books}

    mod._snapshot = snap
    mod._positions = lambda: dict(mod._HELD)
    mod._nav = lambda: 1000000.0
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._hm = lambda: mod._HM
    mod._sec = lambda: float(mod._HM) * 60
    mod._fast_beat = lambda *a, **k: None
    mod._log = lambda *a, **k: None
    mod._has_open_sell = lambda sym: False
    mod._cancel_ours = lambda syms: 0
    mod._mm_record = lambda *a, **k: None

    def fake_order(**kw):
        mod._SENT.append(kw)
        return {'cl_ord_id': 'X'}

    def fake_sell(sym, p, reason, px, state):
        mod._SOLD.append((sym, reason))
        mod._HELD.pop(sym, None)
        return True

    mod.order_volume = fake_order
    mod._sell = fake_sell
    mod._save = lambda s: None
    return st


def main():
    mod = load()
    print('常量：价差门槛 %.1fbp  最多 %d 只  单只 %.1f%%  止损 %.1f%%  持有 %d 分  起 %02d:%02d'
          % (mod.MM_MIN_SPREAD * 1e4, mod.MM_MAX, mod.MM_W * 100,
             mod.MM_STOP * 100, mod.MM_HOLD_MIN,
             mod.MM_START // 60, mod.MM_START % 60))

    print('\n【0】常量口径')
    check('版本号 v19.5', mod.TAG in ('***ST-v19.5', '***ST-v19.4', '***ST-v19.2'), mod.TAG)
    # v18.6：真 3 秒盘口实测做市净 -7.58bp/轮，生产默认必须是关的
    check('生产默认关闭做市', mod.MM_ON is False, mod.MM_ON)
    check('价差门槛 8bp', abs(mod.MM_MIN_SPREAD - 0.0008) < 1e-12, mod.MM_MIN_SPREAD)
    check('最多 6 只', mod.MM_MAX == 6, mod.MM_MAX)
    check('单只 1.2%', abs(mod.MM_W - 0.012) < 1e-12, mod.MM_W)
    check('止损 -1%', abs(mod.MM_STOP + 0.010) < 1e-12, mod.MM_STOP)
    check('09:31 起', mod.MM_START == 571, mod.MM_START)

    # v18.6：生产默认关闭（上面已断言）。下面各节专门测做市逻辑，这里手工打开。
    mod.MM_ON = True

    print('\n【1】价差过滤')
    st = setup(mod, {'SHSE.110001': (100.00, 100.02),      # 2bp，太窄
                     'SHSE.110002': (100.00, 100.10)})     # 10bp，够
    mod._mm_cycle(st)
    got = [o['symbol'] for o in mod._SENT]
    check('2bp 不挂', 'SHSE.110001' not in got, got)
    check('10bp 挂买', 'SHSE.110002' in got, got)
    if got:
        o = [x for x in mod._SENT if x['symbol'] == 'SHSE.110002'][0]
        check('挂买一价', abs(o['price'] - 100.00) < 1e-6, o['price'])
        check('方向是买', o['side'] == 1, o['side'])
    check('只挂 1 张单', len(mod._SENT) == 1, len(mod._SENT))

    print('\n【2】价差刚好 8bp 边界')
    st = setup(mod, {'SHSE.110003': (100.00, 100.08)})
    mod._mm_cycle(st)
    check('8.0bp 挂单（边界含）', len(mod._SENT) == 1, len(mod._SENT))

    print('\n【3】有库存 → 挂卖一，不是吃 bid')
    st = setup(mod, {'SHSE.110004': (100.00, 100.12)},
               held={'SHSE.110004': {'available': 10, 'volume': 10}},
               mm={'date': mod._today(), 'pos': {'SHSE.110004': {'px': 100.0, 'vol': 10, 't': 36000, 'sp': 0.001}},
                   'buy': {}, 'sell': {}, 'n': 0})
    mod._mm_cycle(st)
    sells = [o for o in mod._SENT if o['side'] == 2]
    check('挂出卖单', len(sells) == 1, mod._SENT)
    if sells:
        check('卖价=卖一 100.12', abs(sells[0]['price'] - 100.12) < 1e-6, sells[0]['price'])
    check('没有吃 bid 强平', len(mod._SOLD) == 0, mod._SOLD)

    print('\n【4】库存止损')
    st = setup(mod, {'SHSE.110005': (98.80, 98.95)},
               held={'SHSE.110005': {'available': 10, 'volume': 10}},
               mm={'date': mod._today(), 'pos': {'SHSE.110005': {'px': 100.0, 'vol': 10, 't': 36000, 'sp': 0.001}},
                   'buy': {}, 'sell': {}, 'n': 0})
    mod._mm_cycle(st)
    check('浮亏 -1.2% 触发强平', len(mod._SOLD) == 1, mod._SOLD)
    check('强平原因含做市', mod._SOLD and '做市' in mod._SOLD[0][1], mod._SOLD)

    print('\n【5】库存超时（20 分钟）')
    st = setup(mod, {'SHSE.110006': (100.30, 100.45)},
               held={'SHSE.110006': {'available': 10, 'volume': 10}},
               mm={'date': mod._today(), 'pos': {'SHSE.110006': {'px': 100.0, 'vol': 10, 't': 36000, 'sp': 0.001}},
                   'buy': {}, 'sell': {}, 'n': 0}, hm=630)
    mod._mm_cycle(st)
    check('持 30 分钟 → 强平', len(mod._SOLD) == 1, mod._SOLD)

    print('\n【6】熔断与时段')
    st = setup(mod, {'SHSE.110007': (100.00, 100.20)}, halt=True)
    mod._mm_cycle(st)
    check('熔断后不挂单', len(mod._SENT) == 0, mod._SENT)
    st = setup(mod, {'SHSE.110008': (100.00, 100.20)}, hm=9 * 60 + 20)
    mod._mm_cycle(st)
    check('09:20 不挂单（A 段还没结束）', len(mod._SENT) == 0, mod._SENT)
    st = setup(mod, {'SHSE.110009': (100.00, 100.20)}, hm=14 * 60 + 55)
    mod._mm_cycle(st)
    check('14:55 不挂单', len(mod._SENT) == 0, mod._SENT)

    print('\n【7】槽位上限')
    books = {'SHSE.1200%02d' % i: (100.00, 100.30) for i in range(1, 13)}
    st = setup(mod, books)
    mod._mm_cycle(st)
    check('12 只候选只挂 6 张', len(mod._SENT) == 6, len(mod._SENT))

    print('\n【8】成交与轮次记账')
    st = setup(mod, {'SHSE.110010': (100.00, 100.20)})
    mod._mm_cycle(st)
    check('挂出买单', len(mod._SENT) == 1, mod._SENT)
    sp_sent = (st['mm'].get('buy') or {}).get('SHSE.110010', {}).get('sp')
    check('挂单记下当时价差', sp_sent and abs(sp_sent - 0.002) < 1e-9, sp_sent)
    # 模拟成交：账户出现该券
    mod._HELD['SHSE.110010'] = {'available': 10, 'volume': 10}
    mod.MM_ON = True      # v18.6 生产默认关，这里手工开起来单独测做市逻辑
    mod._mm_cycle(st)
    pos = (st['mm'].get('pos') or {}).get('SHSE.110010')
    check('成交后进库存', pos is not None, st['mm'].get('pos'))
    if pos:
        check('库存带价差', abs(float(pos.get('sp') or 0) - 0.002) < 1e-9, pos.get('sp'))
        check('库存用秒记时（不是分钟）', 9 * 3600 <= float(pos.get('t') or 0) <= 15 * 3600, pos.get('t'))
    # 模拟卖单成交：账户无该券
    st['mm']['sell']['SHSE.110010'] = {'px': 100.20, 'vol': 10, 't': 0, 'sp': 0.002}
    mod._HELD.pop('SHSE.110010', None)
    n0 = int(st['mm'].get('n') or 0)
    mod._mm_cycle(st)
    check('卖单成交 → 轮次 +1', int(st['mm'].get('n') or 0) == n0 + 1, st['mm'].get('n'))
    check('库存已清', 'SHSE.110010' not in (st['mm'].get('pos') or {}), st['mm'].get('pos'))

    print('\n【9】按实测账本自适应定规模')
    def feed(vals):
        mod.MM_ON = True
        mod.MM_W, mod.MM_MAX, mod.MM_MIN_SPREAD = 0.012, 6, 0.0008
        with open(mod.MM_BOOK, 'w', encoding='utf-8') as fh:
            for v in vals:
                fh.write('{"bp": %r}\n' % v)
        mod._mm_calibrate()

    feed([2.0] * 20)
    check('不足 30 轮不升档', abs(mod.MM_W - 0.012) < 1e-9 and mod.MM_MAX == 6, (mod.MM_W, mod.MM_MAX))
    feed([2.0] * 40)
    check('30 轮中位 +2bp → 2.5%/8 只/10bp',
          abs(mod.MM_W - 0.025) < 1e-9 and mod.MM_MAX == 8 and abs(mod.MM_MIN_SPREAD - 0.0010) < 1e-12,
          (mod.MM_W, mod.MM_MAX, mod.MM_MIN_SPREAD))
    feed([4.0] * 120)
    check('100 轮中位 +4bp → 5%/10 只/12bp',
          abs(mod.MM_W - 0.050) < 1e-9 and mod.MM_MAX == 10 and abs(mod.MM_MIN_SPREAD - 0.0012) < 1e-12,
          (mod.MM_W, mod.MM_MAX, mod.MM_MIN_SPREAD))
    feed([-3.0] * 40)
    check('30 轮中位 -3bp → 关停', mod.MM_ON is False, mod.MM_ON)

    print('\n【10】按市场费率抬门槛（2026-12-14 官方表：沪深均 0.1‰ = 1bp/边）')
    mod.MM_ON = True   # 【9】最后一组把关停断言留在了 False
    mod.MM_W, mod.MM_MAX, mod.MM_MIN_SPREAD = 0.012, 6, 0.0008
    check('深市门槛常量 1bp', abs(mod.MM_FEE_BP['SZ'] - 1.0) < 1e-9, mod.MM_FEE_BP)
    check('沪市门槛常量 1bp', abs(mod.MM_FEE_BP['SH'] - 1.0) < 1e-9, mod.MM_FEE_BP)
    # 深市 10bp 价差：门槛 max(8, 4+2*1)=8 → 该挂
    st = setup(mod, {'SZSE.123001': (100.00, 100.10)})
    mod._mm_cycle(st)
    check('深市 10bp 挂', len(mod._SENT) == 1, [(o['symbol'], o['price']) for o in mod._SENT])
    # 深市 7bp：低于 8bp 基准 → 不该挂
    st = setup(mod, {'SZSE.123002': (100.00, 100.07)})
    mod._mm_cycle(st)
    check('深市 7bp 不挂', len(mod._SENT) == 0, mod._SENT)
    # 沪市 10bp：门槛 max(8, 4+2)=8 → 该挂
    st = setup(mod, {'SHSE.110011': (100.00, 100.10)})
    mod._mm_cycle(st)
    check('沪市 10bp 挂', len(mod._SENT) == 1, mod._SENT)

    print('')
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for f in FAIL:
            print('  - %s' % f)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    main()
