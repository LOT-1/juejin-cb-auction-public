# coding=utf-8
"""v21.1 网格账实对齐（_grid_reconcile / _grid_settle）单元测试。

12-18 的实盘漏洞（SZSE.127053 网格单）：
  旧 _grid_cycle 在 _sell() 报单成功那一刻就把 grid['pos'] 删掉 → 卖出成交后
  _sync 报「非本策略持仓，只读不处置」；网格平仓不进 trades；pending_sell 残留；
  空仓时 _sync 每 5 分钟刷一条「柜台连续 N 次返回空持仓」。
本测试锁死新口径：
  1) 卖单已发 + 持仓确认消失（空读≥3 次确认）→ 销账 + trades 多一笔 module=grid
  2) 空读未确认（n<3）→ 不销账
  3) 持仓还在 → 不销账
  4) 到期仍不在持仓且没发过卖单 → 判买单未成交：释放 g['n'] 与 tries
  5) 买单在途（未到期）不在持仓 → 不释放、不判未成交
  6) 本地无任何持仓时空读 → _sync 不再刷「空持仓」日志
"""
from __future__ import print_function

import test_v181_grid as base

mod = base.load()
FAIL = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


LOGS = []


def setup(hm=None, n_empty=0, grid_pos=None, positions=None, pending=None):
    hm = hm if hm is not None else 10 * 60 + 15
    mod._HELD = {}
    mod._POS_EMPTY.update({'n': n_empty, 'since': 0.0})
    mod._API_POS_FAIL = False
    mod._positions = lambda: dict(mod._HELD)
    mod._log = lambda *a, **k: LOGS.append(' '.join(str(x) for x in a))
    mod._hm = lambda: hm
    mod._nav = lambda: 1000000.0
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._today = lambda: '2026-12-19'
    st = {'date': '2026-12-19', 'positions': dict(positions or {}),
          'pending_sell': dict(pending or {}),
          'grid': {'date': '2026-12-19', 'tries': {}, 'pos': dict(grid_pos or {}), 'n': 0},
          'trades': [], 'uni': {}, 'day_start_nav': 1000000.0, 'halt': False}
    return st


def main():
    print('【1】卖单已发 + 持仓确认消失 → 销账 + 记 trades')
    del LOGS[:]
    e = {'t': 590, 'px': 100.0, 'vol': 1000, 'sent': 1,
         'reason': '网格 10分 +0.50%', 'exit_px': 100.5}
    st = setup(hm=601, n_empty=3, grid_pos={'SHSE.110001': e},
               pending={'SHSE.110001': {'ts': 1.0, 'px': 100.5, 'reason': '网格 10分 +0.50%',
                                        'submitted': True, 'vol': 1000}})
    mod._HELD = {}
    mod._sync(st)
    check('grid.pos 清空', st['grid']['pos'] == {}, st['grid']['pos'])
    check('pending_sell 清空', st['pending_sell'] == {}, st['pending_sell'])
    tr = st.get('trades') or []
    check('trades 多 1 笔', len(tr) == 1, tr)
    if tr:
        t = tr[0]
        check('module=grid', t.get('module') == 'grid', t)
        check('entry=100 exit=100.5', abs(t['entry'] - 100.0) < 1e-9 and abs(t['exit'] - 100.5) < 1e-9, t)
        check('ret=+0.5%', abs(t['ret'] - 0.005) < 1e-9, t)
        check('佣金按 0.1‰/边 = 20.05', abs(t.get('commission', 0) - 20.05) < 0.02, t)
    check('有记账日志', any('网格记账' in x for x in LOGS), LOGS[-3:])

    print('【2】空读未确认（n<3）→ 不销账')
    e = {'t': 590, 'px': 100.0, 'vol': 1000, 'sent': 1, 'exit_px': 100.5}
    st = setup(hm=601, n_empty=1, grid_pos={'SHSE.110001': dict(e)},
               pending={'SHSE.110001': {'ts': 1.0, 'px': 100.5, 'vol': 1000}})
    mod._sync(st)
    check('grid.pos 保留', 'SHSE.110001' in st['grid']['pos'], st['grid']['pos'])
    check('没记 trades', not st.get('trades'), st.get('trades'))

    print('【3】持仓还在 → 不销账')
    e = {'t': 590, 'px': 100.0, 'vol': 1000, 'sent': 1, 'exit_px': 100.5}
    st = setup(hm=601, n_empty=0, grid_pos={'SHSE.110001': dict(e)})
    mod._HELD = {'SHSE.110001': {'volume': 1000, 'available': 1000}}
    ok = mod._grid_reconcile(st, mod._HELD, True)
    check('reconcile 返回 False', ok is False, ok)
    check('仍在 grid.pos', 'SHSE.110001' in st['grid']['pos'], st['grid']['pos'])

    print('【4】到期仍不在持仓且没发过卖单 → 买单未成交，释放额度')
    st = setup(hm=601, n_empty=3,
               grid_pos={'SHSE.110001': {'t': 590, 'px': 93.0, 'vol': 1000}})
    st['grid']['n'] = 1
    st['grid']['tries'] = {'SHSE.110001': 1}
    mod._grid_reconcile(st, {}, True)
    check('grid.pos 清空', st['grid']['pos'] == {}, st['grid']['pos'])
    check('g.n -1 → 0', st['grid']['n'] == 0, st['grid']['n'])
    check('tries 返还 → 0', st['grid']['tries']['SHSE.110001'] == 0, st['grid']['tries'])
    check('不记 trades', not st.get('trades'), st.get('trades'))

    print('【5】买单在途（未到期）不在持仓 → 不动')
    st = setup(hm=601, n_empty=3,
               grid_pos={'SHSE.110001': {'t': 598, 'px': 93.0, 'vol': 1000}})
    st['grid']['n'] = 1
    st['grid']['tries'] = {'SHSE.110001': 1}
    mod._grid_reconcile(st, {}, True)
    check('在途买单仍保留', 'SHSE.110001' in st['grid']['pos'], st['grid']['pos'])
    check('额度不动', st['grid']['n'] == 1, st['grid']['n'])

    print('【6】本地无持仓时空读 → 不刷「空持仓」日志')
    del LOGS[:]
    st = setup(hm=601, n_empty=5)
    mod._sync(st)
    check('没有空持仓刷屏', not any('空持仓' in x for x in LOGS), LOGS)
    check('没有异常日志', not any('异常' in x for x in LOGS), LOGS)

    print('【7】v21.2：到期但柜台还挂着买单 → 先撤单再释放额度')
    orig_open_cids, orig_cancel_sell = mod._open_cids, mod._cancel_sell
    st = setup(hm=601, n_empty=3,
               grid_pos={'SHSE.110001': {'t': 590, 'px': 93.0, 'vol': 1000}})
    st['grid']['n'] = 1
    st['grid']['tries'] = {'SHSE.110001': 1}
    calls = []

    def _cancel_ok(sym):
        calls.append(('cancel', sym))
        mod._open_cids = lambda s: set()
        return True

    mod._open_cids = lambda sym: {'C1'}
    mod._cancel_sell = _cancel_ok
    mod._HELD = {}
    mod._grid_reconcile(st, {}, True)
    check('先撤了单', calls == [('cancel', 'SHSE.110001')], calls)
    check('撤干净后释放额度', st['grid']['pos'] == {} and st['grid']['n'] == 0 and
          st['grid']['tries']['SHSE.110001'] == 0, st['grid'])

    print('【8】v21.2：撤单没确认 → 不释放、不记 trades')
    st = setup(hm=601, n_empty=3,
               grid_pos={'SHSE.110001': {'t': 590, 'px': 93.0, 'vol': 1000}})
    st['grid']['n'] = 1
    mod._open_cids = lambda sym: {'C1'}
    mod._cancel_sell = lambda sym: False
    mod._grid_reconcile(st, {}, True)
    check('仍留在 grid.pos', 'SHSE.110001' in st['grid']['pos'], st['grid']['pos'])
    check('额度不动', st['grid']['n'] == 1, st['grid']['n'])

    print('【9】v21.2：撤单后回读发现已成交 → 不释放、留给下一轮按持仓处理')
    st = setup(hm=601, n_empty=3,
               grid_pos={'SHSE.110001': {'t': 590, 'px': 93.0, 'vol': 1000}})
    st['grid']['n'] = 1

    def _cancel_then_hold(sym):
        mod._HELD = {'SHSE.110001': {'volume': 1000, 'available': 1000}}
        mod._open_cids = lambda s: set()
        return True

    mod._open_cids = lambda sym: {'C1'}
    mod._cancel_sell = _cancel_then_hold
    mod._HELD = {}
    mod._grid_reconcile(st, {}, True)
    check('保留在 grid.pos', 'SHSE.110001' in st['grid']['pos'], st['grid']['pos'])
    check('不释放额度', st['grid']['n'] == 1, st['grid']['n'])
    check('不记 trades', not st.get('trades'), st.get('trades'))
    mod._open_cids, mod._cancel_sell = orig_open_cids, orig_cancel_sell
    mod._HELD = {}

    print('【10】v21.2：按委托号取柜台成交价，同券两轮不混价')
    ROWS = [
        {'symbol': 'SHSE.110001', 'side': 1, 'filled_volume': 1000, 'filled_vwap': 100.0,
         'filled_commission': 10.0, 'cl_ord_id': 'B1'},
        {'symbol': 'SHSE.110001', 'side': 1, 'filled_volume': 1000, 'filled_vwap': 90.0,
         'filled_commission': 9.0, 'cl_ord_id': 'B2'},
        {'symbol': 'SHSE.110001', 'side': 2, 'filled_volume': 1000, 'filled_vwap': 101.0,
         'filled_commission': 10.1, 'cl_ord_id': 'S2'},
    ]
    mod._ORD_CACHE['rows'] = list(ROWS)
    mod._ORD_CACHE['t'] = 9e18
    px, fee = mod._counter_buy_fill('SHSE.110001', 'B2')
    check('买单按 cid 取到第二轮 90.0 / 9.0', abs(px - 90.0) < 1e-9 and abs(fee - 9.0) < 1e-9, (px, fee))
    px, fee = mod._counter_sell_fill('SHSE.110001', 'S2')
    check('卖单按 cid 取到 101.0 / 10.1', abs(px - 101.0) < 1e-9 and abs(fee - 10.1) < 1e-9, (px, fee))
    px, fee = mod._counter_buy_fill('SHSE.110001')
    check('不给 cid 仍按全券汇总 95.0 / 19.0', abs(px - 95.0) < 1e-9 and abs(fee - 19.0) < 1e-9, (px, fee))
    px, fee = mod._counter_buy_fill('SHSE.110001', 'NOPE')
    check('cid 匹配不到回退全券口径', abs(px - 95.0) < 1e-9, (px, fee))

    print('【10b】v21.2：_grid_settle 按 cid 记账')
    e = {'t': 590, 'px': 100.0, 'vol': 1000, 'sent': 1, 'exit_px': 101.0,
         'cid': 'B1', 'reason': '网格 10分 +1.00%'}
    st = setup(hm=601, n_empty=3, grid_pos={'SHSE.110001': e},
               pending={'SHSE.110001': {'ts': 1.0, 'px': 101.0, 'vol': 1000, 'cid': 'S2'}})
    mod._ORD_CACHE['rows'] = list(ROWS)
    mod._ORD_CACHE['t'] = 9e18
    mod._HELD = {}
    mod._sync(st)
    tr = st.get('trades') or []
    check('按 cid 取价：买 100 卖 101 佣金 20.1',
          len(tr) == 1 and abs(tr[0]['entry'] - 100.0) < 1e-9 and abs(tr[0]['exit'] - 101.0) < 1e-9
          and abs(tr[0]['commission'] - 20.1) < 1e-6, tr)
    mod._ORD_CACHE['rows'] = None
    mod._ORD_CACHE['t'] = 0.0

    print('【11】v21.2：入场跳过其它模块在管的券')
    st = base.setup(mod, {'SHSE.110001': 93.0})
    st['positions'] = {'SHSE.110001': {'entry': 100.0, 'kind': 'auction'}}
    mod._grid_cycle(st)
    check('A段在管的券网格不接', len(mod._SENT) == 0, mod._SENT)
    st = base.setup(mod, {'SHSE.110001': 93.0})
    mod._grid_cycle(st)
    check('空持仓时照常触发', len(mod._SENT) == 1, mod._SENT)

    print('')
    if FAIL:
        print('失败 %d 项：%s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())
