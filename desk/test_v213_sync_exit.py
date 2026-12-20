# coding=utf-8
"""v21.3 出场对账（_sync 空仓清算 / 卖单等待不清标记 / _fresh_state 跨日补记）。

12-17 复盘：竞价 4 只（110084 / 113066 / 113652 / 123216）10:30 全部卖出，
trades 里只记了 113652 一笔；另外三笔被两处缺陷吃掉：
  ① _sync 的「卖单 90 秒未成交」一满 90 秒就 pop pending_sell，可那张卖单还挂在
     柜台上；随后成交、持仓消失时 _sync 认不出这是出场（mark 没有 submitted），不记账；
  ② 「柜台连续 N 次返回空持仓」分支直接 return —— 一轮里 _positions() 被调 3~4 次，
     n 从 1 直接跳到 >=3，持仓全卖光的那轮出场清算整段被跳过。
本测试锁死：
  1) 90 秒后委托仍在柜台 → 保留 pending_sell，只记一行「继续等待不重复挂」（5 分钟节流）
  2) 90 秒后柜台已无该委托 → 清旧标记待重挂（entries 保留）
  3) 确认空仓（n>=3）+ 持仓消失 + pending 已提交 → 按卖单限价记账并清账（12-17 三笔复现）
  4) 单次空读（n=1）→ 不记账、不动
  5) _fresh_state 换日：昨日持仓不在柜台但挂着卖单 → 按限价补记（日期写上一交易日）
  6) 出场记账的 _counter_sell_fill 传 cid：同券多笔卖单只认本轮那一笔
"""
from __future__ import print_function

import time

import test_v181_grid as base

mod = base.load()
FAIL = []
LOGS = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def setup(n_empty=0, positions=None, pending=None, grid_pos=None):
    mod._HELD = {}
    mod._POS_EMPTY.update({'n': n_empty, 'since': 0.0})
    mod._API_POS_FAIL = False
    mod._positions = lambda: dict(mod._HELD)
    mod._log = lambda *a, **k: LOGS.append(' '.join(str(x) for x in a))
    mod._hm = lambda: 10 * 60 + 35
    mod._nav = lambda: 1000000.0
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._today = lambda: '2026-12-19'
    mod._SELL_HOLD_LOG.clear()
    mod._EMPTY_LOG['ts'] = 0.0
    mod._ORD_CACHE['rows'] = None
    mod._ORD_CACHE['t'] = 0.0
    st = {'date': '2026-12-19', 'positions': dict(positions or {}),
          'pending_sell': dict(pending or {}),
          'grid': {'date': '2026-12-19', 'tries': {}, 'pos': dict(grid_pos or {}), 'n': 0},
          'trades': [], 'uni': {}, 'day_start_nav': 1000000.0, 'halt': False}
    return st


def ent(px=100.0, kind='auction'):
    return {'entry': px, 'kind': kind, 'stop': -0.06, 'peak': px, 'w': 0.225,
            'ts': time.time() - 5000}


def main():
    now = time.time()
    orig_open = mod._open_cids

    print('【1】卖单 90 秒未成交、委托仍在柜台 → 不清 pending_sell，记「继续等待不重复挂」')
    st = setup(n_empty=0, positions={'SHSE.110084': ent(117.883)},
               pending={'SHSE.110084': {'ts': now - 200, 'px': 119.364, 'reason': '10:30到点卖出',
                                        'submitted': True, 'vol': 1880, 'cid': 'S1'}})
    mod._HELD = {'SHSE.110084': {'volume': 1880, 'available': 0}}
    mod._open_cids = lambda sym: {'S1'}
    del LOGS[:]
    mod._sync(st)
    check('pending_sell 保留', 'SHSE.110084' in st['pending_sell'], st['pending_sell'])
    check('entries 保留', 'SHSE.110084' in st['positions'], st['positions'])
    check('不记 trades', not st['trades'], st['trades'])
    check('日志：继续等待不重复挂', any('继续等待不重复挂' in x for x in LOGS), LOGS)

    print('【1b】同一只券 5 分钟内不重复提示')
    del LOGS[:]
    mod._sync(st)
    check('没有第二条等待提示', not any('继续等待' in x for x in LOGS), LOGS)
    check('pending_sell 仍在', 'SHSE.110084' in st['pending_sell'], st['pending_sell'])

    print('【2】卖单 90 秒未成交、柜台已无该委托 → 清旧标记待重挂（entries 保留）')
    mod._open_cids = lambda sym: set()
    del LOGS[:]
    mod._sync(st)
    check('pending_sell 清掉', st['pending_sell'] == {}, st['pending_sell'])
    check('entries 保留等 _exit_cycle 重挂', 'SHSE.110084' in st['positions'], st['positions'])
    check('日志：清旧标记稍后重挂', any('稍后重挂' in x for x in LOGS), LOGS)
    check('不记 trades', not st['trades'], st['trades'])

    print('【3】12-17 复现：确认空仓 + 持仓消失 + pending 已提交 → 3 笔全记账')
    pend = {}
    for sym, cid in (('SHSE.110084', 'S1'), ('SHSE.113066', 'S2'), ('SZSE.123216', 'S3')):
        pend[sym] = {'ts': now - 260, 'px': {'SHSE.110084': 119.364, 'SHSE.113066': 126.719,
                                             'SZSE.123216': 104.641}[sym],
                     'reason': '10:30到点卖出', 'submitted': True, 'vol': 100, 'cid': cid}
    st = setup(n_empty=3,
               positions={'SHSE.110084': ent(117.883), 'SHSE.113066': ent(126.863),
                          'SZSE.123216': ent(104.596)},
               pending=pend)
    mod._HELD = {}
    mod._open_cids = lambda sym: set()
    del LOGS[:]
    mod._sync(st)
    tr = st['trades']
    check('记满 3 笔', len(tr) == 3, tr)
    by = {t['symbol']: t for t in tr}
    check('110084 ret = 119.364/117.883-1',
          'SHSE.110084' in by and abs(by['SHSE.110084']['ret'] - (119.364 / 117.883 - 1)) < 1e-9, by.get('SHSE.110084'))
    check('113066 ret = 126.719/126.863-1',
          'SHSE.113066' in by and abs(by['SHSE.113066']['ret'] - (126.719 / 126.863 - 1)) < 1e-9, by.get('SHSE.113066'))
    check('123216 ret = 104.641/104.596-1',
          'SZSE.123216' in by and abs(by['SZSE.123216']['ret'] - (104.641 / 104.596 - 1)) < 1e-9, by.get('SZSE.123216'))
    check('全部 module=auction', all(t['module'] == 'auction' for t in tr), tr)
    check('reason 带「按限价估算」', all('按限价估算' in t['reason'] for t in tr), [t['reason'] for t in tr])
    check('entries 清空', st['positions'] == {}, st['positions'])
    check('pending_sell 清空', st['pending_sell'] == {}, st['pending_sell'])
    check('有按卖单限价记账日志', any('按卖单限价' in x for x in LOGS), LOGS[-4:])

    print('【4】单次空读（n=1）→ 不记账、不动')
    st = setup(n_empty=1, positions={'SHSE.110084': ent(117.883)},
               pending={'SHSE.110084': {'ts': now - 300, 'px': 119.364, 'reason': '10:30到点卖出',
                                        'submitted': True, 'vol': 1880, 'cid': 'S1'}})
    mod._HELD = {}
    mod._sync(st)
    check('不记 trades', not st['trades'], st['trades'])
    check('entries 保留', 'SHSE.110084' in st['positions'], st['positions'])
    check('pending 保留', 'SHSE.110084' in st['pending_sell'], st['pending_sell'])

    print('【5】_fresh_state 换日：昨日持仓不在柜台但挂着卖单 → 按限价补记（日期写昨日）')
    setup(n_empty=0)
    old_state = {'date': '2026-12-17',
                 'positions': {'SHSE.110084': {'entry': 117.883, 'kind': 'auction'},
                               'SZSE.123216': {'entry': 104.596, 'kind': 'auction'},
                               'SZSE.127053': {'entry': 188.9752, 'kind': 'grid'}},
                 'pending_sell': {'SHSE.110084': {'ts': 1.0, 'px': 119.364,
                                                  'reason': '10:30到点卖出', 'submitted': True}},
                 'trades': [{'date': '2026-12-17', 'symbol': 'OLD'}]}
    orig_load = mod._load
    mod._load = lambda path=None: old_state
    mod._HELD = {}
    mod._POS_EMPTY.update({'n': 3, 'since': 0.0})
    mod._today = lambda: '2026-12-19'
    del LOGS[:]
    new_st = mod._fresh_state()
    mod._load = orig_load
    tr = new_st.get('trades') or []
    check('补记 1 笔（旧 1 + 新 1）', len(tr) == 2 and tr[-1].get('symbol') == 'SHSE.110084', tr)
    check('日期写上一交易日', len(tr) == 2 and tr[-1].get('date') == '2026-12-17', tr[-1:])
    check('exit = 卖单限价 119.364', len(tr) == 2 and abs(tr[-1].get('exit', 0) - 119.364) < 1e-9, tr[-1:])
    check('reason 带跨日补记', len(tr) == 2 and '跨日补记' in tr[-1].get('reason', ''), tr[-1:])
    check('新 state 持仓为空', new_st.get('positions') == {}, new_st.get('positions'))
    check('日志：跨日补记 + 丢弃遗留', any('跨日补记' in x for x in LOGS) and any('丢弃跨日遗留' in x for x in LOGS), LOGS)
    check('没卖单的券不进 trades', all(t.get('symbol') != 'SZSE.123216' and t.get('symbol') != 'SZSE.127053' for t in tr), tr)

    print('【5b】_fresh_state 换日：柜台接口失败/未确认空读 → 原样保留 entries，不补记不丢弃')
    setup(n_empty=1)
    mod._load = lambda path=None: old_state
    mod._HELD = {}
    mod._API_POS_FAIL = True
    del LOGS[:]
    new3 = mod._fresh_state()
    mod._load = orig_load
    mod._API_POS_FAIL = False
    check('entries 全保留', len(new3.get('positions') or {}) == 3, new3.get('positions'))
    check('不补记 trades', len(new3.get('trades') or []) == 1, new3.get('trades'))
    check('无补记/丢弃日志', not any(('跨日补记' in x or '丢弃跨日遗留' in x) for x in LOGS), LOGS)

    print('【6】出场记账的 _counter_sell_fill 传 cid：同券两笔卖单只认本轮')
    ROWS = [
        {'symbol': 'SHSE.110084', 'side': 2, 'filled_volume': 1000, 'filled_vwap': 105.0,
         'filled_commission': 10.0, 'cl_ord_id': 'S1'},
        {'symbol': 'SHSE.110084', 'side': 2, 'filled_volume': 880, 'filled_vwap': 110.0,
         'filled_commission': 9.0, 'cl_ord_id': 'S2'},
    ]
    st = setup(n_empty=3, positions={'SHSE.110084': ent(100.0)},
               pending={'SHSE.110084': {'ts': now - 100, 'px': 119.0, 'reason': '10:30到点卖出',
                                        'submitted': True, 'vol': 880, 'cid': 'S2'}})
    mod._HELD = {}
    mod._open_cids = lambda sym: set()
    mod._ORD_CACHE['rows'] = list(ROWS)
    mod._ORD_CACHE['t'] = 9e18
    mod._sync(st)
    tr = st['trades']
    check('按 cid S2 取到 exit=110.0 / 佣金 9.0',
          len(tr) == 1 and abs(tr[0]['exit'] - 110.0) < 1e-9 and abs(tr[0]['commission'] - 9.0) < 1e-6, tr)
    check('reason 带「柜台成交价」', len(tr) == 1 and '柜台成交价' in tr[0]['reason'], tr)
    mod._ORD_CACHE['rows'] = None
    mod._ORD_CACHE['t'] = 0.0
    mod._open_cids = orig_open

    print('')
    if FAIL:
        print('失败 %d 项：%s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())