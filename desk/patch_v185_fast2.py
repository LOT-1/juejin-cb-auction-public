# -*- coding: utf-8 -*-
"""v18.5 第二批：让 _mm_cycle 每轮只查一次行情。

改前每轮：6 只持仓各查一次 + 卖腿各查一次 + 买腿查全池（252 只 4 批）
         ≈ 6 + 6 + 4 = 16 次 RPC，几百毫秒到 1 秒
改后每轮：盯盘 12 只 + 持仓 + 在挂，合成一次 current ≈ 20ms
"""
import ast
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
s = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v185b'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

# ---- 1 循环开头：一次扫描 + 一次快照 ----
old = """    if not MM_ON:
        return
    mm = _mm_state(state)
    pos_all = _positions()
"""
new = """    if not MM_ON:
        return
    mm = _mm_state(state)
    pos_all = _positions()

    # v18.5：全池扫描 20 秒一次，本轮的行情只查"盯盘 + 持仓 + 在挂"这一个并集，
    # 一次 current 就够（12~20 只，约 20ms）。原来持仓和卖腿各查一遍、买腿再查全池，
    # 一轮 16 次 RPC，光行情就吃掉几百毫秒，根本压不到 0.3 秒一轮。
    try:
        _mm_refresh(mm, state)
    except Exception as exc:
        _log('v18.4 做市扫描异常（已隔离）：{}'.format(exc))
    live = list(set(mm.get('watch') or []) | set(mm['pos'].keys())
                | set(mm['buy'].keys()))
    try:
        qs = _snapshot(live) if live else {}
    except Exception as exc:
        _log('v18.4 做市快照失败（本轮跳过）：{}'.format(exc))
        return
"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 2 出场：复用 qs ----
old = """        try:
            q = _snapshot([sym]).get(sym) or {}
        except Exception:
            continue
        px = _quote_num(q.get('price'))"""
new = """        q = qs.get(sym) or {}
        px = _quote_num(q.get('price'))"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 3 卖腿：复用 qs ----
old = """        if _has_open_sell(sym):
            continue
        try:
            q = _snapshot([sym]).get(sym) or {}
        except Exception:
            continue
        _bid, ask = _book(q)"""
new = """        if _has_open_sell(sym):
            continue
        _bid, ask = _book(qs.get(sym) or {})"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 4 买腿：改为只从盯盘名单里选 ----
old = """    uni = state.get('uni') or {}
    if not uni:
        return
    cands = [s for s in uni
             if s not in mm['pos'] and s not in mm['buy'] and s not in pos_all]
    if not cands:
        return
    try:
        q = _snapshot(cands)
    except Exception as exc:
        _log('v18.4 做市快照失败：{}'.format(exc))
        return
    picks = []
    skipped_fee = 0
    for sym in cands:
        bid, ask = _book(q.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        # 分母用买一价：做市赚的是"买进来再卖出去"的收益率，成本基数就是买入价。
        # 用中价当分母会把 8.00bp 算成 7.997bp，刚好把边界漏掉。
        sp = (ask - bid) / bid
        # 这一只所在市场的真实成本门槛。深市按公示默认 1‰ 算就是 24bp，
        # 达不到就不挂——挂着也只是替券商赚佣金。
        fee_bp = MM_FEE_BP.get('SZ' if 'SZSE' in sym else 'SH', 10.0)
        need_bp = max(MM_MIN_SPREAD * 1e4, MM_ADVERSE_BP + 2.0 * fee_bp)
        if sp * 1e4 >= need_bp - 1e-6:
            picks.append((sym, bid, sp, need_bp))
        else:
            skipped_fee += 1
    if skipped_fee and not picks:
        _log('v18.4 做市：{} 只价差够但不够覆盖本市场费率，本轮不挂'.format(skipped_fee))
    if not picks:
        return"""
new = """    watch = mm.get('watch') or []
    if not watch:
        return
    picks = []
    for sym in watch:
        if sym in mm['pos'] or sym in mm['buy'] or sym in pos_all:
            continue
        bid, ask = _book(qs.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        # 分母用买一价：做市赚的是"买进来再卖出去"的收益率，成本基数就是买入价。
        # 用中价当分母会把 8.00bp 算成 7.997bp，刚好把边界漏掉。
        sp = (ask - bid) / bid
        # 门槛在扫描时已经算过一遍，这里按名单上的值复核（盘口会动）。
        need_bp = float((mm.get('need') or {}).get(sym) or _mm_need_bp(sym))
        if sp * 1e4 >= need_bp - 1e-6:
            picks.append((sym, bid, sp, need_bp))
    if not picks:
        return"""
assert s.count(old) == 1
s = s.replace(old, new)

ast.parse(s)
io.open(P, 'w', encoding='utf-8', newline='\n').write(s)
print('第二批写入 %d 字符' % len(s))

# ---- 5 主循环睡眠：做市窗口内 0.3 秒 ----
s2 = io.open(P, encoding='utf-8').read()
old = "        time.sleep(GRID_SECONDS if (grid_live and _hm() >= GRID_START) else FAST_SECONDS)"
new = """        # v18.5：做市窗口内按 0.3 秒轮询。实测 6 只券一次 current 13ms，
        # 0.3 秒留了 23 倍余量；没做市的时候仍按原来的 5/15 秒，不白烧 CPU。
        if MM_ON and MM_START <= _hm() < MM_END and not state.get('halt'):
            _sleep = MM_TICK_SEC
        elif grid_live and _hm() >= GRID_START:
            _sleep = GRID_SECONDS
        else:
            _sleep = FAST_SECONDS
        time.sleep(_sleep)"""
assert s2.count(old) == 1
s2 = s2.replace(old, new)
ast.parse(s2)
io.open(P, 'w', encoding='utf-8', newline='\n').write(s2)
print('主循环睡眠已改为动态，总长 %d 字符' % len(s2))
for k in ('MM_TICK_SEC', 'MM_SCAN_SEC', '_mm_refresh', '_UNF_CACHE', '_sleep = MM_TICK_SEC'):
    print('  %-22s %s' % (k, '✓' if k in s2 else '✗'))
