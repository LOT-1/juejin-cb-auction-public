# coding=utf-8
"""2026-12-10 第二轮全面检查的回归测试。

这一轮改的是接口层和缓存层，不是策略逻辑：
1. 缓存有效性按"数据日 == 上一交易日"判断，收盘后重建的那份第二天能直接命中。
2. 未结委托两条接口合并去重——只问做市接口会把普通限价单漏掉，撤单变成假成功。
3. 做市委托没有 side 字段，按买卖报量判断方向。
4. 换日保留仍在柜台的持仓，卖不掉的隔夜仓不会变成"非本策略持仓"。
"""
import importlib.util
import sys

import _testenv  # noqa: F401  必须早于 main.py 加载，否则日志写进生产目录

BASE = r'C:\Users\user\掘金'
P02 = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
P01 = r'C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py'
sys.path.insert(0, BASE)

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('{} {}{}'.format('PASS' if cond else 'FAIL', name, '' if not detail else ' | ' + str(detail)))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_prev_trading_day(m):
    from datetime import date
    # 2026-12-14 是周一，上一交易日应为 12-11 周五
    d = m._prev_trading_day(date(2026, 12, 14))
    check('交易日：周一的上一交易日是周五', str(d) == '2026-12-11', d)
    d2 = m._prev_trading_day(date(2026, 12, 10))
    check('交易日：正常日退回前一天', str(d2) == '2026-12-09', d2)


def test_side_of(m):
    check('方向：显式 side=2 为卖', m._side_of({'side': 2}) == 2)
    check('方向：显式 side=1 为买', m._side_of({'side': 1}) == 1)
    check('方向：做市委托只有卖量判为卖',
          m._side_of({'buy_volume': 0, 'sell_volume': 100}) == 2)
    check('方向：做市委托只有买量判为买',
          m._side_of({'buy_volume': 100, 'sell_volume': 0}) == 1)


def test_unfinished_dedupe(m):
    a = {'cl_ord_id': 'a', 'symbol': 'SHSE.110001', 'account_id': m.ACCOUNT_ID}
    b = {'cl_ord_id': 'b', 'symbol': 'SHSE.110002', 'account_id': m.ACCOUNT_ID}
    c = {'cl_ord_id': 'c', 'symbol': 'SHSE.110003', 'account_id': 'other'}
    m.get_unfinished_orders_mm = lambda account_id='': [a]
    m.get_unfinished_orders = lambda: [a, b, c]
    rows = m._unfinished()
    ids = sorted(str(r.get('cl_ord_id')) for r in rows)
    check('委托：两条接口合并', ids == ['a', 'b'], ids)
    check('委托：按 cl_ord_id 去重', len(rows) == 2, len(rows))
    check('委托：过滤别的账户', all(r.get('account_id') == m.ACCOUNT_ID for r in rows))


def test_cancel_only_buys(m):
    calls = {'n': 0}
    m._unfinished = lambda: [
        {'cl_ord_id': 's1', 'symbol': 'SHSE.110001', 'side': 2},
        {'cl_ord_id': 'b1', 'symbol': 'SHSE.110001', 'side': 1},
    ]
    m.order_cancel = lambda targets: calls.__setitem__('n', len(targets))
    left = m._cancel_ours({'SHSE.110001'})
    check('撤单：只撤买单', calls['n'] == 1, calls['n'])
    check('撤单：撤完回查剩余数', left == 1, left)


def test_fresh_state_carry(m):
    m._load = lambda path=None: {
        'date': '2026-12-09',
        'positions': {'SHSE.110001': {'entry': 100.0, 'kind': 'auction'},
                      'SHSE.110002': {'entry': 101.0, 'kind': 'auction'}},
        'trades': [{'symbol': 'x'}],
    }
    m._positions = lambda: {'SHSE.110001': {'symbol': 'SHSE.110001'}}
    m._nav = lambda: 1000000.0
    st = m._fresh_state()
    check('换日：仍在柜台的持仓保留', 'SHSE.110001' in st['positions'], st['positions'].keys())
    check('换日：已不在柜台的持仓丢弃', 'SHSE.110002' not in st['positions'])
    check('换日：交易记录延续', len(st.get('trades') or []) == 1)


def test_cache_hit(m):
    from datetime import date
    want = str(m._prev_trading_day(date.today()))
    m._load = lambda path=None: {'version': 14, 'data_date': want,
                                 'rows': {'SHSE.110001': {'pre_close': 100.0}}}
    m.history_n = lambda **kw: (_ for _ in ()).throw(AssertionError('不该重拉'))
    rows = m._daily_cache()
    check('缓存：数据日命中就不重拉', 'SHSE.110001' in rows, list(rows.keys()))


def test_lot_volume(m):
    check('张数：100万×10% 按 119.5 算 830 张',
          m._lot_volume(1000000, 0.10, 119.5) == 830, m._lot_volume(1000000, 0.10, 119.5))
    check('张数：5万×10% 按 120 算 40 张',
          m._lot_volume(50000, 0.10, 120.0) == 40, m._lot_volume(50000, 0.10, 120.0))
    check('张数：不足一手归零', m._lot_volume(500, 0.10, 120.0) == 0)


def test_sell_uses_volume(m):
    got = {}
    m._has_open_sell = lambda s: False
    m._snapshot = lambda syms: {}
    m._book = lambda q: (0, 0)
    m.order_volume = lambda **kw: got.update(kw) or []
    m._save = lambda st: None
    state = {'pending_sell': {}}
    ok = m._sell('SHSE.110001', {'available': 833}, '10:30到点卖出', 100.0, state)
    check('卖出：调用成功', ok is True)
    check('卖出：按 available 取整到 10 张', got.get('volume') == 830, got.get('volume'))
    check('卖出：方向为卖且平仓',
          got.get('side') == m.OrderSide_Sell and got.get('position_effect') == m.PositionEffect_Close,
          (got.get('side'), got.get('position_effect')))
    check('卖出：限价向下取整到 0.001', abs(float(got.get('price') or 0) - 99.5) < 1e-9, got.get('price'))


def test_sizing(m):
    n, w, cap = m._sizing(1000000)
    # v17.2：满仓口径返回的是"最大挂单只数" MAX_NAMES（核心 4 + 卫星 6），
    # 不再是核心只数 MAX_ORDERS
    check('仓位：100 万可挂 %d 只（核心 %d + 卫星 %d）×%.2f'
          % (m.MAX_NAMES, m.MAX_ORDERS, m.MAX_SAT, m.WEIGHT),
          (n, round(w, 2)) == (m.MAX_NAMES, m.WEIGHT), (n, w))
    n2, w2, cap2 = m._sizing(50000)
    check('仓位：5 万收成 3 只×20%', (n2, round(w2, 2)) == (3, 0.20), (n2, w2))
    check('仓位：大账户敞口上限 90%、小账户 60%',
          abs(cap - m.MAX_EXPOSURE) < 1e-9 and abs(cap2 - 0.60) < 1e-9, (cap, cap2))
    mode, plan, _ = m._plan({'SHSE.110001': {'pre_close': 100.0, 'amt20': 3e7}},
                            {'SHSE.110001': {'price': 99.0}}, 2, 0.20)
    check('仓位：小账户仍按 20% 下单', abs(plan[0][2] - 0.20) < 1e-9, plan[0][2])


def test_01_sell_marks_submitted(m):
    m._best_bid = lambda sym, pos: 10.0
    m.order_target_percent = lambda **kw: []
    m._save = lambda **kw: None
    state = {'pending_sell': {}}
    ok = m._sell('SZSE.000001', {'available': 1000}, '隔日兑现', 10.0, state)
    mark = (state.get('pending_sell') or {}).get('SZSE.000001') or {}
    check('01卖出：标记已报', ok and mark.get('submitted') is True, mark)
    check('01卖出：记下参考价', abs(float(mark.get('px') or 0) - 10.0) < 1e-9, mark.get('px'))


def main():
    m = load(P02, 'main_02_audit')
    test_prev_trading_day(m)
    test_side_of(m)
    test_unfinished_dedupe(m)
    test_cancel_only_buys(m)
    test_fresh_state_carry(m)
    test_cache_hit(m)
    test_lot_volume(m)
    test_sell_uses_volume(m)
    test_sizing(m)
    test_01_sell_marks_submitted(load(P01, 'main_01_audit'))
    print('\n合计 通过 {} 失败 {}'.format(len(PASS), len(FAIL)))
    if FAIL:
        print('失败项：', FAIL)
        sys.exit(1)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
