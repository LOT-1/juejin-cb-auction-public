# coding=utf-8
"""v21.6 执行安全回归：网格收盘线/陈旧行情/跨日账、双账户自检、收盘巡检标记。

这些用例覆盖 2026-12-20 深审发现的 5 个真实缺口，不依赖掘金终端：
  1. 14:40 后空仓网格绝不再开新仓；
  2. 网格入场跳过陈旧行情、跳过 pending_sell / mm.pos 在管券；
  3. 跨日 grid/mm 持仓与旧卖单不丢账（保留 pending、补记 trades）；
  4. _manage_exits 14:40 后仍调用 _grid_cycle 清理旧网格仓；
  5. risk 模式写 risk 标记（14:56 巡检，避开主策略互斥锁）；
  6. auction_check 按 live_accounts 动态覆盖 01 克隆机 + 02；
  7. runner/账户时刻表 risk=14:56，模板文案与参数一致。
"""
from __future__ import print_function

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import test_v181_grid as base

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def main():
    mod = base.load()
    mod._API_POS_FAIL = False
    mod._POS_EMPTY.update({'n': 0, 'since': 0.0})

    print('\n[1] 网格收盘线')
    st = base.setup(mod, {'SHSE.110001': 93.0}, hm=14 * 60 + 41)
    mod._grid_cycle(st)
    check('14:41 空仓不新开网格', len(mod._SENT) == 0, mod._SENT)
    check('网格 pos 保持空', not (st.get('grid') or {}).get('pos'), st.get('grid'))

    # 已有网格仓在 14:41 仍要强平（不能因为 grid_live=False 就跳过）
    hm = 14 * 60 + 41
    st = base.setup(mod, {'SHSE.110001': 101.0}, held={'SHSE.110001': {}}, hm=hm)
    st['grid']['pos']['SHSE.110001'] = {'t': hm - 2, 'px': 100.0, 'vol': 1000}
    mod._HELD = {'SHSE.110001': {'volume': 1000, 'available': 1000}}
    mod._grid_cycle(st)
    check('14:41 旧网格仓强平', len(mod._SOLD) == 1 and mod._SOLD[0][0] == 'SHSE.110001',
          mod._SOLD)

    print('\n[2] 网格陈旧行情与在管券排除')
    mod._HELD = {}
    st = base.setup(mod, {'SHSE.110001': 93.0}, hm=10 * 60)
    old_ts = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    mod._snapshot = lambda syms: {s: {'price': 93.0, 'created_at': old_ts} for s in syms}
    mod._grid_cycle(st)
    check('120 秒陈旧行情不挂单', len(mod._SENT) == 0, mod._SENT)

    st = base.setup(mod, {'SHSE.110001': 93.0}, hm=10 * 60)
    fresh_ts = datetime.now(timezone.utc).isoformat()
    mod._snapshot = lambda syms: {s: {'price': 93.0, 'created_at': fresh_ts} for s in syms}
    mod._grid_cycle(st)
    check('新鲜行情正常挂单', len(mod._SENT) == 1, len(mod._SENT))

    st = base.setup(mod, {'SHSE.110001': 93.0}, hm=10 * 60)
    st['pending_sell'] = {'SHSE.110001': {'submitted': True, 'px': 95.0}}
    mod._snapshot = lambda syms: {s: {'price': 93.0} for s in syms}
    mod._grid_cycle(st)
    check('pending_sell 在管券不碰', len(mod._SENT) == 0, mod._SENT)

    st = base.setup(mod, {'SHSE.110001': 93.0}, hm=10 * 60)
    st['mm'] = {'pos': {'SHSE.110001': {'px': 95.0, 'vol': 10}}}
    mod._grid_cycle(st)
    check('mm.pos 在管券不碰', len(mod._SENT) == 0, mod._SENT)

    print('\n[3] 跨日 grid/mm 账实保留')
    sym = 'SHSE.110001'
    today = mod._today()
    old_st = {
        'date': '2026-12-18', 'positions': {},
        'pending_sell': {sym: {'submitted': True, 'ts': 1.0, 'px': 101.0, 'reason': '网格 10分'}},
        'grid': {'date': '2026-12-18', 'tries': {}, 'n': 1,
                 'pos': {sym: {'t': 800, 'px': 100.0, 'vol': 1000, 'sent': 1}}},
        'trades': [],
    }
    orig_load, orig_pos, orig_nav, orig_log = mod._load, mod._positions, mod._nav, mod._log
    mod._load = lambda path=None: old_st
    mod._positions = lambda: {sym: {'volume': 1000, 'available': 1000, 'vwap': 100.2}}
    mod._nav = lambda: 1000000.0
    mod._log = lambda *a, **k: None
    mod._POS_EMPTY.update({'n': 0})
    mod._API_POS_FAIL = False
    try:
        fs = mod._fresh_state()
    finally:
        mod._load, mod._positions, mod._nav, mod._log = orig_load, orig_pos, orig_nav, orig_log
    ent = (fs.get('positions') or {}).get(sym) or {}
    check('跨日 grid 持仓并成 orphan', ent.get('exit_now') is True and ent.get('note') == '跨日网格库存', ent)
    check('跨日保留旧卖单标记', sym in (fs.get('pending_sell') or {}), fs.get('pending_sell'))

    # 跨日做市旧仓并入 positions 后，mm.pos 不得残留成第二套所有权
    sym_mm = 'SZSE.123001'
    old_mm = {'date': '2026-12-18', 'positions': {}, 'pending_sell': {}, 'trades': [],
              'mm': {'date': '2026-12-18', 'pos': {sym_mm: {'px': 99.0, 'vol': 1000}},
                     'buy': {}, 'sell': {}}}
    mod._load = lambda path=None: old_mm
    mod._positions = lambda: {sym_mm: {'volume': 1000, 'available': 1000, 'vwap': 100.0}}
    mod._nav = lambda: 1000000.0
    mod._log = lambda *a, **k: None
    mod._POS_EMPTY.update({'n': 0})
    mod._API_POS_FAIL = False
    try:
        fs_mm = mod._fresh_state()
    finally:
        mod._load, mod._positions, mod._nav, mod._log = orig_load, orig_pos, orig_nav, orig_log
    ent_mm = (fs_mm.get('positions') or {}).get(sym_mm) or {}
    check('跨日 mm 持仓并成 orphan',
          ent_mm.get('exit_now') is True and ent_mm.get('note') == '跨日做市库存', ent_mm)
    check('跨日 mm.pos 已清空，不双账', not ((fs_mm.get('mm') or {}).get('pos') or {}),
          fs_mm.get('mm'))

    mod._load = lambda path=None: old_st
    mod._positions = lambda: {}
    mod._nav = lambda: 1000000.0
    mod._log = lambda *a, **k: None
    mod._POS_EMPTY.update({'n': 3})
    mod._API_POS_FAIL = False
    try:
        fs2 = mod._fresh_state()
    finally:
        mod._load, mod._positions, mod._nav, mod._log = orig_load, orig_pos, orig_nav, orig_log
    trades = fs2.get('trades') or []
    check('跨日柜台无仓且旧卖单在案 -> 补记 trade',
          len(trades) == 1 and trades[0].get('module') == 'grid'
          and abs(trades[0].get('ret', 0) - 0.01) < 1e-9, trades)
    check('跨日已平网格仓不残留', sym not in (fs2.get('positions') or {}), fs2.get('positions'))

    # positions 里的旧仓仍在 + 旧 pending_sell -> 两者都保留
    old2 = {'date': '2026-12-18', 'positions': {sym: {'kind': 'auction', 'entry': 100.0, 'ts': 1.0}},
            'pending_sell': {sym: {'submitted': True, 'ts': 2.0, 'px': 101.0, 'reason': 'A段'}},
            'trades': []}
    mod._load = lambda path=None: old2
    mod._positions = lambda: {sym: {'volume': 1000, 'available': 1000, 'vwap': 100.0}}
    mod._nav = lambda: 1000000.0
    mod._log = lambda *a, **k: None
    mod._POS_EMPTY.update({'n': 0})
    mod._API_POS_FAIL = False
    try:
        fs3 = mod._fresh_state()
    finally:
        mod._load, mod._positions, mod._nav, mod._log = orig_load, orig_pos, orig_nav, orig_log
    check('跨日 positions 旧仓保留 pending_sell',
          sym in (fs3.get('positions') or {}) and sym in (fs3.get('pending_sell') or {}),
          (fs3.get('positions'), fs3.get('pending_sell')))

    print('\n[4] _manage_exits 14:40 后仍清网格旧仓')
    clock = {'hm': 14 * 60 + 41}
    st = {'date': today, 'positions': {}, 'pending_sell': {}, 'auction': {'done': True},
          'grid': {'date': today, 'tries': {}, 'n': 1,
                   'pos': {sym: {'t': 800, 'px': 100.0, 'vol': 1000}}},
          'day_start_nav': 1000000.0, 'halt': False, 'trades': []}
    called = {'n': 0}
    saved = {}
    patches = {
        '_hm': lambda: clock['hm'], '_in_session': lambda: True,
        '_fast_beat': lambda *a, **k: None, '_fresh_state': lambda: st,
        '_sync': lambda s: None, '_poll_fills': lambda s: None,
        '_exit_cycle': lambda s: None, '_positions': lambda: {},
        '_save': lambda s: saved.update(s), '_nav': lambda: 1000000.0,
        '_log': lambda *a, **k: None, '_grid_reconcile': lambda *a, **k: None,
    }
    orig = {k: getattr(mod, k) for k in patches}
    orig_loop, orig_grid, orig_mm, orig_sr = mod.LOOP_END, mod.GRID_ON, mod.MM_ON, mod.SR_ON
    for k, v in patches.items():
        setattr(mod, k, v)
    mod.LOOP_END = 14 * 60 + 55
    mod.GRID_ON, mod.MM_ON, mod.SR_ON = True, False, False

    def fake_grid(state):
        called['n'] += 1
        clock['hm'] = mod.LOOP_END + 1      # 一轮即退出主循环

    mod._grid_cycle = fake_grid
    try:
        mod._manage_exits()
    finally:
        for k, v in orig.items():
            setattr(mod, k, v)
        mod.LOOP_END, mod.GRID_ON, mod.MM_ON, mod.SR_ON = orig_loop, orig_grid, orig_mm, orig_sr
    check('14:41 主循环仍调用 _grid_cycle', called['n'] == 1, called['n'])

    print('\n[5] risk 模式写标记')
    old_env = os.environ.get('BF_MODE')
    os.environ['BF_MODE'] = 'risk'
    saved = {}
    orig_init = {}
    init_patches = {
        '_fast_beat': lambda *a, **k: None, '_trading_day': lambda: True,
        '_mutex': lambda *a, **k: 123, '_positions': lambda: {'X': {'volume': 10}},
        '_force_flatten': lambda s, max_seconds=150: {'X': {'volume': 10}},
        '_today': lambda: '2026-12-21',
        '_now': lambda: datetime(2026, 12, 21, 14, 56, 0),
        '_load': lambda path=None: {'date': '2026-12-21', 'trades': []},
        '_save': lambda s: saved.update(s), '_log': lambda *a, **k: None,
    }
    for k, v in init_patches.items():
        orig_init[k] = getattr(mod, k)
        setattr(mod, k, v)

    class _Stop(Exception):
        pass

    def _stop():
        raise _Stop()

    orig_stop = mod.stop
    mod.stop = _stop
    try:
        try:
            mod.init(None)
        except _Stop:
            pass
        check('risk 写入 risk/risk_at/risk_positions',
              saved.get('risk') is True and saved.get('risk_at') == '14:56:00'
              and saved.get('risk_positions') == 1, saved)

        saved = {}
        mod._load = lambda path=None: {'date': '2026-12-20', 'trades': []}
        try:
            mod.init(None)
        except _Stop:
            pass
        check('非当日状态不冒写 risk', 'risk' not in saved, saved)
    finally:
        mod.stop = orig_stop
        for k, v in orig_init.items():
            setattr(mod, k, v)
        if old_env is None:
            os.environ.pop('BF_MODE', None)
        else:
            os.environ['BF_MODE'] = old_env

    print('\n[6] auction_check 双账户动态')
    import auction_check as ac

    class _FakeLA(object):
        ACCOUNTS = [
            {'engine': 'cb2', 'key': '01', 'name': '**ST', 'ns': 'b'},
            {'engine': 'cb2', 'key': '02', 'name': '***ST'},
            {'engine': '01', 'key': 'x', 'name': 'old'},
        ]

    with mock.patch.dict(sys.modules, {'live_accounts': _FakeLA}):
        rows = ac.accounts()
    keys = [r['key'] for r in rows]
    check('动态覆盖 cb2 的 01/02 且跳过旧引擎', keys == ['01', '02'], keys)
    check('01 克隆审计路径按 ns=b 派生',
          rows[0]['audit'].endswith('cb_auction_audit_b.jsonl')
          and rows[0]['state'].endswith('cb2b_v14_state.json'), rows[0])
    check('02 审计路径保持默认',
          rows[1]['audit'].endswith('cb_auction_audit.jsonl')
          and rows[1]['state'].endswith('cb2_v14_state.json'), rows[1])

    tmp = tempfile.mkdtemp(prefix='ac216_')
    m1 = ac.once_per_day('2026-12-21', tmp, key='01')
    m2 = ac.once_per_day('2026-12-21', tmp, key='01')
    m3 = ac.once_per_day('2026-12-21', tmp, key='02')
    check('once_per_day 按账户隔离', m1 and not m2 and m3, (m1, m2, m3))

    print('\n[7] 时刻表与模板')
    import runner
    import live_accounts as la
    import live_accounts_cb2 as lc
    check('runner 默认 risk=14:56', tuple(runner.TIMETABLE[-1]) == (14, 56, 'risk'), runner.TIMETABLE)
    a02 = la.BY_NAME['***ST']
    check('现役 02 risk=14:56', tuple(a02['timetable'][-1]) == (14, 56, 'risk'), a02['timetable'])
    for nm in ('**ST', '***ST'):
        tt = lc.BY_NAME[nm]['timetable']
        check('切换模板 %s risk=14:56' % nm, tuple(tt[-1]) == (14, 56, 'risk'), tt)
    check('模板文案修正为限价=昨收',
          '挂限价=昨收买单' in a02.get('cycle', '') and '挂涨停价买单' not in a02.get('cycle', ''),
          a02.get('cycle'))
    check('模板 gap 上沿修正为 -0.2%',
          '−6.0%~−0.2%' in a02.get('strategy', '') and '−6.0%~−0.4%' not in a02.get('strategy', ''))

    print('\n共 %d 项，通过 %d，失败 %d' % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    if FAIL:
        print('未通过：', '; '.join(FAIL))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())