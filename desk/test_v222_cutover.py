# coding=utf-8
"""v22.2：01 迁移为第二个 02 v21.5 转债账户的回归测试。

覆盖：
  1) 克隆 main.py 的账户/TAG/命名空间路径全部独立，不覆盖 02 的状态与审计；
  2) 克隆的策略行为与源 02 一致（_sizing / _plan 同输入同输出）；
  3) live_accounts_cb2.py 模板字段正确（01 指向克隆、09:22 时刻表、ns=b）；
  4) 切换脚本：有持仓/状态未清 → 暂缓；空仓空状态 → 原子切换并备份；
  5) 旧 01 强制清仓开关存在、worker 会按清单注入 CB2_NS。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

ROOT = GM_HOME
CLONE = EMGM3_HOME + r'\projects\cb2_second_20261219\main.py'
SRC02 = EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'
HERE = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PASS = 0
FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def load_strategy(path, tag, logdir, ns=None):
    """把策略加载到隔离 gm 桩里（不执行交易主循环）。"""
    import test_v184_mm as base
    d = tempfile.mkdtemp(prefix='v222_%s_' % tag)
    os.makedirs(os.path.join(d, 'gm'), exist_ok=True)
    with open(os.path.join(d, 'gm', '__init__.py'), 'w', encoding='utf-8') as fh:
        fh.write('')
    with open(os.path.join(d, 'gm', 'api.py'), 'w', encoding='utf-8') as fh:
        fh.write(base.API_SRC)
    os.environ['CB2_LOG_DIR'] = logdir
    if ns is None:
        os.environ.pop('CB2_NS', None)
    else:
        os.environ['CB2_NS'] = ns
    sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location('v222_' + tag, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, d


def plan_pair(mod_a, mod_b):
    mod_a.ADAPT_CACHE = {}
    mod_b.ADAPT_CACHE = {}
    n1, w1, c1 = mod_a._sizing(1000000.0)
    n2, w2, c2 = mod_b._sizing(1000000.0)
    uni, quotes = {}, {}
    for i in range(1, 9):
        sym = 'SHSE.1100%02d' % i
        pre = 100.0
        o = pre * (1.0 - 0.02 - i * 0.001)
        uni[sym] = {'pre_close': pre, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'ret1': 0.0, 'price': o,
                    'vol20': 0.02, 'fac': [0.1, -0.2, 0.05]}
        quotes[sym] = {'price': o, 'pre_close': pre,
                       'bid0': o * 0.999, 'ask0': o * 1.001, 'open': o}
    p1 = mod_a._plan(uni, quotes, n1, w1)
    p2 = mod_b._plan(uni, quotes, n2, w2)
    return (n1, w1, c1), (n2, w2, c2), p1, p2, uni, quotes


print('【1】克隆 main.py 身份与命名空间')
check('克隆文件存在', os.path.isfile(CLONE), CLONE)
src_clone = io.open(CLONE, 'r', encoding='utf-8').read()
src_02 = io.open(SRC02, 'r', encoding='utf-8').read()
check('TAG=**ST-v21.5', "TAG = '**ST-v21.5'" in src_clone)
check('ACCOUNT_ID 指向 01 账户', "ACCOUNT_ID = '00000012-0000-4000-8000-000000000012'" in src_clone)
check('命名空间默认 b', "CB2_NS = os.environ.get('CB2_NS') or 'b'" in src_clone)
check('学习层读 01 独立 key', "evolution.load('01')" in src_clone and "evolution.load('01')" not in src_02)
check('02 源文件仍读 02 key', "evolution.load('02')" in src_02)
check('状态文件 cb2b', "cb2{}_v14_state.json" in src_clone)
check('审计文件带 _b 后缀', "cb_auction_audit{}.jsonl" in src_clone and "fmt.format(_NSFIX)" not in src_clone)
check('心跳/日志/网格/信号按命名空间隔离',
      all(k in src_clone for k in ("fast_beat_02{}", "cb2{}_v14.log",
                                   "mm_rounds{}.jsonl", "sr_signals{}.jsonl", "_NSFIX")))

print('\n【2】克隆与 02 策略行为一致')
root_a = tempfile.mkdtemp(prefix='v222_a_')
root_b = tempfile.mkdtemp(prefix='v222_b_')
logs_b = tempfile.mkdtemp(prefix='v222_logs_')
try:
    mod02, da = load_strategy(SRC02, '02', os.path.join(root_a, 'logs'), ns=None)
    modcl, db = load_strategy(CLONE, 'clone', logs_b, ns='b')
    check('02 日志路径未变', mod02.STATE_PATH.endswith('cb2_v14_state.json')
          and mod02.AUDIT_PATH.endswith('cb_auction_audit.jsonl'), mod02.STATE_PATH)
    check('克隆状态路径 cb2b_v14_state.json', modcl.STATE_PATH.endswith('cb2b_v14_state.json'), modcl.STATE_PATH)
    check('克隆日志路径 cb2b_v14.log', modcl.LOG_PATH.endswith('cb2b_v14.log'), modcl.LOG_PATH)
    check('克隆心跳 fast_beat_02b.txt', modcl.FAST_BEAT.endswith('fast_beat_02b.txt'), modcl.FAST_BEAT)
    check('克隆竞价审计 cb_auction_audit_b.jsonl',
          modcl.AUDIT_PATH.endswith('cb_auction_audit_b.jsonl'), modcl.AUDIT_PATH)
    check('克隆网格/信号带 _b', modcl.MM_BOOK.endswith('mm_rounds_b.jsonl')
          and modcl.SR_BOOK.endswith('sr_signals_b.jsonl'))
    check('共享日线缓存与停手开关',
          os.path.basename(modcl.CACHE_PATH) == os.path.basename(mod02.CACHE_PATH) == 'cb2_daily_v9.json'
          and os.path.basename(modcl.KILL_PATH) == os.path.basename(mod02.KILL_PATH) == 'cb_auction.off')
    check('克隆与 02 状态/日志/心跳/审计各不相同',
          len({modcl.STATE_PATH, mod02.STATE_PATH}) == 2
          and len({modcl.LOG_PATH, mod02.LOG_PATH}) == 2
          and len({modcl.FAST_BEAT, mod02.FAST_BEAT}) == 2
          and len({modcl.AUDIT_PATH, mod02.AUDIT_PATH}) == 2)
    check('克隆核心参数与 02 一致（除限价锚 A/B）',
          modcl.ORDERS == mod02.ORDERS == 5 and modcl.EXIT_HM == mod02.EXIT_HM
          and modcl.GAP_HI == mod02.GAP_HI and modcl.GAP_LO == mod02.GAP_LO
          and modcl.MAX_W_SINGLE == mod02.MAX_W_SINGLE
          and modcl.MAX_EXPOSURE == mod02.MAX_EXPOSURE)
    check('v22.6 限价 A/B：01 开、02 关', getattr(modcl, 'AUC_LIM_ANCHOR_OPEN', False) is True
          and getattr(modcl, 'AUC_LIM_OPEN_PREM', None) == 0.002
          and not getattr(mod02, 'AUC_LIM_ANCHOR_OPEN', False),
          (getattr(modcl, 'AUC_LIM_ANCHOR_OPEN', None), getattr(mod02, 'AUC_LIM_ANCHOR_OPEN', None)))
    sz1, sz2, p1, p2, uni, quotes = plan_pair(modcl, mod02)
    check('_sizing 与 02 完全一致', sz1 == sz2, (sz1, sz2))
    check('_plan 选券与权重一致（只差限价）',
          p1[0] == p2[0] and [(s, w) for s, _, w in p1[1]] == [(s, w) for s, _, w in p2[1]]
          and len(p1[1]) == len(p2[1]) == 5,
          ([x[0] for x in p1[1]], [x[0] for x in p2[1]]))
    ok_lim = True
    for (s, lim1, _), (_, lim2, _) in zip(p1[1], p2[1]):
        o = quotes[s]['open']
        want1 = modcl._floor_px(min(100.0, o * 1.002))
        want2 = mod02._floor_px(100.0)
        if abs(lim1 - want1) > 1e-9 or abs(lim2 - want2) > 1e-9:
            ok_lim = False
    check('01 限价=floor(min(昨收, 开盘×1.002))；02 仍=昨收',
          ok_lim, (p1[1][:2], [mod02._floor_px(100.0), 0]))
finally:
    for p in (da, db, logs_b, root_a, root_b):
        shutil.rmtree(p, ignore_errors=True)

print('\n【3】live_accounts 现役双策略配置')
la_new = os.path.join(ROOT, 'live_accounts_cb2.py')
la_live = os.path.join(ROOT, 'live_accounts.py')
ns = {'__file__': la_live, '__name__': 'probe_la'}
exec(compile(io.open(la_live, encoding='utf-8').read(), la_live, 'exec'), ns)  # noqa: S102
accs = {a['key']: a for a in ns['ACCOUNTS']}
a01 = accs['01']
check('01 指向 ETF 核心卫星工程', 'etf_core_sat_20261223' in a01['project'], a01['project'])
check('01 engine=etf_core', a01.get('engine') == 'etf_core', a01.get('engine'))
check('01 tag=**ST-v23.2', a01.get('tag') == '**ST-v23.2', a01.get('tag'))
check('01 状态/日志走 etf01', a01['state'].endswith('etf01_state.json')
      and a01['log'].endswith('starstarST.log'), (a01['state'], a01['log']))
check('01 快速心跳指向 fast_beat_01.txt',
      a01.get('fast_beat', '').endswith('fast_beat_01.txt'), a01.get('fast_beat'))
check('01 时刻表 09:35 起', tuple(a01['timetable'][0]) == (9, 35, 'algo'), a01['timetable'])
check('02 配置未变', accs['02'].get('tag') == '***ST-v20.8'
      and accs['02']['state'].endswith('cb2_v14_state.json'))
check('02 快速心跳保持 fast_beat_02.txt',
      accs['02'].get('fast_beat', '').endswith('fast_beat_02.txt'), accs['02'].get('fast_beat'))

print('\n【4】切换脚本 fail-closed / 原子切换')
spec = importlib.util.spec_from_file_location('cut_v222', os.path.join(ROOT, 'cutover_01_to_cb2.py'))
cut = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cut)
tmp = tempfile.mkdtemp(prefix='v222_cut_')
try:
    for k, v in {
        'LOGS': os.path.join(tmp, 'logs'),
        'LIVE': os.path.join(tmp, 'live_accounts.py'),
        'NEW_LIVE': os.path.join(tmp, 'live_accounts_cb2.py'),
        'BACKUP': os.path.join(tmp, 'live_accounts.py.bak_pre_cb2'),
        'DP_STATE': os.path.join(tmp, 'logs', 'dp_state_01.json'),
        'CB2B_STATE': os.path.join(tmp, 'logs', 'cb2b_v14_state.json'),
        'RESULT': os.path.join(tmp, 'logs', 'cutover_01_to_cb2_result.json'),
        'LOGFILE': os.path.join(tmp, 'logs', 'cutover_01_to_cb2.log'),
    }.items():
        setattr(cut, k, v)
    os.makedirs(cut.LOGS, exist_ok=True)
    # 切换已上线后，ROOT/live_accounts.py 本身已是新清单；构造切换前的旧清单
    # 夹具时去掉克隆工程路径，避免 _already_switched() 提前短路。
    old_live = io.open(os.path.join(ROOT, 'live_accounts.py'), encoding='utf-8').read().replace(
        'cb2_second_20261219', '00000002-0000-4000-8000-000000000002')
    new_live = io.open(la_new, encoding='utf-8').read()
    io.open(cut.LIVE, 'w', encoding='utf-8').write(old_live)
    io.open(cut.NEW_LIVE, 'w', encoding='utf-8').write(new_live)
    io.open(cut.DP_STATE, 'w', encoding='utf-8').write(json.dumps(
        {'positions': {}, 'pending': {}, 'pending_sell': {}, 'pending_meta': {}}))

    r = cut.run(broker_positions_fn=lambda: [{'symbol': 'SZSE.002432', 'volume': 100}])
    check('有持仓 → 暂缓且清单未动', (not r['ok']) and r['action'] == 'deferred'
          and io.open(cut.LIVE, encoding='utf-8').read() == old_live
          and not os.path.exists(cut.BACKUP), r)

    io.open(cut.DP_STATE, 'w', encoding='utf-8').write(json.dumps(
        {'positions': {'SZSE.002432': {'entry': 61.6}}, 'pending_sell': {}}))
    r = cut.run(broker_positions_fn=lambda: [])
    check('状态仍有持仓 → 暂缓', (not r['ok']) and r['action'] == 'deferred'
          and not os.path.exists(cut.CB2B_STATE), r)

    io.open(cut.DP_STATE, 'w', encoding='utf-8').write(json.dumps(
        {'positions': {}, 'pending': {}, 'pending_sell': {}, 'pending_meta': {}}))
    r = cut.run(broker_positions_fn=lambda: [], dry_run=True)
    check('空仓+空状态 → dry-run 不改清单', r['action'] == 'dry_run'
          and io.open(cut.LIVE, encoding='utf-8').read() == old_live, r)

    r = cut.run(broker_positions_fn=lambda: [])
    check('正式切换成功', r['ok'] and r['action'] == 'switched', r)
    check('旧清单已备份', os.path.isfile(cut.BACKUP)
          and io.open(cut.BACKUP, encoding='utf-8').read() == old_live)
    check('新清单已生效', io.open(cut.LIVE, encoding='utf-8').read() == new_live)
    st = json.load(io.open(cut.CB2B_STATE, encoding='utf-8'))
    check('cb2b 状态已初始化为空仓且落迁移日标记',
          not st.get('positions') and not st.get('trades')
          and st.get('date') == datetime.now().strftime('%Y-%m-%d')
          and st.get('algo') and st.get('risk') and st.get('algo_at'), st)
    r2 = cut.run(broker_positions_fn=lambda: [])
    check('重复执行幂等', r2['ok'] and r2['action'] == 'already_switched', r2)

    # 柜台接口异常必须 fail closed
    io.open(cut.LIVE, 'w', encoding='utf-8').write(old_live)
    os.remove(cut.CB2B_STATE)
    def boom():
        raise RuntimeError('gateway down')
    r3 = cut.run(broker_positions_fn=boom)
    check('柜台查询失败 → 拒绝切换', (not r3['ok']) and r3['action'] == 'broker_error'
          and io.open(cut.LIVE, encoding='utf-8').read() == old_live, r3)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\n【5】旧 01 清仓与 worker 注入')
flag = os.path.join(ROOT, 'logs', 'cutover_01.force_exit')
check('强制清仓标志在位', os.path.isfile(flag))
m01 = io.open(EMGM3_HOME + r'\projects\00000002-0000-4000-8000-000000000002\main.py',
              encoding='utf-8').read()
check('旧 01 默认 S4 关且 MAX_POS=0', "or '0').strip().lower()" in m01 and "MAX_POS = 0" in m01)
check('旧 01 _exit_prev 识别清仓标志', 'FORCE_EXIT_FLAG' in m01 and '迁移清仓' in m01)
wk = io.open(os.path.join(ROOT, 'worker.py'), encoding='utf-8').read()
check('worker 注入 CB2_NS', "os.environ['CB2_NS'] = str(ns)" in wk and "_account_field(name, 'ns')" in wk)

print('\n【6】runner 快速心跳路径与克隆命名空间对齐')
import runner as _runner
check('runner **ST -> fast_beat_01.txt',
      os.path.basename(_runner.fast_beat_path('**ST')) == 'fast_beat_01.txt',
      _runner.fast_beat_path('**ST'))
check('runner ***ST -> fast_beat_02.txt',
      os.path.basename(_runner.fast_beat_path('***ST')) == 'fast_beat_02.txt',
      _runner.fast_beat_path('***ST'))

print('\n合计 通过 %d 失败 %d' % (PASS, FAIL))
sys.exit(0 if FAIL == 0 else 1)