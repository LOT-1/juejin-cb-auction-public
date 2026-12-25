# coding=utf-8
"""v20.5 + v20.6 做市死锁/卡单回归测试。

12-16 盘中实测两件事：
  · 09:33 买进的 8 只做市库存，卖一挂出去之后柜台把 available 冻成 0，
    "卖单超时改挂买一"(2b) 与"5 分钟兜底出场"都拿撤单前的快照算 vol -> 0。
  · v20.5 想"先撤单再回读"，但撤单本身是空撤：get_orders()/get_unfinished_orders()
    在这个环境恒返回空，真正有数据的是 get_unfinished_orders_mm()，而它的行
    side=None、买卖量=0 → 旧 _side_of 兜底当"买单" → _cancel_sell 找不到卖单
    却返回 True → available 仍是 0。两只券的卖单从 13:15 挂到 15:00 过期。
  · 同时买腿 vol=_lot_volume(nav, MM_W*scale, bid) 在自适应 scale=0.5 时只有
    0.1% 仓，100 元以上券不足 1 手 → continue，午后一小时没挂出一笔买单。

本测试把柜台行为建模成：
    挂出卖单 -> HELD[sym]['available'] = 0
    撤掉卖单（按 cl_ord_id）-> available 恢复成 volume
断言：
    【1】兜底出场（超时）先撤单、回读 available，再调 _sell —— 能卖出去
    【2】卖单超时（2b）撤单后回读 available，改按买一价重挂 —— 能挂出去
    【3】-mm 行没有 side：order_business 2→卖 / 1→买 / 认不出→None
    【4】_cancel_sell 按该券未结 cl_ord_id 撤；撤不掉返回 False；_has_open_sell 按 cid
    【5】自适应倍率 0.5 时买腿仍至少挂 1 手（max(10, …)），且桶里记下 cid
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

    def has_open_sell(sym, state=None):
        return sym in mod._OPEN

    def cancel_sell(sym, state=None):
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
    REAL = dict((k, getattr(mod, k)) for k in
                ('_has_open_sell', '_cancel_sell', '_unfinished', 'order_cancel'))
    print('\n【0】版本与结构')
    check('版本号 v20.8', mod.TAG == '***ST-v20.8', mod.TAG)
    check('_avail_after_cancel 存在', hasattr(mod, '_avail_after_cancel'))
    check('_open_cids / _ord_cid 存在',
          hasattr(mod, '_open_cids') and hasattr(mod, '_ord_cid'))
    src = open(MAIN, encoding='utf-8').read()
    check('买腿有 1 手下限 max(10, ...)',
          'max(10, _lot_volume(nav, MM_W * scale, bid))' in src)
    check('_side_of 认不出返回 None', 'return None' in src)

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

    # -------- 【3】-mm 行方向：order_business 1=买 2=卖，认不出=None --------
    print('\n【3】-mm 行方向识别')
    check('side=None + order_business=2 -> Sell',
          mod._side_of({'side': None, 'order_business': 2}) == mod.OrderSide_Sell)
    check('side=None + order_business=1 -> Buy',
          mod._side_of({'side': None, 'order_business': 1}) == mod.OrderSide_Buy)
    check('side 有值优先', mod._side_of({'side': 2, 'order_business': 1}) == mod.OrderSide_Sell)
    check('认不出 -> None（不再兜底当买）', mod._side_of({}) is None
          and mod._side_of({'order_business': 0}) is None)
    check('带量时按报量认', mod._side_of({'sell_volume': 10}) == mod.OrderSide_Sell)

    # -------- 【4】_cancel_sell 按 cl_ord_id 撤，撤不干净返回 False --------
    print('\n【4】_cancel_sell 按该券未结 cl_ord_id 撤')
    sym = 'SHSE.110103'
    rows = [{'symbol': sym, 'cl_ord_id': 'c1', 'order_business': 2,
             'account_id': mod.ACCOUNT_ID, 'side': None, 'price': 0, 'volume': 0}]
    calls = []

    def unf():
        return [dict(r) for r in rows]

    def oc(targets):
        calls.append(list(targets))
        ids = set(t['cl_ord_id'] for t in targets)
        rows[:] = [r for r in rows if r.get('cl_ord_id') not in ids]

    orig_unf, orig_oc = REAL['_unfinished'], REAL['order_cancel']
    mod._has_open_sell = REAL['_has_open_sell']       # 用真的实现，不用 setup 的桩
    mod._cancel_sell = REAL['_cancel_sell']
    mod._unfinished = unf
    mod.order_cancel = oc
    mod._UNF_CACHE['rows'] = None
    mod._UNF_CACHE['t'] = 0.0
    sth = {'mm': {'sell': {sym: {'t': 0, 'px': 100.1, 'cid': 'c1'}}}}
    check('_has_open_sell 按 cid 命中', mod._has_open_sell(sym, sth) is True)
    check('_cancel_sell 真撤掉', mod._cancel_sell(sym, sth) is True and not rows and calls)
    check('撤单请求带 cl_ord_id', bool(calls) and calls[0][0]['cl_ord_id'] == 'c1', calls)
    check('撤后 _has_open_sell=False', mod._has_open_sell(sym, sth) is False)
    rows.append({'symbol': sym, 'cl_ord_id': 'c2', 'order_business': 2})
    mod._UNF_CACHE['rows'] = None
    check('老状态没 cid：有未结即当有卖单',
          mod._has_open_sell(sym, {'mm': {'sell': {sym: {'t': 0}}}}) is True)
    mod.order_cancel = lambda targets: calls.append(list(targets))   # 柜台不理
    mod._UNF_CACHE['rows'] = None
    check('撤不干净返回 False', mod._cancel_sell(sym, sth) is False)
    mod._unfinished, mod.order_cancel = orig_unf, orig_oc
    mod._UNF_CACHE['rows'] = None
    mod._UNF_CACHE['t'] = 0.0

    # -------- 【5】买腿下限：自适应倍率 0.5（0.1% 仓）也要挂得出 1 手 --------
    print('\n【5】买腿下限 max(10, ...)：150 元券在 0.1% 仓下仍挂 10 张')
    sym = 'SHSE.110105'
    import time as _t
    mm = {'date': mod._today(), 'buy': {}, 'sell': {}, 'pos': {}, 'n': 0, 'hn': 0,
          'hour': 10, 'last_buy': 0, 'watch': [sym], 'need': {sym: 8.0},
          'scan_ts': _t.time() + 999.0, 'mid': {}, 'scale': 1.0}
    st = setup(mod, {sym: (150.00, 150.15)}, held={}, mm=mm, hm=600)
    mod._mm_day_restore()            # 先把 _MM_DAY 置成今天，免得 _mm_state 清空 _MM_HIST
    mod._MM_DAY.update({'rmb': 0.0, 'n': 0, 'stopped': False})
    del mod._MM_HIST[:]
    mod._MM_HIST.extend([-30.0] * 8)  # 近 8 轮均值 -30bp -> 自适应倍率 0.5
    mod._mm_cycle(st)
    buys = [o for o in mod._SENT if o['side'] == 1]
    check('倍率 0.5 仍挂出买单', len(buys) == 1, buys)
    if buys:
        check('数量至少 1 手（10 张）', buys[0].get('volume', 0) >= 10, buys[0].get('volume'))
        check('价格=买一+3tick 150.003', abs(buys[0]['price'] - 150.003) < 1e-6, buys[0]['price'])
    check('买腿桶里记了 cl_ord_id',
          ((st['mm'].get('buy') or {}).get(sym) or {}).get('cid') == 'X',
          st['mm'].get('buy'))
    check('scale 记为 0.5', abs(float(st['mm'].get('scale') or 0) - 0.5) < 1e-9,
          st['mm'].get('scale'))

    # -------- 【6】跨日遗留做市库存并入 positions（exit_now），开盘第一轮就出 --------
    print('\n【6】跨日做市库存并入持仓，开盘即出')
    sym = 'SHSE.110106'
    old_st = {'date': '2026-12-15', 'positions': {},
              'mm': {'date': '2026-12-15', 'pos': {sym: {'px': 100.0, 'vol': 10, 't': 1, 'sp': 0.001}},
                     'buy': {}, 'sell': {}},
              'grid': {'date': '2026-12-15', 'pos': {}}}
    orig_load = mod._load
    mod._load = lambda path=None: old_st
    mod._positions = lambda: {sym: {'volume': 10, 'available': 10, 'vwap': 100.5}}
    mod._nav = lambda: 1000000.0
    try:
        fs = mod._fresh_state()
    finally:
        mod._load = orig_load
    ent = (fs.get('positions') or {}).get(sym) or {}
    check('跨日 mm.pos 并入 positions', bool(ent), fs.get('positions'))
    check('标了 exit_now', ent.get('exit_now') is True and '做市' in str(ent.get('note')), ent)
    st = setup(mod, {sym: (100.40, 100.50)},
               held={sym: {'volume': 10, 'available': 10}}, hm=575)
    st['positions'] = {sym: ent}
    mod._exit_cycle(st)
    check('exit_now 开盘即卖（不等 10:30）',
          len(mod._SOLD) == 1 and mod._SOLD[0][0] == sym, mod._SOLD)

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