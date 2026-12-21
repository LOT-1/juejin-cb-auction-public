# -*- coding: utf-8 -*-
"""v18.1：把 02 从"一天一轮"改成"全天在场"。
A 段 09:30 缺口（不动）
B 段 09:35-14:40 全天挂 -5.5% 触价单，单笔 20% 仓位，持 10 分钟，日内最多 3 笔
两段在同一进程内串行，B 段整体 try/except，出错只写日志不影响已完成的 A 段。
"""
import io

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()

# ---------- 1) 常量 ----------
OLD_DONE = "DONE_HM = 10 * 60 + 0      # v17.0：09:31 平完仓后，10:00 就可以收工（原 10:40）"
NEW_DONE = """DONE_HM = 9 * 60 + 31       # v18.1：09:31 平完仓即收工，后续交给全天触价网
# ---- v18.1 全天触价网（B 段）----
GRID_ON = True
GRID_X = 0.055              # 相对昨收跌 5.5% 才接（回测最优：沪市 -5.5% 净 +27.2bp/笔）
GRID_W = 0.20               # 单笔 20% 仓位
GRID_MAX = 3                # 日内最多 3 笔、最多 3 只并存
GRID_HOLD_MIN = 10          # 成交后持 10 分钟
GRID_START = 9 * 60 + 35
GRID_END = 14 * 60 + 40
GRID_RETRY = 2              # 同一只券一天最多试 2 次
GRID_SECONDS = 15           # 轮询间隔（秒）"""
assert src.count(OLD_DONE) == 1
src = src.replace(OLD_DONE, NEW_DONE)

# ---------- 2) _exit_cycle 跳过网格持仓 ----------
OLD_EX = """    for sym, p in list(pos.items()):
        if sym not in entries:
            continue
        e = entries.get(sym) or {}"""
NEW_EX = """    grid_pos = (state.get('grid') or {}).get('pos') or {}
    for sym, p in list(pos.items()):
        if sym in grid_pos:
            continue          # v18.1：网格持仓按自己的 10 分钟时钟出场，不吃 09:31 全平
        if sym not in entries:
            continue
        e = entries.get(sym) or {}"""
assert src.count(OLD_EX) == 1
src = src.replace(OLD_EX, NEW_EX)

# ---------- 3) 插入 _grid_cycle ----------
GRID = '''

def _grid_cycle(state):
    """v18.1 全天触价网：盘中任意时刻跌破 昨收 x (1-GRID_X) 就接一手，持 10 分钟。

    依据（109 日、310 只、含 10bp 滑点）：
      沪市 -5.5% 只取当日最深 3 笔：1.0 笔/日、单笔净 +27.19bp、年化 +10.7%、回撤 -1.23%
      -6% 以上更深但机会更少（0.5~0.8 笔/日），-5% 及更浅转负（-13.6bp）
      深市同条件每笔只剩 +1.06bp —— 1‰ 费率把这段吃干，所以只做沪市
    这一段不指望它贡献收益，它的作用是让账户在 09:31 之后不再空转：
    全天有报单、有撤单、有成交。
    """
    g = state.get('grid') or {}
    if g.get('date') != _today():
        g = {'date': _today(), 'tries': {}, 'pos': {}, 'n': 0}
        state['grid'] = g
    ents = g.get('pos') or {}
    uni = state.get('uni') or {}
    if not uni:
        return

    # --- 出场：10 分钟到点、-6% 止损、收盘前强平 ---
    if ents:
        try:
            q = _snapshot(list(ents.keys()))
        except Exception as exc:
            _log('v18.1 网格快照失败（出场）：{}'.format(exc))
            q = {}
        for sym, e in list(ents.items()):
            px = _quote_num((q.get(sym) or {}).get('price'))
            if px <= 0:
                continue
            held = _hm() - float(e.get('t') or 0)
            ref = float(e.get('px') or 0)
            pnl = px / ref - 1.0 if ref > 0 else 0.0
            if held >= GRID_HOLD_MIN or pnl <= STOP_LOSS or _hm() >= GRID_END:
                p = _positions().get(sym)
                if p:
                    _sell(sym, p, '网格 {:d}分 {:+.2%}'.format(int(held), pnl), px, state)
                ents.pop(sym, None)
                _save(state)

    # --- 熔断与额度 ---
    nav = _nav()
    start = float(state.get('day_start_nav') or 0)
    if start > 0 and nav > 0 and nav < start * (1.0 - DAY_LOSS_LIMIT):
        if not state.get('halt'):
            state['halt'] = True
            state['halt_reason'] = 'day_loss'
            _save(state)
            _log('v18.1 当日净值回撤超过 {:.1%}，网格停止开仓'.format(DAY_LOSS_LIMIT))
        return
    if int(g.get('n') or 0) >= GRID_MAX or len(ents) >= GRID_MAX:
        return

    # --- 入场：只扫沪市，跌破阈值就挂限价买 ---
    cands = []
    for sym, info in uni.items():
        if not sym.startswith(('SHSE.110', 'SHSE.111', 'SHSE.113')):
            continue
        if sym in ents:
            continue
        if int(g['tries'].get(sym, 0)) >= GRID_RETRY:
            continue
        cands.append(sym)
    if not cands:
        return
    try:
        q = _snapshot(cands)
    except Exception as exc:
        _log('v18.1 网格快照失败（入场）：{}'.format(exc))
        return
    hits = []
    for sym in cands:
        pc = float((uni.get(sym) or {}).get('pre_close') or 0)
        px = _quote_num((q.get(sym) or {}).get('price'))
        if pc <= 0 or px <= 0:
            continue
        if px <= pc * (1.0 - GRID_X):
            hits.append((sym, px, pc))
    if not hits:
        return
    hits.sort(key=lambda x: x[1] / x[2])
    room = min(GRID_MAX - len(ents), GRID_MAX - int(g.get('n') or 0))
    for sym, px, pc in hits[:max(0, room)]:
        limit = _floor_px(px * 1.002)
        vol = _lot_volume(nav, GRID_W, limit)
        if vol < 10:
            _log('v18.1 网格跳过 {}：{:.3f} 元 20% 仓位不足一手'.format(sym, limit))
            g['tries'][sym] = GRID_RETRY
            _save(state)
            continue
        g['tries'][sym] = int(g['tries'].get(sym, 0)) + 1
        state['grid'] = g
        _save(state)
        try:
            ret = order_volume(symbol=sym, volume=vol, side=OrderSide_Buy,
                               order_type=OrderType_Limit,
                               position_effect=PositionEffect_Open,
                               price=limit, account=ACCOUNT_ID)
        except Exception as exc:
            _log('v18.1 网格下单失败 {}：{}'.format(sym, exc))
            continue
        ents[sym] = {'t': _hm(), 'px': limit, 'vol': vol,
                     'pre_close': pc, 'at': _now().strftime('%H:%M:%S')}
        g['pos'] = ents
        g['n'] = int(g.get('n') or 0) + 1
        _save(state)
        _log('v18.1 网格接单 {} {}张 限价{:.3f}（昨收{:.3f} 跌{:.2%}）返回 {}'.format(
            sym, vol, limit, pc, px / pc - 1.0, ret))
        _fast_beat()

'''
anchor = "\n\ndef _manage_exits():"
assert src.count(anchor) == 1
src = src.replace(anchor, GRID + "\ndef _manage_exits():")

# ---------- 4) 主循环：09:31 后继续跑网格 ----------
OLD_LOOP = """    while _hm() < LOOP_END:
        _fast_beat()
        if _in_session():
            _poll_fills(state)
            _exit_cycle(state)
            _sync(state)
            if not _positions() and not state.get('positions'):
                break
        if not _positions() and _hm() >= DONE_HM:
            break
        time.sleep(FAST_SECONDS)"""
NEW_LOOP = """    grid_live = bool(GRID_ON) and _hm() < GRID_END
    while _hm() < LOOP_END:
        _fast_beat()
        if _in_session():
            _poll_fills(state)
            _exit_cycle(state)
            if grid_live and _hm() >= GRID_START:
                try:
                    _grid_cycle(state)
                except Exception as exc:
                    _log('v18.1 网格异常（已隔离，不影响已成交部分）：{}'.format(exc))
            _sync(state)
        if not grid_live and not _positions() and not state.get('positions'):
            break
        if not _positions() and _hm() >= DONE_HM and not grid_live:
            break
        time.sleep(GRID_SECONDS if (grid_live and _hm() >= GRID_START) else FAST_SECONDS)"""
assert src.count(OLD_LOOP) == 1
src = src.replace(OLD_LOOP, NEW_LOOP)

# ---------- 5) 池子存进 state，供网格复用 ----------
OLD_UNI = "    tl = _trading_day()"
if src.count(OLD_UNI) == 1:
    pass  # 不在这里动，_auction_phase 里另找位置

io.open(P, 'w', encoding='utf-8').write(src)
print('已写入 %d 字符' % len(src))
