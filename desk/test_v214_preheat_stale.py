# coding=utf-8
"""v21.4 早盘数据时序：陈旧日线守卫（_daily_cache）+ 网格空池静默 + 预热接线。

12-18 事故的另一种形态：data_cb2 停在 12-17、12-21 早盘数据源还没发布 12-18，
_daily_cache 重拉出来的 rows 的 pre_close 是 12-17 收盘，拿它算 12-21 的跳空
会把周五的涨跌当成今天的跳空 → 选出来的全是错券。本测试锁死：
  1) 数据日 < 上一交易日 → 返回空、不写缓存、记冷却、打一行 v21.4 日志
  2) 冷却期内不再调 cb_universe / history_n（不再每 15 秒重拉 340 只）
  3) 冷却过期 + 数据到位（data_date == 上一交易日）→ 自动重建、写缓存、清冷却
  4) 缓存有效时直接命中，不重建
  5) force=True 绕过冷却（cb_cache_job / cb_preheat 用）
  6) 数据日 = 今天（盘后）不算滞后
  7) 网格：state['uni'] 空 + 日线滞后 → 不下单、不落盘空池、不刷"网格自建池子 0 只"
  8) 网格：数据到位后下一轮自动建池并恢复下单
  9) 网格：池空但网格已有持仓 → 不提前 return，到点照常卖
 10) 接线：runner DAILY_JOBS 有 09:08 cb_preheat（preopen→cb_preheat→preflight）；
     cb_preheat.py 具备 刷新→重建→校验 三段
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import datetime
import os
import re
import sys
import time

import test_v181_grid as base

mod = base.load()
FAIL = []
LOGS = []

ROOT = GM_HOME


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def _frame(last_date, n=30, base_px=100.0):
    import pandas as pd
    d0 = datetime.datetime.strptime(last_date, '%Y-%m-%d').date()
    rows = []
    for i in range(n):
        e = d0 - datetime.timedelta(days=n - 1 - i)
        px = base_px + i * 0.1
        rows.append({'open': px, 'close': px, 'high': px + 1.0, 'low': px - 1.0,
                     'volume': 1000.0, 'amount': 5e7, 'eob': str(e)})
    return pd.DataFrame(rows)


CALLS = {'uni': 0, 'hist': 0, 'last': '2026-12-17'}


def setup_daily():
    mod._DAILY_STALE.update({'ts': 0.0, 'log': 0.0, 'dd': ''})
    CALLS.update({'uni': 0, 'hist': 0, 'last': '2026-12-17'})
    try:
        os.remove(mod.CACHE_PATH)
    except Exception:
        pass

    if ROOT not in sys.path:
        sys.path.append(ROOT)          # live_feed.py 在 C:\Users\user\掘金
    import live_feed

    def fake_uni(n):
        CALLS['uni'] += 1
        return ['SHSE.110001', 'SHSE.110002']

    def fake_hist(symbol, frequency='1d', count=30, fields=None, df=True, **kw):
        CALLS['hist'] += 1
        return _frame(CALLS['last'])

    live_feed.cb_universe = fake_uni
    mod.history_n = fake_hist
    mod._prev_trading_day = lambda day: datetime.date(2026, 12, 18)   # want = 2026-12-18
    mod._today = lambda: '2026-12-21'
    mod._sec = lambda: 9 * 3600 + 30 * 60
    mod._now = lambda: datetime.datetime(2026, 12, 21, 9, 8, 0)
    mod._log = lambda msg: LOGS.append(str(msg))
    del LOGS[:]


def main():
    print('【0】常量')
    check('DAILY_RETRY_SEC = 240', mod.DAILY_RETRY_SEC == 240, mod.DAILY_RETRY_SEC)
    check('_DAILY_STALE 结构', set(mod._DAILY_STALE.keys()) >= {'ts', 'log', 'dd'}, mod._DAILY_STALE)

    print('\n【0b】_snapshot([]) 短路：不发请求、返回空（不再被 cb_universe 默认 120 只顶包）')
    if ROOT not in sys.path:
        sys.path.append(ROOT)
    import live_feed as _lf
    _snap_calls = []
    _orig_cb_snap = _lf.cb_snapshot
    _lf.cb_snapshot = lambda syms=None: _snap_calls.append(syms) or {'X.1': {'price': 1.0}}
    r0 = mod._snapshot([])
    check('空列表返回 {}', r0 == {}, r0)
    check('空列表未调 cb_snapshot', _snap_calls == [], _snap_calls)
    r1 = mod._snapshot(['SHSE.110001'])
    check('非空照常调用', _snap_calls == [['SHSE.110001']] and r1 == {'X.1': {'price': 1.0}}, (_snap_calls, r1))
    _lf.cb_snapshot = _orig_cb_snap

    print('\n【1】数据日 12-17 < 上一交易日 12-18 → 返回空、不写缓存、记冷却')
    setup_daily()
    rows = mod._daily_cache()
    check('返回空', rows == {}, rows)
    check('未写缓存', not os.path.exists(mod.CACHE_PATH), mod.CACHE_PATH)
    check('记冷却 dd=12-17', mod._DAILY_STALE['dd'] == '2026-12-17', mod._DAILY_STALE)
    check('冷却 ts>0', mod._DAILY_STALE['ts'] > 0, mod._DAILY_STALE)
    check('重建调了 2 只 history', CALLS['hist'] == 2, CALLS)
    check('日志：v21.4 日线数据滞后', any('v21.4 日线数据滞后' in x for x in LOGS), LOGS)
    check('没有"日线指标完成"日志', not any('日线指标完成' in x for x in LOGS), LOGS)

    print('\n【2】冷却期内不再重拉')
    del LOGS[:]
    CALLS.update({'uni': 0, 'hist': 0})
    rows = mod._daily_cache()
    check('冷却返回空', rows == {}, rows)
    check('未调 cb_universe', CALLS['uni'] == 0, CALLS)
    check('未拉 history', CALLS['hist'] == 0, CALLS)
    check('冷却期不刷日志', not LOGS, LOGS)

    print('\n【3】冷却过期 + 数据到位 → 自动重建恢复')
    mod._DAILY_STALE['ts'] = time.time() - mod.DAILY_RETRY_SEC - 1
    CALLS.update({'uni': 0, 'hist': 0, 'last': '2026-12-18'})
    del LOGS[:]
    rows = mod._daily_cache()
    check('返回 2 只', len(rows) == 2, list(rows.keys()))
    cache = mod._load(mod.CACHE_PATH)
    check('缓存 data_date=2026-12-18', cache.get('data_date') == '2026-12-18', cache.get('data_date'))
    check('缓存 version=16（v21.5 起）', int(cache.get('version') or 0) == 16, cache.get('version'))
    check('冷却清零', mod._DAILY_STALE['ts'] == 0.0, mod._DAILY_STALE)
    check('pre_close = 最后一根收盘 102.9',
          abs(rows['SHSE.110001']['pre_close'] - 102.9) < 1e-9, rows['SHSE.110001'])
    check('日志：日线指标完成', any('日线指标完成' in x for x in LOGS), LOGS)

    print('\n【4】缓存有效 → 直接命中不重建')
    CALLS.update({'uni': 0, 'hist': 0})
    rows = mod._daily_cache()
    check('命中 2 只', len(rows) == 2, len(rows))
    check('未重建', CALLS['uni'] == 0 and CALLS['hist'] == 0, CALLS)

    print('\n【5】force=True 绕过冷却')
    mod._DAILY_STALE['ts'] = time.time()
    CALLS.update({'uni': 0, 'hist': 0, 'last': '2026-12-18'})
    rows = mod._daily_cache(force=True)
    check('force 仍重建', CALLS['hist'] == 2 and len(rows) == 2, CALLS)
    check('force 成功后冷却清零', mod._DAILY_STALE['ts'] == 0.0, mod._DAILY_STALE)

    print('\n【6】数据日=今天（盘后）不算滞后')
    mod._sec = lambda: 15 * 3600 + 600
    mod._DAILY_STALE.update({'ts': 0.0, 'log': 0.0, 'dd': ''})
    CALLS.update({'uni': 0, 'hist': 0, 'last': '2026-12-21'})
    del LOGS[:]
    rows = mod._daily_cache(force=True)
    check('今天 bar 不算滞后', len(rows) == 2, len(rows))
    cache = mod._load(mod.CACHE_PATH)
    check('缓存 data_date=2026-12-21', cache.get('data_date') == '2026-12-21', cache.get('data_date'))
    check('无滞后日志', not any('数据滞后' in x for x in LOGS), LOGS)

    # ---------- 网格（复用 test_v181_grid 的 setup）----------
    orig_dc = mod._daily_cache
    mod._today = lambda: '2026-12-21'
    mod._now = lambda: datetime.datetime(2026, 12, 21, 10, 0, 0)
    mod._sec = lambda: 10 * 3600

    print('\n【7】网格：池空 + 日线滞后 → 不下单、不落盘空池、不刷屏')
    GLOG = []
    mod._daily_cache = lambda force=False: {}
    st = base.setup(mod, {'SHSE.110001': 93.0})
    st['uni'] = {}
    mod._log = lambda msg: GLOG.append(str(msg))
    mod._grid_cycle(st)
    check('未下单', len(mod._SENT) == 0, mod._SENT)
    check('state[uni] 仍空（不落盘空池）', not (st.get('uni') or {}), st.get('uni'))
    check('无"网格自建池子"刷屏', not any('网格自建池子' in x for x in GLOG), GLOG)

    print('\n【8】网格：数据到位后下一轮自动建池并恢复下单')
    daily = {'SHSE.110001': {'pre_close': 100.0, 'amt20': 5e7, 'range_prev': 0.02,
                             'mom5': 0.0, 'ret1': 0.0, 'data_date': '2026-12-18'}}
    mod._daily_cache = lambda force=False: daily
    del GLOG[:]
    mod._grid_cycle(st)
    check('state[uni] 已建 1 只', list((st.get('uni') or {}).keys()) == ['SHSE.110001'], st.get('uni'))
    check('日志：网格自建池子 1 只', any('网格自建池子 1 只' in x for x in GLOG), GLOG)
    check('恢复下单 1 笔', len(mod._SENT) == 1, len(mod._SENT))

    print('\n【9】网格：池空但已有网格持仓 → 不提前 return，到点照常卖')
    GLOG = []
    mod._daily_cache = lambda force=False: {}
    st = base.setup(mod, {'SHSE.110001': 99.0},
                    held={'SHSE.110001': {'volume': 1000, 'available': 1000}})
    st['uni'] = {}
    st['grid']['pos']['SHSE.110001']['t'] = mod._HM - 15
    mod._log = lambda msg: GLOG.append(str(msg))
    mod._grid_cycle(st)
    check('到点卖出被触发', any(s == 'SHSE.110001' for s, _ in mod._SOLD), mod._SOLD)
    mod._daily_cache = orig_dc

    print('\n【10】接线：runner 09:08 cb_preheat + cb_preheat.py 三段')
    rs = open(os.path.join(ROOT, 'runner.py'), encoding='utf-8').read()
    dj = rs[rs.find('DAILY_JOBS = ['):rs.find('JOB_GRACE_MINUTES')]
    check('DAILY_JOBS 有 (9, 8, "cb_preheat", [PREHEAT])', '(9, 8, "cb_preheat", [PREHEAT])' in dj, dj[:400])
    check('顺序 cb_preheat → preopen(09:15) → preflight(09:20)',
          -1 < dj.find('"cb_preheat"') < dj.find('"preopen"') < dj.find('"preflight"')
          and '(9, 15, "preopen"' in dj, dj[:400])
    check('PREHEAT 常量指向 cb_preheat.py', 'PREHEAT = os.path.join(BASE, "cb_preheat.py")' in rs)
    php = open(os.path.join(ROOT, 'cb_preheat.py'), encoding='utf-8').read()
    check('preheat：刷新', 'refresh_cb_daily.refresh(quiet=True)' in php)
    check('preheat：强制重建', 'mod._daily_cache(force=True)' in php)
    check('preheat：校验/输出', 'want = str(mod._prev_trading_day' in php and 'data_date={}' in php)
    check('preheat：终端自愈', '_ensure_terminal' in php and 'CREATE_NO_WINDOW' in php)
    check('preheat：无硬编码 token（用 rc.TOKEN）',
          'set_token(rc.TOKEN)' in php and re.search(r'[0-9a-f]{24,}', php) is None,
          '疑似写了明文 token')

    print('\n【11】cb_preheat.main()：滞后走 NOTE 退出 0；到位走 OK 退出 0')
    import importlib.util
    import types
    import contextlib
    try:
        from io import StringIO
    except Exception:
        from StringIO import StringIO
    spec = importlib.util.spec_from_file_location('cb_preheat_t', os.path.join(ROOT, 'cb_preheat.py'))
    pre = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pre)

    class _FakeMain(object):
        DAILY_VERSION = 16

        def __init__(self, rows, dd):
            self._rows, self._dd = rows, dd
            self._DAILY_STALE = {'ts': 0.0, 'log': 0.0, 'dd': dd}
            self.CACHE_PATH = os.path.join('x', 'cache.json')

        def _prev_trading_day(self, d):
            return datetime.date(2026, 12, 18)

        def _daily_cache(self, force=False):
            return self._rows

        def _load(self, path):
            return {'data_date': self._dd, 'version': 16}

    pre._ensure_terminal = lambda: True
    pre._drop_universe_cache = lambda: None
    pre._write_status = lambda st: None
    pre.RETRY_WAIT = 0
    fake_ref = types.ModuleType('refresh_cb_daily')
    fake_ref.refresh = lambda quiet=True: {'ok': 1, 'skip': 0, 'empty': 0, 'fail': 0}
    sys.modules['refresh_cb_daily'] = fake_ref

    pre._load_main = lambda: _FakeMain({}, '2026-12-17')
    buf = StringIO()
    with contextlib.redirect_stdout(buf):
        rc_stale = pre.main()
    out = buf.getvalue()
    check('滞后 → 退出码 0', rc_stale == 0, rc_stale)
    check('滞后 → NOTE 数据源尚未发布', 'NOTE 数据源尚未发布' in out, out[-300:])
    check('滞后 → 打印 数据源只到 2026-12-17', '2026-12-17' in out, out[-300:])

    pre._load_main = lambda: _FakeMain(
        {'SHSE.110001': {'pre_close': 100.0, 'vol20': 0.02, 'fac': [0.1, 0.0, -0.1]}},
        '2026-12-18')
    buf = StringIO()
    with contextlib.redirect_stdout(buf):
        rc_ok = pre.main()
    out = buf.getvalue()
    check('到位 → 退出码 0', rc_ok == 0, rc_ok)
    check('到位 → OK 第1轮 rows=1', 'OK 第1轮 rows=1' in out, out[-300:])
    del sys.modules['refresh_cb_daily']

    print('\n==== v21.4 %s ====' % ('PASS' if not FAIL else 'FAIL: %d' % len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())