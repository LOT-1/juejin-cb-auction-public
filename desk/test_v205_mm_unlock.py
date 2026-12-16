# coding=utf-8
"""v20.5 做市死锁回归测试。

12-16 盘中实测：09:33 买进的 8 只做市库存，卖一挂出去之后柜台把
available 冻成 0，`_mm_cycle` 里"卖单超时改挂买一"(2b) 与"5 分钟兜底出场"
都拿撤单前那条 pos_all 快照算 vol -> 0 -> continue，两条路都是死代码：
库存挂到 11:22（109 分钟）才等到卖一自己成交。

本测试把柜台行为建模成：
    挂出卖单 -> HELD[sym]['available'] = 0
    撤掉卖单 -> available 恢复成 volume
断言：
    【1】兜底出场（超时）先撤单、回读 available，再调 _sell —— 能卖出去
    【2】卖单超时（2b）撤单后回读 available，改按买一价重挂 —— 能挂出去
    【3】兜底出场成功后 mm['sell'] 里那只券的旧记录被清掉（不再被 2b 当超时单）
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
    root = tempfile.mkdtemp(prefix='cb205_')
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
    spec = importlib.util.spec_from_file_location('cb2_v205', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def setup(mod, books, held, mm=None, hm=10 * 60, open_sell=None):
    """books: {sym: (bid, ask)}；held: {sym: {'volume':n,'available':m}}；
    open_sell: 当前柜台上有卖单的券集合（模拟冻结）。"""
    st = {'date': mod._today(), 'uni': {}, 'mm': mm or {}, 'halt': False,
          'day_start_nav': 1000000.0}
    for sym, (b, a) in books.items():
        st['uni'][sym] = {'pre_close': 100.0, 'amt20': 5e7, 'mom5': 0.0,
                          'range_prev': 0.02, 'ret1': 0.0}
    mod._SENT = []
    mod._SOLD = []
    mod._HELD = {s: dict(v) for s, v in (held or {}).items()}
    mod._OPEN = set(open_sell or [])
    mod._HM = hm

    def snap(syms):
        return {s: {'price': books[s][0], 'quotes': [{'bid_p': books[s][0],
                                                      'ask_p': books[s][1]}]}
                for s in syms if s in books}

    mod._snapshot = snap
    mod._positions = lambda: {s: dict(v) for s, v in mod._HELD.items()}
    mod._nav = lambda: 1000000.0
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._hm = lambda: mod._HM
    mod._sec = lambda: float(mod._HM) * 60
    mod._fast_beat = lambda *a, **k: None
    mod._log = lambda *a, **k: None
    mod._cancel_ours = lambda syms: 0
    mod._mm_record = lambda *a, **k: None
    mod._save = lambda s: None

    def has_open_sell(sym):
        return sym in mod._OPEN

    def cancel_sell(sym):
        """真撤单：柜台把冻结的 available 还给持仓。"""
        if sym not in mod._OPEN:
            return True
        mod._OPEN.discard(sym)
        if sym in mod._HELD:
            mod._HELD[sym]['available'] = mod._HELD[sym].get('volume', 10)
        return True

    def fake_sell(sym, p, reason, px, state):
        # 忠实模拟真的 _sell：available < 10 就卖不出去
        if int(p.get('available') or 0) // 10 * 10 < 10:
            return False
        mod._SOLD.append((sym, reason))
        mod._HELD.pop(sym, None)
        return True

    def fake_order(**kw):
        mod._SENT.append(kw)
        return {'cl_ord_id': 'X'}

    mod._has_open_sell = has_open_sell
    mod._cancel_sell = cancel_sell
    mod._sell = fake_sell
    mod.order_volume = fake_order
    return st


def main():
    mod = load()
    print('\n【0】版本与结构')
    check('版本号 v20.5', mod.TAG == '***ST-v20.5', mod.TAG)
    check('_avail_after_cancel 存在', hasattr(mod, '_avail_after_cancel'))

    mod.MM_ON = True

    # -------- 【1】5 分钟兜底出场：卖单挂着（available=0）也要能卖出去 --------
    print('\n【1】兜底出场：撤单 -> 回读 available -> _sell')
    sym = 'SHSE.110101'
    now = 600.0 * 60          # 10:00
    mm = {'date': mod._today(), 'buy': {}, 'n': 0, 'hn': 0, 'hour': 10,
          'pos': {sym: {'px': 100.0, 'vol': 10, 't': now - 900, 'sp': 0.001}},
          'sell': {sym: {'t': now - 300, 'px': 100.11, 'o': 'x'}}}
    st = setup(mod, {sym: (100.00, 100.11)},
               held={sym: {'volume': 10, 'available': 0}},
               mm=mm, hm=600, open_sell={sym})
    mod._mm_cycle(st)
    check('超时兜底真的卖出去了', len(mod._SOLD) == 1 and mod._SOLD[0][0] == sym, mod._SOLD)
    check('卖出原因带做市', mod._SOLD and '做市' in mod._SOLD[0][1], mod._SOLD)
    check('mm pos 已清', sym not in (st['mm'].get('pos') or {}), st['mm'].get('pos'))
    check('mm sell 旧记录已清', sym not in (st['mm'].get('sell') or {}), st['mm'].get('sell'))

    # -------- 【2】卖单 60 秒超时：撤单后改按买一价重挂 --------
    print('\n【2】卖单超时 2b：撤单 -> 回读 available -> 改挂买一')
    sym = 'SHSE.110102'
    mm = {'date': mod._today(), 'buy': {}, 'n': 0, 'hn': 0, 'hour': 10, 'last_buy': now - 30,
          'pos': {sym: {'px': 100.0, 'vol': 10, 't': now - 60, 'sp': 0.001}},
          'sell': {sym: {'t': now - 61, 'px': 100.11, 'o': 'x'}}}
    st = setup(mod, {sym: (100.00, 100.11)},
               held={sym: {'volume': 10, 'available': 0}},
               mm=mm, hm=600, open_sell={sym})
    mod._mm_cycle(st)
    sells = [o for o in mod._SENT if o['side'] == 2]
    check('超时后重挂出卖单', len(sells) == 1, mod._SENT)
    if sells:
        check('改挂买一价 100.00', abs(sells[0]['price'] - 100.00) < 1e-6, sells[0]['price'])
        check('数量 10 张', sells[0].get('volume') == 10, sells[0].get('volume'))
    check('没有误走兜底强平', len(mod._SOLD) == 0, mod._SOLD)

    print('\n' + ('=' * 30))
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for n in FAIL:
            print('  - ' + n)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()