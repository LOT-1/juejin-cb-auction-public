# -*- coding: utf-8 -*-
"""v18.4：加一个做市模块（MM），把"开市就在交易"变成真的双边报价。

为什么现在才做：之前所有测试都是"主动吃单 + 10bp 滑点"，从没测过"挂单被动成交"。
补测结果（109 日分钟样本）：
  挂 5bp 成交率 40.1%，成交后 1 分钟价格继续 -1.75bp
  挂 10bp 成交率 19.5%，继续 -1.95bp
  挂 20bp 成交率 6.1%，继续 -2.88bp
逆向选择是硬成本。真实盘口（12-11 09:23，257 只）价差中位 4.27bp、
75 分位 12.21bp、90 分位 17.24bp。所以门槛定 8bp：中位一定亏，右尾才可能有。
"""
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()
orig = src
bak = P + '.bak_20261211_v184pre'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

CONST = '''# ---- v18.4 做市（MM）：开市期间持续双边报价 ----
MM_ON = True
MM_MIN_SPREAD = 0.0008      # 价差 < 8bp 不挂。逆向选择实测 1.8~2.9bp + 佣金 1bp
MM_MAX = 6                  # 最多 6 只同时做
MM_W = 0.012                # 每只 1.2% 名义，合计 ≤ 7.2%，不和 A 段的 90% 抢钱
MM_STOP = -0.010            # 库存浮亏 1% 转吃 bid 出
MM_HOLD_MIN = 20            # 库存挂 20 分钟没卖掉就主动出
MM_TTL = 45                 # 买单挂 45 秒没成交就撤了重挂
MM_ROUNDS = 100             # 日内最多完成 100 轮
MM_START = 9 * 60 + 31      # 09:31 之后才开始（避开 A 段 09:30:20 的撤单）
MM_END = 14 * 60 + 50

'''

MM_CODE = '''def _mm_state(state):
    mm = state.get('mm') or {}
    if mm.get('date') != _today():
        mm = {'date': _today(), 'pos': {}, 'buy': {}, 'sell': {}, 'n': 0}
        state['mm'] = mm
    mm.setdefault('pos', {})
    mm.setdefault('buy', {})
    mm.setdefault('sell', {})
    mm.setdefault('n', 0)
    return mm


def _mm_post(sym, vol, price, side, state, bucket, tag):
    """挂一张被动限价单，价格就是我想成交的那一档。"""
    try:
        if side == 'B':
            ret = order_volume(symbol=sym, volume=vol, side=OrderSide_Buy,
                               order_type=OrderType_Limit,
                               position_effect=PositionEffect_Open,
                               price=price, account=ACCOUNT_ID)
        else:
            ret = order_volume(symbol=sym, volume=vol, side=OrderSide_Sell,
                               order_type=OrderType_Limit,
                               position_effect=PositionEffect_Close,
                               price=price, account=ACCOUNT_ID)
    except Exception as exc:
        _log('v18.4 做市挂单失败（{} {}）：{}'.format(tag, sym, exc))
        return False
    bucket[sym] = {'px': price, 'vol': vol, 't': _sec(),
                   'at': _now().strftime('%H:%M:%S'), 'ret': str(ret)}
    _save(state)
    return True


def _mm_cycle(state):
    """v18.4 做市：买一挂买、卖一挂卖，赚价差。

    唯一的经济学依据：价差 (ask-bid)/mid 要大于 逆向选择 + 佣金。
    实测逆向选择 1.75~2.88bp（挂得越深越狠），佣金往返 1bp，所以门槛 8bp 起步。
    这一段的定位是实验：只有 7.2% 的资金，亏也只能亏到很小；
    但它让账户在开市期间每一分钟都有活的报单，而不是只等 09:30 那一次。
    """
    if not MM_ON:
        return
    mm = _mm_state(state)
    pos_all = _positions()

    # ---- 0 成交识别：买单消失且账户出现该券 = 买到了 ----
    for sym in list(mm['buy'].keys()):
        if sym in pos_all:
            e = mm['buy'].pop(sym, {}) or {}
            mm['pos'][sym] = {'px': float(e.get('px') or 0),
                              'vol': int(e.get('vol') or 0), 't': _hm()}
            _save(state)
            _log('v18.4 做市买入成交 {} 成本{:.3f}'.format(sym, float(e.get('px') or 0)))

    # ---- 0b 卖单消失且账户已无该券 = 卖掉一轮 ----
    for sym in list(mm['sell'].keys()):
        if sym not in pos_all:
            mm['sell'].pop(sym, None)
            if sym in mm['pos']:
                mm['pos'].pop(sym, None)
                mm['n'] = int(mm.get('n') or 0) + 1
            _save(state)

    # ---- 1 出场：止损 / 超时 / 收盘前清仓 ----
    for sym in list(mm['pos'].keys()):
        p = pos_all.get(sym)
        if not p:
            mm['pos'].pop(sym, None)
            _save(state)
            continue
        try:
            q = _snapshot([sym]).get(sym) or {}
        except Exception:
            continue
        px = _quote_num(q.get('price'))
        cost = float((mm['pos'].get(sym) or {}).get('px') or 0)
        if px <= 0 or cost <= 0:
            continue
        pnl = px / cost - 1.0
        held = _hm() - float((mm['pos'].get(sym) or {}).get('t') or 0)
        if pnl <= MM_STOP or held >= MM_HOLD_MIN or _hm() >= MM_END:
            if _sell(sym, p, '做市{:+.2%}/{:d}分'.format(pnl, int(held)), px, state):
                mm['pos'].pop(sym, None)
                _save(state)
            continue

    # ---- 2 卖腿：有库存就挂在卖一 ----
    asked = 0
    for sym in list(mm['pos'].keys()):
        if sym not in pos_all:
            continue
        if _has_open_sell(sym):
            continue
        try:
            q = _snapshot([sym]).get(sym) or {}
        except Exception:
            continue
        _bid, ask = _book(q)
        ask = _quote_num(ask)
        if ask <= 0:
            continue
        vol = int(_quote_num(pos_all[sym].get('available')) // 10) * 10
        if vol < 10:
            continue
        if _mm_post(sym, vol, _floor_px(ask), 'S', state, mm['sell'], '卖'):
            asked += 1

    # ---- 3 撤过期买单 ----
    now = _sec()
    stale = [s for s, o in mm['buy'].items() if now - float(o.get('t') or 0) > MM_TTL]
    if stale:
        _cancel_ours(stale)
        for s in stale:
            mm['buy'].pop(s, None)
        _save(state)

    # ---- 4 买腿：只有价差够大才挂 ----
    if state.get('halt'):
        return
    if _hm() < MM_START or _hm() >= MM_END:
        return
    if int(mm.get('n') or 0) >= MM_ROUNDS:
        return
    slots = MM_MAX - len(mm['pos']) - len(mm['buy'])
    if slots <= 0:
        return
    uni = state.get('uni') or {}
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
    for sym in cands:
        bid, ask = _book(q.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        sp = (ask - bid) / ((ask + bid) / 2.0)
        if sp >= MM_MIN_SPREAD:
            picks.append((sym, bid, sp))
    if not picks:
        return
    picks.sort(key=lambda x: -x[2])
    nav = _nav()
    for sym, bid, sp in picks[:slots]:
        vol = _lot_volume(nav, MM_W, bid)
        if vol < 10:
            continue
        if _mm_post(sym, vol, _floor_px(bid), 'B', state, mm['buy'], '买'):
            _log('v18.4 做市挂买 {} {}张 @{:.3f} 价差{:.1f}bp'.format(sym, vol, bid, sp * 1e4))
        _fast_beat()


'''

reps = [
 ("TAG = '***ST-v18.3'", "TAG = '***ST-v18.4'"),
 ("GRID_SECONDS = 15           # 轮询间隔（秒）",
  "GRID_SECONDS = 15           # 轮询间隔（秒）\n" + CONST),
 ("def _manage_exits():", MM_CODE + "def _manage_exits():"),
 # 主循环里挂上做市
 ("""            if grid_live and _hm() >= GRID_START:
                try:
                    _grid_cycle(state)
                except Exception as exc:
                    _log('v18.1 网格异常（已隔离，不影响已成交部分）：{}'.format(exc))""",
  """            if grid_live and _hm() >= GRID_START:
                try:
                    _grid_cycle(state)
                except Exception as exc:
                    _log('v18.1 网格异常（已隔离，不影响已成交部分）：{}'.format(exc))
            if MM_ON:
                try:
                    _mm_cycle(state)
                except Exception as exc:
                    _log('v18.4 做市异常（已隔离，不影响 A/B 段）：{}'.format(exc))"""),
]

for a, b in reps:
    if src.count(a) != 1:
        raise SystemExit('匹配失败(%d 次): %s' % (src.count(a), a[:60]))
    src = src.replace(a, b)

io.open(P, 'w', encoding='utf-8', newline='\n').write(src)
print('写入 %d 字符（原 %d）' % (len(src), len(orig)))

import ast
ast.parse(src)
print('AST 通过')
for k in ('***ST-v18.4', 'def _mm_cycle', 'def _mm_post', 'MM_MIN_SPREAD', '_mm_cycle(state)'):
    print('  %-22s %s' % (k, '✓' if k in src else '✗'))
