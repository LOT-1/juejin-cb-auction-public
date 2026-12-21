# -*- coding: utf-8 -*-
"""v18.4 Plan B：竞价价读不到时，改在 09:30:02 用实时成交价现场定价进场。

立项依据（12-11 实盘日志 + 249 只真实快照）：
  1. 09:23:30 快照里 price 字段 100% 等于昨收、open 字段 100% 等于昨日开盘价，
     两个都不可用，只有 bid/ask 是活的。v16.1 拿昨收×0.995 去挂单，
     挂 167.76 而真实开盘在别处，0 成交；而且它 09:25:03 就自己撤了。
  2. 所以"0 成交"不是柜台不支持竞价撮合，是读错字段 + 自己撤单。
  3. 但 v18.x 依赖 09:25:00 定盘后 price 变成真开盘价，这一点从未在实盘验证。
     如果行情源延迟或字段不更新，v18.x 会重演"当日归零"。

落地代价（109 日、310 只、往返 1bp + 10bp 滑点、持到 11:25）：
  开盘价成交（Plan A）       单笔 +60.44bp  t=4.09  年化 +261.7%  回撤 -2.06%
  09:30:02 追价（Plan B）    单笔 +38.87bp  t=2.58  年化 +130.4%  回撤 -3.43%
  首分钟收盘（最悲观）       单笔  +9.59bp  t=0.53  年化  +31.3%  回撤 -6.95%
Plan B 比 Plan A 少赚一半，但比"当日归零"好无穷倍。所以做成兜底，不做默认。
"""
import ast
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
s = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v184planb'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

# ---- 1 常量 ----
old = "MM_BOOK = os.path.join(LOG_DIR, 'mm_rounds.jsonl')   # 每轮明细，判定做市去留的唯一依据"
new = old + """
PLAN_B_AT = 9 * 3600 + 30 * 60 + 2        # 09:30:02 现场定价
PLAN_B_CANCEL = 9 * 3600 + 30 * 60 + 50   # Plan B 的单子给 48 秒成交时间"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 2 plan_b 标记 ----
old = """    ours = set()
    attempted = au.get('date') == today and bool("""
new = """    ours = set()
    plan_b = False
    attempted = au.get('date') == today and bool("""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 3 竞价价没落地时，改走 Plan B 而不是放弃 ----
old = """        if ready <= 0:
            state['auction'] = {'date': today, 'done': True, 'skipped': 'noopen'}
            _save(state)
            _log('v18 开盘价一直没落地（09:29:45 前不足 {} 只跳空），今日不挂单'.format(
                OPEN_READY_MIN))
            return"""
new = """        if ready <= 0:
            # v18.4 Plan B：09:29:45 竞价值还没落地，不再认输退场。
            # 等到 09:30:02 用实时成交价重新算跳空、重新选券，对手价进场。
            # 109 日实测这条路的单笔是 +38.87bp（t=2.58）、年化 +130.4%，
            # 比"当日归零"好无穷倍；但它比竞价单少赚一半，所以只做兜底。
            _log('v18.4 竞价价到 09:29:45 仍未落地，切 Plan B：等到 09:30:02 现场定价')
            while _sec() < PLAN_B_AT:
                _fast_beat()
                time.sleep(0.2)
            probe = _snapshot(list(uni.keys())) if uni else {}
            moved = 0
            for _s, _q in (probe or {}).items():
                _p = _quote_num((_q or {}).get('price'))
                _pc = _quote_num((uni.get(_s) or {}).get('pre_close'))
                if _p > 0 and _pc > 0 and abs(_p / _pc - 1.0) > 0.001:
                    moved += 1
            if moved < OPEN_READY_MIN:
                state['auction'] = {'date': today, 'done': True, 'skipped': 'noopen'}
                _save(state)
                _log('v18.4 Plan B 也读不到价（09:30:02 只有 {} 只跳空），今日不挂单'.format(moved))
                return
            _log('v18.4 Plan B 可用 {} 只，按 09:30:02 实时价选券'.format(moved))
            ready = moved
            plan_b = True"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 4 发单截止 / 撤单截止随 Plan B 后移 ----
old = """        for sym, limit, weight in plan:
            if _sec() >= SEND_LAST:
                _log('v14 时间到 09:24:45，停止挂单，已发{}只'.format(len(orders)))
                break"""
new = """        send_last = (PLAN_B_CANCEL - 20) if plan_b else SEND_LAST
        for sym, limit, weight in plan:
            if _sec() >= send_last:
                _log('v14 时间到 {}，停止挂单，已发{}只'.format(
                    _now().strftime('%H:%M:%S'), len(orders)))
                break"""
assert s.count(old) == 1
s = s.replace(old, new)

old = """    while _sec() < CANCEL_AT:
        _fast_beat()
        time.sleep(0.2)"""
new = """    cancel_at = PLAN_B_CANCEL if plan_b else CANCEL_AT
    while _sec() < cancel_at:
        _fast_beat()
        time.sleep(0.2)"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 5 审计记录标出是哪一轮快照 ----
old = """            _audit('quote', {'symbol': sym, 'pre_close': uni[sym]['pre_close'],
                             'price': q.get('price'), 'open': q.get('open'),
                             'bid': bid, 'ask': ask})"""
new = """            _audit('quote', {'symbol': sym, 'pre_close': uni[sym]['pre_close'],
                             'price': q.get('price'), 'open': q.get('open'),
                             'bid': bid, 'ask': ask,
                             'phase': 'planb' if plan_b else 'auction',
                             't': _now().strftime('%Y-%m-%d %H:%M:%S')})"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 6 落盘 mode 里带上 planb 标记，便于事后分辨 ----
old = """        state['auction'] = {'date': today, 'sending': False, 'sent': True, 'done': False,
                            'mode': mode, 'orders': orders}"""
new = """        state['auction'] = {'date': today, 'sending': False, 'sent': True, 'done': False,
                            'mode': mode, 'plan_b': plan_b, 'orders': orders}"""
assert s.count(old) == 1
s = s.replace(old, new)

ast.parse(s)
io.open(P, 'w', encoding='utf-8', newline='\n').write(s)
print('写入 %d 字符' % len(s))
for k in ('PLAN_B_AT', 'PLAN_B_CANCEL', 'plan_b = False', 'send_last', 'cancel_at', "'phase'", "'plan_b': plan_b"):
    print('  %-18s %s' % (k, '✓' if k in s else '✗'))
