# coding=utf-8
"""v22 运维加固回归：预热状态 / 缓存质量校验 / 体检版本闸。"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import importlib.util
import json
import os
import shutil
import tempfile

ROOT = GM_HOME
PASS = 0
FAIL = 0


def ok(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print('FAIL:', msg)


spec = importlib.util.spec_from_file_location(
    'cb_preheat_v22_test', os.path.join(ROOT, 'cb_preheat.py'))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


class FakeMod(object):
    DAILY_VERSION = 16


rows = {
    'a': {'vol20': 0.02, 'fac': [0.1, 0.0, -0.1]},
    'b': {'vol20': 0.0, 'fac': [0.2, 0.1, 0.0]},
    'c': {'vol20': 0.03},
}
ver, want_ver, vol_ok, fac_ok = cp._cache_quality(FakeMod(), {'version': 16}, rows)
ok(ver == 16 and want_ver == 16, 'version parse')
ok(vol_ok == 2, 'vol20 coverage count')
ok(fac_ok == 2, 'fac coverage count')
ok(cp._cache_quality(FakeMod(), {'version': 15}, rows)[0] == 15, 'old version detected')

st = cp._status(True, 'ok', '2026-12-18', '2026-12-18', 248, 16, 31.4, 'rows=248')
ok(st['ok'] and st['rows'] == 248 and st['version'] == 16, 'status schema')

tmpd = tempfile.mkdtemp(prefix='v22_ops_')
try:
    old_path = cp.STATUS_PATH
    cp.STATUS_PATH = os.path.join(tmpd, 'status.json')
    cp._write_status(st)
    with open(cp.STATUS_PATH, 'r', encoding='utf-8') as fh:
        back = json.load(fh)
    ok(back['data_date'] == '2026-12-18' and back['detail'] == 'rows=248', 'status json roundtrip')
    cp.STATUS_PATH = old_path
finally:
    shutil.rmtree(tmpd, ignore_errors=True)

preflight_path = os.path.join(ROOT, 'preflight.py')
with open(preflight_path, 'r', encoding='utf-8', errors='ignore') as fh:
    pf = fh.read()
ok('want_ver' in pf and 'DAILY_VERSION' in pf, 'preflight reads DAILY_VERSION')
ok('02预热记录' in pf and 'vol20 %d/%d' in pf, 'preflight reports preheat status and coverage')

# 生产缓存当前必须是 v16 且 vol20/fac 覆盖达标
cache_path = os.path.join(ROOT, 'logs', 'cb2_daily_v9.json')
try:
    with open(cache_path, 'r', encoding='utf-8') as fh:
        cache = json.load(fh)
    crows = cache.get('rows') or {}
    ok(int(cache.get('version') or 0) >= 16, 'production cache version >= 16')
    ok(sum(1 for r in crows.values() if float(r.get('vol20') or 0) > 0) >= len(crows) * 0.8,
       'production vol20 coverage')
    ok(sum(1 for r in crows.values() if isinstance(r.get('fac'), list) and len(r['fac']) >= 1)
       >= len(crows) * 0.5, 'production fac coverage')
except Exception as exc:
    ok(False, 'production cache readable: %s' % exc)

print('v22 运维回归：通过 %d 项，失败 %d 项' % (PASS, FAIL))
raise SystemExit(1 if FAIL else 0)