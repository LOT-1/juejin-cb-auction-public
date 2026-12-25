# coding=utf-8
"""v19.9 结构层单元测试：热加载 / 单券熔断 / 波动闸 / 自适应仓位。

这四项都在 _mm_cycle 里，前面 test_v184_mm.py 测的是"挂不挂、挂多少"，
这里只测"多出来的四道闸有没有真的把单挡下来"。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import io
import json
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
    root = tempfile.mkdtemp(prefix='cb199_')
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
    spec = importlib.util.spec_from_file_location('cb2_v199', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def setup(mod, books, mm=None, hm=10 * 60):
    st = {'date': mod._today(), 'uni': {}, 'mm': mm or {}, 'halt': False,
          'day_start_nav': 1000000.0}
    for sym, (b, a) in books.items():
        st['uni'][sym] = {'pre_close': 100.0, 'amt20': 5e7, 'mom5': 0.0,
                          'range_prev': 0.02, 'ret1': 0.0}
    mod._SENT = []
    mod._HELD = {}
    mod._HM = hm
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._hm = lambda: mod._HM
    mod._sec = lambda: float(mod._HM) * 60
    mod._fast_beat = lambda *a, **k: None
    mod._log = lambda *a, **k: None
    mod._has_open_sell = lambda sym, state=None: False
    mod._cancel_ours = lambda syms: 0
    mod._positions = lambda: dict(mod._HELD)
    mod._nav = lambda: 1000000.0
    mod._save = lambda s: None
    mod._mm_record = lambda *a, **k: None

    def snap(syms):
        return {s: {'price': books[s][0],
                    'quotes': [{'bid_p': books[s][0], 'ask_p': books[s][1]}]}
                for s in syms if s in books}

    mod._snapshot = snap

    def fake_order(**kw):
        mod._SENT.append(kw)
        return {'cl_ord_id': 'X'}

    mod.order_volume = fake_order
    mod._sell = lambda *a, **k: True
    return st


def main():
    mod = load()
    print('常量：波动闸 %.0fbp  熔断 %d 轮/%.0fbp  自适应 %s'
          % (mod.MM_VOL_CAP, mod.MM_BAN_ROUNDS, mod.MM_BAN_BP, mod.MM_ADAPT))

    print('\n【1】常量口径')
    check('版本号 v20.8', mod.TAG == '***ST-v20.8', mod.TAG)
    check('波动闸 60bp', abs(mod.MM_VOL_CAP - 60.0) < 1e-9, mod.MM_VOL_CAP)
    check('熔断 3 轮 -25bp',
          mod.MM_BAN_ROUNDS == 3 and abs(mod.MM_BAN_BP + 25.0) < 1e-9,
          (mod.MM_BAN_ROUNDS, mod.MM_BAN_BP))
    check('自适应开启', mod.MM_ADAPT is True, mod.MM_ADAPT)

    print('\n【2】参数热加载')
    pfile = mod.MM_PARAMS
    with io.open(pfile, 'w', encoding='utf-8') as fh:
        json.dump({'MM_LIFT_TICK': 5, 'MM_SPREAD_CAP': 22.0,
                   'MM_BOOK': 'should_not_change'}, fh)
    mod._MM_HOT['mtime'] = 0.0
    mod._MM_HOT['ts'] = 0.0
    mod._mm_reload()
    check('抬价 3→5', mod.MM_LIFT_TICK == 5, mod.MM_LIFT_TICK)
    check('价差上限 15→22', abs(mod.MM_SPREAD_CAP - 22.0) < 1e-9, mod.MM_SPREAD_CAP)
    check('MM_BOOK 不许被改', mod.MM_BOOK.endswith('mm_rounds.jsonl'), mod.MM_BOOK)
    # 文件没变就不重复加载
    mod._MM_HOT['ts'] = 0.0
    before = mod.MM_LIFT_TICK
    mod._mm_reload()
    check('文件未改动不重载', mod.MM_LIFT_TICK == before, mod.MM_LIFT_TICK)
    mod.MM_LIFT_TICK = 3
    mod.MM_SPREAD_CAP = 15.0
    os.remove(pfile)

    # v20.7：生产已关停做市（MM_ON=False），下面几节单测 _mm_cycle 内部逻辑，手工打开
    mod.MM_ON = True

    print('\n【3】单券熔断')
    mod._MM_SYM.clear()
    mod._MM_SYM['SHSE.110099'] = [3, -30.0]
    # 先把当日预算标记成"已恢复"，否则第一次 _mm_cycle 会走 _mm_day_restore
    # 把刚设好的单券统计清空（换日重建是 v19.9 的正确行为，这里只是绕开它）
    mod._MM_DAY.update({'date': mod._today(), 'rmb': 0.0, 'n': 0, 'stopped': False})
    books = {'SHSE.110099': (100.00, 100.11), 'SHSE.110098': (100.00, 100.11)}
    st = setup(mod, books)
    st['mm'] = {'date': mod._today(), 'pos': {}, 'buy': {}, 'sell': {},
                'n': 0, 'last_buy': 0, 'hour': -1, 'hn': 0, 'mid': {}, 'scale': 1.0}
    mod._mm_refresh = lambda mm, state: mm.update({'watch': list(books)})
    mod._mm_cycle(st)
    syms = [o.get('symbol') for o in mod._SENT]
    check('熔断券不下单', 'SHSE.110099' not in syms, syms)
    check('未熔断券照常下单', 'SHSE.110098' in syms, syms)
    # 3 轮但只亏 10bp：不该熔断
    mod._MM_SYM['SHSE.110099'] = [3, -10.0]
    st = setup(mod, books)
    st['mm'] = {'date': mod._today(), 'pos': {}, 'buy': {}, 'sell': {},
                'n': 0, 'last_buy': 0, 'hour': -1, 'hn': 0, 'mid': {}, 'scale': 1.0}
    mod._mm_cycle(st)
    syms = [o.get('symbol') for o in mod._SENT]
    check('亏得不够不熔断', 'SHSE.110099' in syms, syms)

    print('\n【4】波动闸')
    mod._MM_SYM.clear()
    NOW = float(10 * 60) * 60
    mid_bad = [[NOW - 60 + i * 5, 100.0] for i in range(12)]
    mid_bad[-1] = [NOW - 2, 100.7]          # 60 秒内跳 70bp
    mid_ok = [[NOW - 60 + i * 5, 100.0 + i * 0.01] for i in range(12)]
    books = {'SHSE.110097': (100.66, 100.78), 'SHSE.110096': (100.10, 100.21)}
    st = setup(mod, books)
    st['mm'] = {'date': mod._today(), 'pos': {}, 'buy': {}, 'sell': {},
                'n': 0, 'last_buy': 0, 'hour': -1, 'hn': 0,
                'mid': {'SHSE.110097': mid_bad, 'SHSE.110096': mid_ok},
                'scale': 1.0}
    mod._mm_cycle(st)
    syms = [o.get('symbol') for o in mod._SENT]
    check('振幅 70bp 的券不接', 'SHSE.110097' not in syms, syms)
    check('平稳券照常下单', 'SHSE.110096' in syms, syms)

    print('\n【5】自适应仓位')
    mod._MM_HIST[:] = [-15.0] * 20
    books = {'SHSE.110095': (100.00, 100.11)}
    st = setup(mod, books)
    st['mm'] = {'date': mod._today(), 'pos': {}, 'buy': {}, 'sell': {},
                'n': 0, 'last_buy': 0, 'hour': -1, 'hn': 0, 'mid': {}, 'scale': 1.0}
    mod._mm_cycle(st)
    v_bad = mod._SENT[0]['volume'] if mod._SENT else 0
    check('连亏时倍率 0.5', abs(float(st['mm'].get('scale') or 0) - 0.5) < 1e-9,
          st['mm'].get('scale'))
    mod._MM_HIST[:] = [9.0] * 20
    st = setup(mod, books)
    st['mm'] = {'date': mod._today(), 'pos': {}, 'buy': {}, 'sell': {},
                'n': 0, 'last_buy': 0, 'hour': -1, 'hn': 0, 'mid': {}, 'scale': 1.0}
    mod._mm_cycle(st)
    v_good = mod._SENT[0]['volume'] if mod._SENT else 0
    check('连胜时倍率 1.3', abs(float(st['mm'].get('scale') or 0) - 1.3) < 1e-9,
          st['mm'].get('scale'))
    check('仓位随倍率放大', v_good > v_bad, (v_bad, v_good))
    mod._MM_HIST[:] = []

    print('\n【6】重启从账本重建单券统计与滚动窗口')
    with io.open(mod.MM_BOOK, 'w', encoding='utf-8') as fh:
        for sym, bp in (('SHSE.110001', -20.0), ('SHSE.110001', -12.0),
                        ('SHSE.110001', -3.0), ('SHSE.110002', 8.0)):
            fh.write(json.dumps({'date': mod._today(), 'sym': sym, 'bp': bp,
                                 'rmb': bp * 3.0}) + '\n')
    mod._MM_SYM.clear()
    del mod._MM_HIST[:]
    mod._MM_DAY.update({'date': None, 'rmb': 0.0, 'n': 0, 'stopped': False})
    mod._mm_day_restore()
    a = mod._MM_SYM.get('SHSE.110001') or [0, 0.0]
    check('单券轮数恢复', a[0] == 3, a)
    check('单券累计恢复', abs(a[1] + 35.0) < 1e-6, a)
    check('滚动窗口恢复', len(mod._MM_HIST) == 4, len(mod._MM_HIST))
    check('恢复后触发熔断判定', a[0] >= mod.MM_BAN_ROUNDS and a[1] <= mod.MM_BAN_BP, a)

    print('')
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for f in FAIL:
            print('  - %s' % f)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    main()