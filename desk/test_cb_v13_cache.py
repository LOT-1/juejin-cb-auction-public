# coding=utf-8
"""v14.3 日线缓存测试（替代已废弃的 test_cb_v12_cache.py）。

关键点：本文件把 CACHE_PATH 指向临时目录，绝不写生产缓存。
历史教训：旧版 v12 测试用 mod._save 打桩，但缓存实际走 _write_json，
打桩失效，合成数据被写进了 logs/cb2_daily_v9.json，导致生产缓存只剩
一只虚构标的。任何触碰 _daily_cache 的测试都必须先改 CACHE_PATH。
"""
from env_paths import GM_HOME, EMGM3_HOME
import importlib.util
import os
import sys
import tempfile

import numpy as np
import pandas as pd

import _testenv  # noqa: F401  必须早于 main.py 加载，否则日志写进生产目录

BASE = GM_HOME
if BASE not in sys.path:
    sys.path.insert(0, BASE)
PATH = EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'

spec = importlib.util.spec_from_file_location('cb_main_v13b', PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TMP = tempfile.mkdtemp(prefix='cb13_cache_')
mod.CACHE_PATH = os.path.join(TMP, 'cache.json')      # 隔离：不碰生产缓存
mod._log = lambda *a, **k: None
mod._fast_beat = lambda: None
mod._today = lambda: '2026-12-10'
# v21.4：_daily_cache 多了"数据日必须等于上一交易日"的陈旧守卫，夹具的数据日就是
# 2026-12-09（pd.bdate_range 的最后一根），所以这里把上一交易日也固定成 12-09。
mod._prev_trading_day = lambda d: pd.Timestamp('2026-12-09').date()

import live_feed
live_feed.cb_universe = lambda n: ['SHSE.110000']

N = 30
dates = pd.bdate_range('2026-10-29', periods=N).astype(str)
close = np.linspace(100.0, 110.0, N)
df = pd.DataFrame({
    'eob': dates, 'open': close - 0.2, 'close': close, 'high': close + 1.0,
    'low': close - 1.0, 'volume': np.full(N, 10000.0), 'amount': np.full(N, 1e7),
})
calls = {'n': 0}


def fake_history(**kw):
    calls['n'] += 1
    return df.copy()


mod.history_n = fake_history

rows = mod._daily_cache()
r = rows.get('SHSE.110000') or {}
ok = []
ok.append(('缓存：写到临时路径', os.path.exists(mod.CACHE_PATH), mod.CACHE_PATH))
ok.append(('缓存：金额均值', abs(float(r.get('amt20') or 0) - 1e7) < 1.0, r.get('amt20')))
ok.append(('缓存：昨收=最后一根收盘', abs(float(r.get('pre_close') or 0) - 110.0) < 1e-9, r.get('pre_close')))
want_mom = close[-1] / close[-6] - 1.0
ok.append(('缓存：mom5 口径 c[-1]/c[-6]-1', abs(float(r.get('mom5') or 0) - want_mom) < 1e-12,
           (r.get('mom5'), want_mom)))
ok.append(('缓存：昨振幅', abs(float(r.get('range_prev') or 0) - (111.0 / 109.0 - 1.0)) < 1e-9,
           r.get('range_prev')))

# 命中：data_date 已等于上一交易日，不再拉数
n_before = calls['n']
mod._prev_trading_day = lambda d: pd.Timestamp('2026-12-09').date()
rows2 = mod._daily_cache()
ok.append(('缓存：数据日命中不重拉', calls['n'] == n_before, calls['n'] - n_before))

fail = [name for name, cond, _ in ok if not cond]
for name, cond, det in ok:
    print('{} {}{}'.format('PASS' if cond else 'FAIL', name, '' if cond else ' | ' + str(det)))
print('\n合计 通过 {} 失败 {}'.format(len(ok) - len(fail), len(fail)))
if fail:
    print('失败项：', fail)
    sys.exit(1)
