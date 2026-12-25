# coding=utf-8
"""v20.7 定盘后选券 —— _auction_phase 全流程回归（假时钟 + 假快照）。

模拟 12-16 实测到的快照行为：
  · 09:25:00 之前：open 还是昨日开盘价（246/246），price == 昨收（244/244）→ gap 恒不进闸门
  · 09:25:00 之后：open 变成今日集合竞价开盘价（= 回测里的 op），同时推给所有标的
断言：
  1) 进程 09:24:40 启动 → 09:24:56 抓基准 → 09:25:01 后第一位「变了」的帧就选券
  2) 用 open 算的 gap 选出 in-band 的两只，out-of-band 的高开券一只不买
  3) 每笔委托在 09:25:01 之后报出、限价 = floor(昨收×1.000)、数量 = 目标仓位折出的整手
  4) 09:30:30 撤单、state['auction']['done'] 落盘
  5) 09:25:01 之后才启动（重启）→ 直接认定盘价已落地，不等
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
    return [{'cl_ord_id': 'X'}]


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
    root = tempfile.mkdtemp(prefix='cb207_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    for p in (os.path.join(root, 'gm.py'),
              os.path.join(root, 'gm', '__init__.py'),
              os.path.join(root, 'gm', 'api.py')):
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(API_SRC if not p.endswith('__init__.py') else '')
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_v207', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


PC = 100.0
# 昨 open（占位）：故意和今日 open 不同，才能被「变了没」检测到
Y_OPEN = {'SHSE.110001': 101.20, 'SHSE.110002': 98.70, 'SHSE.110003': 100.50}
# 今日集合竞价 gap
GAP = {'SHSE.110001': -0.030, 'SHSE.110002': -0.010, 'SHSE.110003': +0.010}


def run_case(mod, start_sec):
    """跑一遍 _auction_phase，返回 (sent, logs, state, clk)。"""
    CLK = {'t': float(start_sec)}
    SENT = []
    LOGS = []
    AUDITS = []
    STATE = {'date': mod._today(), 'uni': {}, 'positions': {}, 'auction': {}}

    def snap(syms):
        out = {}
        for s in syms:
            if s not in GAP:
                continue
            if CLK['t'] < 9 * 3600 + 25 * 60:      # 09:25:00 前：open 还是昨日值
                o, px = Y_OPEN[s], PC
            else:                                   # 定盘后：open = 今日开盘价
                o = round(PC * (1.0 + GAP[s]), 3)
                px = o
            out[s] = {'price': px, 'open': o, 'pre_close': PC,
                      'quotes': [{'bid_p': o - 0.01, 'ask_p': o}]}
        return out

    def fake_sleep(sec):
        CLK['t'] += float(sec)

    def fake_order(**kw):
        SENT.append(dict(kw, _clk=CLK['t']))
        return [{'cl_ord_id': 'X'}]

    real_sleep = mod.time.sleep
    mod.time.sleep = fake_sleep
    saved = {}
    for k, v in (('_sec', lambda: CLK['t']),
                 ('_fast_beat', lambda *a, **k: None),
                 ('_log', lambda msg: LOGS.append(str(msg))),
                 ('_audit', lambda kind, row: AUDITS.append((kind, row))),
                 ('_save', lambda st: saved.update(st)),
                 ('_snapshot', snap),
                 ('_nav', lambda: 1000000.0),
                 ('_positions', lambda: {}),
                 ('_unfinished', lambda: []),
                 ('_cancel_ours', lambda syms: 0),
                 ('_fresh_state', lambda: STATE),
                 ('order_volume', fake_order)):
        saved.setdefault('_orig', {})[k] = getattr(mod, k)
        setattr(mod, k, v)
    mod._daily_cache = lambda force=False: {
        s: {'amt20': 5e7, 'range_prev': 0.02, 'pre_close': PC, 'mom5': 0.0, 'ret1': 0.0}
        for s in GAP}
    old_min = mod.OPEN_READY_MIN
    mod.OPEN_READY_MIN = 2
    try:
        mod._auction_phase()
    finally:
        mod.time.sleep = real_sleep
        for k, v in saved.get('_orig', {}).items():
            setattr(mod, k, v)
        mod.OPEN_READY_MIN = old_min
    return SENT, LOGS, STATE, CLK, AUDITS


def main():
    mod = load()
    print('\n【1】09:24:40 启动：09:24:56 抓基准 → 09:25:01 后定盘价一到就选券')
    sent, logs, state, clk, audits = run_case(mod, 9 * 3600 + 24 * 60 + 40)
    check('报出 2 笔（in-band 两只）', len(sent) == 2, len(sent))
    syms = sorted(s['symbol'] for s in sent)
    check('选中的是 open 低开的两只', syms == ['SHSE.110001', 'SHSE.110002'], syms)
    check('高开的那只没买', 'SHSE.110003' not in syms, syms)
    check('全部在 09:25:01 之后报出', all(s['_clk'] >= 9 * 3600 + 25 * 60 + 1 for s in sent),
          [s['_clk'] for s in sent])
    check('全部在 09:25:30 之前报出', all(s['_clk'] < 9 * 3600 + 25 * 60 + 30 for s in sent),
          [s['_clk'] for s in sent])
    check('限价 = floor(昨收×1.000)',
          all(abs(s['price'] - mod._floor_px(PC * (1 + mod.AUC_LIM_PREM))) < 1e-9 for s in sent),
          [s['price'] for s in sent])
    check('数量是 10 的整数倍且 >= 10 张',
          all(s['volume'] >= 10 and s['volume'] % 10 == 0 for s in sent),
          [s['volume'] for s in sent])
    check('方向是买', all(s['side'] == mod.OrderSide_Buy for s in sent))
    check('日志有「定盘快照」', any('v20.7 定盘快照' in l for l in logs), logs[:6])
    check('日志说 3/3 只变了', any('变化 3/3' in l for l in logs),
          [l for l in logs if '定盘' in l])
    check('竞价收尾 done=True', (state.get('auction') or {}).get('done') is True,
          state.get('auction'))
    check('clock 走到 09:30:40 之后才收尾', clk['t'] >= 9 * 3600 + 30 * 60 + 40, clk['t'])
    check('审计里有 quote 行 phase=auction',
          any(k == 'quote' and r.get('phase') == 'auction' for k, r in audits),
          len(audits))

    print('\n【2】09:25:01 之后才启动（盘中重启）：直接认定盘价已落地')
    sent2, logs2, state2, clk2, _ = run_case(mod, 9 * 3600 + 25 * 60 + 20)
    check('照样选出 2 只', len(sent2) == 2, len(sent2))
    check('日志说「启动晚于 09:25:01」', any('启动晚于 09:25:01' in l for l in logs2),
          logs2[:5])
    check('第一条报单就在启动后 2 秒内',
          sent2 and sent2[0]['_clk'] - (9 * 3600 + 25 * 60 + 20) < 2.5,
          sent2[0]['_clk'] - (9 * 3600 + 25 * 60 + 20) if sent2 else None)

    print('\n【3】09:25 之后快照一直不更新（open 永远昨日值）：09:26:40 判未落地 → 不空挂')
    # 把「定盘」行为关掉：snap 永远返回昨日 open
    CLK = {'t': 9 * 3600 + 24 * 60 + 56}
    real = mod._snapshot
    mod._snapshot = lambda syms: {s: {'price': PC, 'open': Y_OPEN[s], 'pre_close': PC,
                                      'quotes': [{'bid_p': 99.99, 'ask_p': 100.0}]}
                                  for s in syms if s in GAP}
    LOGS = []
    mod._log = lambda msg: LOGS.append(str(msg))
    mod._sec = lambda: CLK['t']
    mod._fast_beat = lambda *a, **k: None
    mod._nav = lambda: 1000000.0
    mod._daily_cache = lambda force=False: {
        s: {'amt20': 5e7, 'range_prev': 0.02, 'pre_close': PC, 'mom5': 0.0, 'ret1': 0.0}
        for s in GAP}
    mod._audit = lambda *a, **k: None
    mod._save = lambda st: None
    mod._fresh_state = lambda: {'date': mod._today(), 'uni': {}, 'positions': {}, 'auction': {}}
    mod._positions = lambda: {}
    real_sleep = mod.time.sleep
    mod.time.sleep = lambda s: CLK.__setitem__('t', CLK['t'] + float(s))
    mod.PLAN_B_AT = 9 * 3600 + 26 * 60 + 41   # 只为跑通流程：立刻到点
    try:
        mod._auction_phase()
    finally:
        mod.time.sleep = real_sleep
        mod._snapshot = real
    check('没落地时一笔都不报（切 Plan B / 到点退出）',
          not any('v14 挂单方式' in l and '共' in l and '共0只' not in l for l in LOGS),
          [l for l in LOGS if '挂单方式' in l][:3])
    check('日志说 open 变化 0/3', any('变化 0/3' in l for l in LOGS),
          [l for l in LOGS if '定盘' in l][:3])

    print('\n共 %d 项，失败 %d' % (13 + 3 + 2, len(FAIL)))
    if FAIL:
        print('FAILED: ' + ', '.join(FAIL))
        sys.exit(1)


if __name__ == '__main__':
    main()