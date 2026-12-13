# -*- coding: utf-8 -*-
"""延迟探针：把"实时频繁交易"这句话拆成可测量的毫秒数。

测四件事：
  1. set_token 每次调用的成本（现在 cb_snapshot 每次都调一次）
  2. current() 单次批量上限与耗时：6 / 80 / 160 / 310 只
  3. cb_snapshot(310) 端到端耗时（现在的实现）
  4. 一条 6 只券的轮询要多久 —— 决定 MM 能不能做到 1 秒一轮
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import io
import json

print('python', sys.version.split()[0])

from gm.api import current, set_token  # noqa

TOKEN = os.environ.get('GM_TOKEN') or 'REDACTED_EMGM_TOKEN'


def t(fn, *a, **kw):
    t0 = time.perf_counter()
    try:
        r = fn(*a, **kw)
        ok = True
    except Exception as exc:
        r, ok = exc, False
    return (time.perf_counter() - t0) * 1000.0, r, ok


# ---------- 0 先看池子 ----------
uni_path = r'C:\Users\user\掘金\logs\cb_universe.json'
syms = []
try:
    with io.open(uni_path, encoding='utf-8') as fh:
        syms = json.load(fh)
except Exception as exc:
    print('读不到池子：', exc)
print('候选池 %d 只' % len(syms))

# ---------- 1 set_token ----------
ms = []
for _ in range(5):
    d, _r, _ok = t(set_token, TOKEN)
    ms.append(d)
print('\n[1] set_token      5 次: %s ms  中位 %.1f' %
      (['%.1f' % x for x in ms], sorted(ms)[2]))

set_token(TOKEN)

# ---------- 2 current 批量 ----------
print('\n[2] current() 单次批量：')
for n in (6, 20, 80, 160, 310):
    batch = syms[:n]
    if len(batch) < n:
        print('    %3d 只：池子不够，跳过' % n)
        continue
    ds = []
    got = 0
    for _ in range(3):
        d, r, ok = t(current, symbols=batch)
        ds.append(d)
        if ok:
            got = max(got, len(r or []))
        else:
            print('    %3d 只：异常 %s' % (n, str(r)[:120]))
            break
    if ds:
        print('    %3d 只：%s ms  中位 %.0f ms  返回 %d 条' %
              (n, ['%.0f' % x for x in ds], sorted(ds)[1], got))

# ---------- 3 cb_snapshot 现状 ----------
print('\n[3] 现有实现 cb_snapshot(310) 端到端：')
try:
    import live_feed
    ds = []
    for _ in range(2):
        t0 = time.perf_counter()
        out = live_feed.cb_snapshot(syms[:310])
        ds.append((time.perf_counter() - t0) * 1000.0)
        print('    一次 %6.0f ms，返回 %d 只' % (ds[-1], len(out)))
except Exception as exc:
    print('    失败：', exc)

# ---------- 4 一条 6 只轮询 ----------
print('\n[4] 6 只券一次轮询（决定 MM 能否 1 秒一轮）：')
six = syms[:6]
ds = []
for _ in range(10):
    d, r, ok = t(current, symbols=six)
    ds.append(d)
ds.sort()
print('    中位 %.0f ms  P90 %.0f ms  最快 %.0f ms  最慢 %.0f ms' %
      (ds[5], ds[8], ds[0], ds[-1]))
print('    → 理论轮询上限 %.1f 次/秒（单线程、只查这 6 只）' % (1000.0 / max(ds[5], 1.0)))

# ---------- 5 是否支持 tick 订阅 ----------
print('\n[5] 推送能力：')
try:
    import inspect
    from gm import api
    for name in ('subscribe', 'unsubscribe', 'on_tick', 'run'):
        print('    gm.api.%-12s %s' % (name, '有' if hasattr(api, name) else '没有'))
    try:
        print('    subscribe 签名：', str(inspect.signature(api.subscribe))[:160])
    except Exception:
        pass
except Exception as exc:
    print('    探测失败：', exc)

# ---------- 6 一条行情的时间戳新鲜度 ----------
print('\n[6] 报价自身的时间戳：')
d, r, ok = t(current, symbols=syms[:3])
if ok and r:
    for row in r[:3]:
        print('    %-12s price=%s created_at=%s' %
              (row.get('symbol'), row.get('price'), row.get('created_at')))
else:
    print('    无数据')
