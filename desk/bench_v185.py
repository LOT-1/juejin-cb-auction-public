# -*- coding: utf-8 -*-
"""v18.5 基准：每轮做市到底要多少毫秒。

用真实 gm 接口（终端在线），不用 mock：
    _snapshot(12 只)  一次 current
    _positions()      柜台持仓
    _unfinished()     两个柜台接口 + 300ms 缓存
把这三项加起来，才知道 0.3 秒一轮是不是真的能做到。
"""
from __future__ import print_function

import os
import statistics
import sys
import time

MAIN_DIR = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001'
SIM_DIR = r'C:\Users\user\掘金'
sys.path.insert(0, SIM_DIR)
sys.path.insert(0, MAIN_DIR)

import io
import json

uni = []
with io.open(os.path.join(SIM_DIR, 'logs', 'cb_universe.json'), encoding='utf-8') as fh:
    uni = json.load(fh)
watch = uni[:12]
print('盯盘样本 %d 只：%s ...' % (len(watch), watch[:3]))

import importlib.util
spec = importlib.util.spec_from_file_location('cb2_bench', os.path.join(MAIN_DIR, 'main.py'))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print('模块加载完成，TAG=%s  TICK=%.2fs  SCAN=%.1fs  WATCH=%d'
      % (mod.TAG, mod.MM_TICK_SEC, mod.MM_SCAN_SEC, mod.MM_WATCH))


def bench(fn, n=20, warm=2):
    for _ in range(warm):
        try:
            fn()
        except Exception:
            pass
    ds = []
    for _ in range(n):
        t0 = time.perf_counter()
        try:
            fn()
        except Exception as exc:
            print('   异常：', str(exc)[:100])
            return None
        ds.append((time.perf_counter() - t0) * 1000.0)
    ds.sort()
    return ds


print('\n[1] _snapshot(12 只) 真实耗时')
d = bench(lambda: mod._snapshot(watch), 20)
if d:
    print('    中位 %.0f ms  P90 %.0f ms  最快 %.0f  最慢 %.0f'
          % (d[len(d) // 2], d[int(len(d) * 0.9)], d[0], d[-1]))

print('\n[2] _positions() 真实耗时')
d2 = bench(lambda: mod._positions(), 10)
if d2:
    print('    中位 %.0f ms  P90 %.0f ms' % (d2[len(d2) // 2], d2[int(len(d2) * 0.9)]))

print('\n[3] _unfinished() 真实耗时（含 300ms 缓存）')
d3 = bench(lambda: mod._unfinished(), 10)
if d3:
    print('    冷查询 中位 %.0f ms' % d3[len(d3) // 2])
mod._UNF_CACHE['t'] = 0.0
d3b = bench(lambda: mod._unfinished(), 10, warm=0)
if d3b:
    print('    每次都冷 中位 %.0f ms' % d3b[len(d3b) // 2])

print('\n[4] 一轮的行情+账务成本')
if d and d2:
    snap = d[len(d) // 2]
    pos = d2[len(d2) // 2]
    unf = 0.05     # 300ms 缓存命中时的近似成本
    total = snap + pos + unf
    print('    %.0f + %.0f + %.0f ≈ %.0f ms' % (snap, pos, unf, total))
    print('    → 留 0.3 秒间隔后，单轮占用 %.0f%%，理论 %.1f 轮/秒'
          % (total / 300.0 * 100.0, 1000.0 / max(total, 1.0)))

print('\n[5] 全池扫描成本（每 %.0f 秒一次）' % mod.MM_SCAN_SEC)
d5 = bench(lambda: mod._snapshot(uni[:252]), 5, warm=1)
if d5:
    print('    _snapshot(252) 中位 %.0f ms' % d5[len(d5) // 2])
    print('    折合每秒占用 %.0f ms（可忽略）' % (d5[len(d5) // 2] / mod.MM_SCAN_SEC))
