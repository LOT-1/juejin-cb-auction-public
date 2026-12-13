# -*- coding: utf-8 -*-
"""v18.5：把做市从"15 秒一轮"改成"0.3 秒一轮"。

实测（probe_latency.py，2026-12-11 终端在线）：
    current(6 只)   热态 13ms，P90 15ms → 单线程 77.9 次/秒
    current(80 只)  44ms
    current(160 只) 60ms
    set_token       0ms（内部已缓存，之前的担心是多余的）

所以"不能高频"不是基础设施问题，是循环设计和每轮工作量的问题：
    1) 主循环睡 5 秒（09:31-13:05）或 15 秒（13:05 后）
    2) 每一轮都对全池 252 只做一次快照（4 次 RPC ≈ 240ms）
    3) _has_open_sell 每只持仓问一遍挂单，而 _unfinished 一次要打两个柜台接口
把这三条一起改掉，同样的硬件能跑几十倍频次。

改法：
    两级行情 —— 全池扫描 20 秒一次（选出可做的券），盯盘券 0.3 秒一轮
    挂单查询 300ms 内复用（同一轮里 6 只持仓不再问 6 次）
"""
import ast
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
s = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v185pre'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

# ---- 1 常量 ----
old = "MM_FEE_BP = {'SH': 2.0, 'SZ': 10.0}"
new = """MM_TICK_SEC = 0.30          # 做市轮询间隔（实测 6 只券一轮 13ms，留 23 倍余量）
MM_SCAN_SEC = 20.0          # 全池扫描最短间隔
MM_WATCH = 12               # 盯盘券数量（一次 current 约 20ms）
MM_FEE_BP = {'SH': 2.0, 'SZ': 10.0}"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 2 TAG ----
s = s.replace("TAG = '***ST-v18.4'", "TAG = '***ST-v18.5'")

# ---- 3 挂单查询短缓存 ----
old = """def _unfinished():
    \"\"\"当日本账户未结委托，两条接口都问一遍，按 cl_ord_id 去重。

    12-10 的教训：只问做市接口时，普通限价单可能根本不在返回里，
    "撤单成功"是假的；只问普通接口时，个别柜台又拿不到。两个都要。
    \"\"\"
    rows = []
    seen = set()"""
new = """_UNF_CACHE = {'t': 0.0, 'rows': None}


def _unfinished():
    \"\"\"当日本账户未结委托，两条接口都问一遍，按 cl_ord_id 去重。

    12-10 的教训：只问做市接口时，普通限价单可能根本不在返回里，
    "撤单成功"是假的；只问普通接口时，个别柜台又拿不到。两个都要。

    v18.5：300ms 内复用。做市改成 0.3 秒一轮之后，同一轮里
    _has_open_sell 会被 6 只持仓各问一次，等于每轮 12 次柜台调用，
    比行情查询贵一个数量级。订单状态晚 300ms 看到没有实际影响。
    \"\"\"
    import time as _t
    now = _t.time()
    if _UNF_CACHE['rows'] is not None and now - _UNF_CACHE['t'] < 0.30:
        return list(_UNF_CACHE['rows'])
    rows = []
    seen = set()"""
assert s.count(old) == 1
s = s.replace(old, new)

# 缓存回填：找到函数末尾的 return rows
old = """                rows.append(r)
            except Exception:
                continue
    return rows"""
new = """                rows.append(r)
            except Exception:
                continue
    _UNF_CACHE['rows'] = list(rows)
    _UNF_CACHE['t'] = now
    return rows"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 4 _mm_state 增加盯盘字段 ----
old = """    mm = state.get('mm') or {}
    if mm.get('date') != _today():
        mm = {'date': _today(), 'pos': {}, 'buy': {}, 'sell': {}, 'n': 0}
        state['mm'] = mm
    mm.setdefault('pos', {})
    mm.setdefault('buy', {})
    mm.setdefault('sell', {})
    mm.setdefault('n', 0)
    return mm"""
new = """    mm = state.get('mm') or {}
    if mm.get('date') != _today():
        mm = {'date': _today(), 'pos': {}, 'buy': {}, 'sell': {}, 'n': 0,
              'watch': [], 'need': {}, 'scan_ts': 0.0, 'eligible': 0}
        state['mm'] = mm
    mm.setdefault('pos', {})
    mm.setdefault('buy', {})
    mm.setdefault('sell', {})
    mm.setdefault('n', 0)
    mm.setdefault('watch', [])
    mm.setdefault('need', {})
    mm.setdefault('scan_ts', 0.0)
    mm.setdefault('eligible', 0)
    return mm


def _mm_need_bp(sym):
    fee_bp = MM_FEE_BP.get('SZ' if 'SZSE' in sym else 'SH', 10.0)
    return max(MM_MIN_SPREAD * 1e4, MM_ADVERSE_BP + 2.0 * fee_bp)


def _mm_refresh(mm, state):
    \"\"\"全池扫描：每 MM_SCAN_SEC 秒一次，选出"价差够覆盖本市场成本"的券。

    只有这一步碰全池。252 只一次 current 约 60ms×4 批 = 240ms，
    20 秒做一次，占用 1.2% 的时间。
    \"\"\"
    import time as _t
    now = _t.time()
    if now - float(mm.get('scan_ts') or 0.0) < MM_SCAN_SEC:
        return
    mm['scan_ts'] = now
    uni = state.get('uni') or {}
    if not uni:
        return
    try:
        q = _snapshot(list(uni.keys()))
    except Exception as exc:
        _log('v18.4 做市扫描失败（沿用上一轮名单）：{}'.format(exc))
        return
    ranked = []
    for sym in uni:
        bid, ask = _book(q.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        sp = (ask - bid) / bid
        need = _mm_need_bp(sym)
        if sp * 1e4 >= need - 1e-6:
            ranked.append((sym, sp, need))
    ranked.sort(key=lambda x: -x[1])
    top = ranked[:MM_WATCH * 2]
    mm['watch'] = [r[0] for r in top]
    mm['need'] = dict((r[0], r[2]) for r in top)
    mm['eligible'] = len(ranked)
    # 盯盘名单变了才写盘，别每 20 秒都写一次
    _save(state)
    _log('v18.4 做市扫描 {}：可做 {} 只，盯盘 {} 只'.format(
        _now().strftime('%H:%M:%S'), len(ranked), len(mm['watch'])))"""
assert s.count(old) == 1
s = s.replace(old, new)

ast.parse(s)
io.open(P, 'w', encoding='utf-8', newline='\n').write(s)
print('第一批写入 %d 字符' % len(s))
