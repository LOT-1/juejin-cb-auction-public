# coding=utf-8
"""v22.7 执行安全回归：收盘强平、跨日开盘即出、休眠补拉起、1001 原地重试。

覆盖 2026-12-22 的真实事故：
  1. 10:30 卖出的主策略进程被休眠/重启打断后，14:56 的 risk 只写标记不卖；
  2. 次日 _fresh_state 保留了旧持仓，却没有标 exit_now，会拖到 10:30 才卖；
  3. runner 重启后只认固定时刻表，10:02 醒来要等到 10:30；
  4. 1001 连撞 3 次后重启终端，但不安排重试，下一窗口前一直空转。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import io
import os
import sys
from datetime import datetime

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

    print('\n[1] 跨日 positions 遗留开盘即出')
    sym = 'SZSE.123237'
    today = mod._today()
    old = {'date': '2026-12-21', 'positions': {sym: {'kind': 'auction'}},
           'pending_sell': {}, 'trades': []}
    orig = (mod._load, mod._positions, mod._nav, mod._log)
    mod._load = lambda path=None: old
    mod._positions = lambda: {sym: {'volume': 170, 'available': 170, 'vwap': 129.3}}
    mod._nav = lambda: 923141.0
    mod._log = lambda *a, **k: None
    mod._API_POS_FAIL = False
    mod._POS_EMPTY.update({'n': 0, 'since': 0.0})
    try:
        fs = mod._fresh_state()
    finally:
        mod._load, mod._positions, mod._nav, mod._log = orig
    ent = (fs.get('positions') or {}).get(sym) or {}
    check('跨日 positions 保留并标 exit_now', ent.get('exit_now') is True, ent)
    check('缺失 entry 时用柜台 vwap 补成本', abs(float(ent.get('entry') or 0) - 129.3) < 1e-6, ent)
    check('跨日遗留生成 carry_over 标记', fs.get('carry_over') is True, fs.get('carry_over'))

    # 次日竞价必须停买，不能一边拿着旧仓一边再挂新单
    cs = {'date': today, 'positions': {sym: {'entry': 129.3, 'exit_now': True}},
          'auction': {}, 'carry_over': True}
    orig2 = (mod._fresh_state, mod._save, mod._log)
    mod._fresh_state = lambda: cs
    mod._save = lambda *a, **k: None
    mod._log = lambda *a, **k: None
    try:
        mod._auction_phase()
    finally:
        mod._fresh_state, mod._save, mod._log = orig2
    check('carry_over 日竞价跳过',
          (cs.get('auction') or {}).get('skipped') == 'carry_over'
          and (cs.get('auction') or {}).get('done') is True, cs.get('auction'))

    print('\n[2] _force_flatten 对孤儿持仓补登记并强平')
    held = {'SHSE.111024': {'volume': 1040, 'available': 1040, 'vwap': 161.5}}
    state = {'date': today, 'positions': {}, 'pending_sell': {}, 'trades': []}
    sold = []
    orig = (mod._positions, mod._snapshot, mod._book, mod._save, mod._sync,
            mod._open_cids, mod._cancel_all_open, mod._sell, mod._log)
    mod._positions = lambda: dict(held)
    mod._snapshot = lambda syms: {s: {'price': 155.0} for s in syms}
    mod._book = lambda q: (155.0, 155.1)
    mod._save = lambda *a, **k: None
    mod._sync = lambda st: None
    mod._open_cids = lambda s: set()
    mod._cancel_all_open = lambda: (1, 0)
    mod._log = lambda *a, **k: None

    def fake_sell(symbol, pos, reason, px, st, aggressive=False):
        sold.append((symbol, reason, round(px, 3), aggressive))
        held.pop(symbol, None)
        return True

    mod._sell = fake_sell
    try:
        remain = mod._force_flatten(state, max_seconds=2)
    finally:
        (mod._positions, mod._snapshot, mod._book, mod._save, mod._sync,
         mod._open_cids, mod._cancel_all_open, mod._sell, mod._log) = orig
    check('强平调用 _sell，且 aggressive=True',
          len(sold) == 1 and sold[0][0] == 'SHSE.111024' and sold[0][3] is True, sold)
    check('强平后剩余 0 只', len(remain) == 0, remain)
    ent = (state.get('positions') or {}).get('SHSE.111024') or {}
    check('孤儿持仓补登记为 risk_adopt',
          ent.get('kind') == 'risk_adopt' and ent.get('exit_now') is True, ent)

    print('\n[3] runner 会话中补拉起')
    import runner
    st_todo = {'date': '2026-12-22'}
    st_done = {'date': '2026-12-22', 'algo': True}
    t_open = datetime(2026, 12, 22, 10, 2)
    t_auction = datetime(2026, 12, 22, 9, 25)
    t_lunch = datetime(2026, 12, 22, 12, 0)
    t_late = datetime(2026, 12, 22, 14, 55)
    task = {'name': '**ST', 'state': ''}
    check('10:02 心跳过期且未完成 -> 补拉起', runner.catchup_due(t_open, task, st_todo))
    check('09:25 竞价窗口也补拉起', runner.catchup_due(t_auction, task, st_todo))
    check('algo 已完成 -> 不补拉', not runner.catchup_due(t_open, task, st_done))
    check('午休 -> 不补拉', not runner.catchup_due(t_lunch, task, st_todo))
    check('14:55 后交给 risk -> 不补拉', not runner.catchup_due(t_late, task, st_todo))

    print('\n[4] 静态接线与看板真相')
    rs = io.open(os.path.join(BASE, 'runner.py'), encoding='utf-8').read()
    check('runner 1001 重启终端后安排原地重试',
          '终端已重启，15秒后重试' in rs and 'restart_modes[name] = _exit_mode' in rs)
    check('runner 1001 重启后按原模式重试（含 risk）',
          'if in_session(now) and (_exit_mode == "risk" or not st.get("algo")):' in rs)
    check('runner 1001 失败期间有退避重试', '认证/连接失败 1001' in rs)
    sr = io.open(os.path.join(BASE, 'sim_report.py'), encoding='utf-8').read()
    check('sim_report 收盘后持仓>0 标红', '遗留持仓' in sr and '强平未完成' in sr)
    s2 = io.open(mod.__file__ if hasattr(mod, '__file__') else '', encoding='utf-8').read() \
        if getattr(mod, '__file__', '') else ''
    check('02 主策略具备 _force_flatten 与 risk_remaining',
          'def _force_flatten' in s2 and 'risk_remaining' in s2)
    clone = EMGM3_HOME + r'\projects\cb2_second_20261219\main.py'
    if os.path.exists(clone):
        s1 = io.open(clone, encoding='utf-8').read()
        check('01 克隆机已同步 v22.7', 'def _force_flatten' in s1 and 'risk_remaining' in s1)

    print('\n通过 %d，失败 %d' % (len(PASS), len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())