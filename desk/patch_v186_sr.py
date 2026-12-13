# -*- coding: utf-8 -*-
"""v18.6 补丁：关掉做市（真盘口实测负期望），改为异动反转观察模块。

依据（140 万条真实 3 秒五档快照，60 只 × 5 日）：
  1. 吃卖一买、砸买一卖，任意持有期均值 -5.3 ~ -5.9bp；沪市往返佣金再 -4bp。
  2. 12 个盘口特征对未来 3/9/30/60 秒的最大预测力仅 1bp，价差成本 8~10bp。
  3. 被动挂单做市：净 -7.58bp/轮，t=-59.84；价差赚 4.4bp，逆向选择亏 8bp。
  4. 三种成交判据（价≤买价 / 价击穿买价 / 排队）结论一致，全部显著为负。
"""
import ast
import io
import re

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'

with io.open(P, 'r', encoding='utf-8') as fh:
    src = fh.read()

orig = src

# ---------- 1. 关掉做市 ----------
old = "MM_ON = True\n"
new = ("""MM_ON = False               # v18.6 关闭：真 3 秒盘口实测净 -7.58bp/轮（t=-59.84）。
#                            价差只赚 4.4bp，逆向选择亏 8bp；三种成交判据结论一致。
#                            想重启必须先在 logs/mm_rounds.jsonl 看到 20 天正账本。
""")
assert src.count(old) == 1, 'MM_ON 定位失败'
src = src.replace(old, new, 1)

# ---------- 2. 插入 SR 常量 ----------
anchor = "PLAN_B_CANCEL = 9 * 3600 + 30 * 60 + 50   # Plan B 的单子给 48 秒成交时间\n"
sr_const = '''PLAN_B_CANCEL = 9 * 3600 + 30 * 60 + 50   # Plan B 的单子给 48 秒成交时间

# ---- v18.6 异动反转（SR）：只在极端急拉时先卖持仓、回落买回 ----
# 依据：单次 3 秒涨幅 ≥120bp 的事件，60 秒后先卖后买毛 +71.8bp、净 +67.8bp、
#       t=+3.39、胜率 74.2%（n=31，60 只×5 日）。样本尚不足以上实盘，
#       先用观察模式把 20 个交易日的信号与假设盈亏记下来，够 100 次再开单。
SR_ON = True                # 观察模式：只记录信号，不下单（SR_LIVE 才发单）
SR_LIVE = False             # 实盘开关。开之前必须有 ≥100 次正期望的观察账本
SR_SPIKE_BP = 120.0         # 单次 3 秒涨幅门槛（bp）。100 只有 +10.9bp，120 才到 +67.8bp
SR_WINDOW = 3.0             # 涨幅观测窗口（秒），对齐交易所 3 秒快照网格
SR_BUYBACK = 0.010          # 卖价下方 1% 挂回；60 秒不回就按市价认账
SR_TIMEOUT = 60.0
SR_START = 9 * 60 + 31
SR_END = 14 * 60 + 50
SR_BOOK = os.path.join(LOG_DIR, 'sr_signals.jsonl')
'''
assert src.count(anchor) == 1, 'PLAN_B_CANCEL 定位失败'
src = src.replace(anchor, sr_const, 1)


# ---------- 3. 插入 SR 函数 ----------
SR_CODE = '''
# ==================== v18.6 异动反转（SR） ====================
_SR_HIST = {}      # sym -> [(ts, price)]，只留 SR_WINDOW+1 秒
_SR_PEND = {}      # sym -> 已卖出、等回落的记录


def _sr_log(rec):
    """一行一条信号/结算，判 SR 去留的唯一依据。"""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(SR_BOOK, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + '\\n')
    except Exception as exc:
        _log('SR 写账本失败：{}'.format(exc))


def _sr_cycle(state):
    """0.3 秒一轮。只看已持仓券：涨到门槛就先卖，回落买回。

    观察模式（SR_LIVE=False）下不发任何委托，只把"如果真做会怎样"记进
    sr_signals.jsonl，避免用不足的样本去实盘交学费。
    """
    if not SR_ON or state.get('halt'):
        return
    if not (SR_START <= _hm() < SR_END):
        return
    pos = _positions()
    now = time.time()

    # --- 先结算已卖出的：够便宜就买回，超时就按市价认账 ---
    for sym in list(_SR_PEND):
        rec = _SR_PEND[sym]
        q = _snapshot([sym]).get(sym) or {}
        bp, ap = _book(q)
        bp = _quote_num(bp)
        if bp <= 0:
            continue
        target = rec['sell'] * (1.0 - SR_BUYBACK)
        done = None
        if bp <= target:
            done = ('buyback', bp)
        elif now - rec['t'] >= SR_TIMEOUT:
            done = ('timeout', _quote_num(ap) or bp)
        if not done:
            continue
        why, buy = done
        pnl = (rec['sell'] / buy - 1) * 1e4 if buy > 0 else 0.0
        _sr_log({'kind': 'close', 'sym': sym, 't': _now().strftime('%H:%M:%S'),
                 'spike_bp': round(rec['spike'], 1), 'sell': rec['sell'],
                 'buy': round(buy, 3), 'why': why, 'hold_sec': round(now - rec['t'], 1),
                 'net_bp': round(pnl - 4.0, 2), 'live': bool(SR_LIVE)})
        del _SR_PEND[sym]

    if not pos:
        return

    syms = list(pos.keys())
    snap = _snapshot(syms)
    for sym in syms:
        q = snap.get(sym) or {}
        bp, ap = _book(q)
        px = _quote_num(q.get('price')) or _quote_num(bp)
        if px <= 0 or sym in _SR_PEND:
            continue
        h = _SR_HIST.setdefault(sym, [])
        h.append((now, px))
        while h and now - h[0][0] > SR_WINDOW + 1.0:
            h.pop(0)
        ref = None
        for t0, p0 in h:
            if now - t0 >= SR_WINDOW:
                ref = p0
                break
        if ref is None or ref <= 0:
            continue
        chg = (px / ref - 1.0) * 1e4
        if chg < SR_SPIKE_BP:
            continue
        avail = _quote_num(pos[sym].get('volume'))
        sell_px = _quote_num(bp)
        if avail <= 0 or sell_px <= 0:
            continue
        _SR_PEND[sym] = {'t': now, 'sell': sell_px, 'spike': chg}
        _sr_log({'kind': 'spike', 'sym': sym, 't': _now().strftime('%H:%M:%S'),
                 'spike_bp': round(chg, 1), 'ref': ref, 'sell': sell_px,
                 'qty': avail, 'live': bool(SR_LIVE)})
        _log('SR {} 3秒 +{:.0f}bp，{}卖 {} 张'.format(
            sym, chg, '' if SR_LIVE else '(观察)不', int(avail)))
        if SR_LIVE:
            try:
                _sell(sym, int(avail), sell_px, state, 'sr_spike')
            except Exception as exc:
                _log('SR 卖出失败 {}：{}'.format(sym, exc))


'''
mi = src.index('def init(')
src = src[:mi] + SR_CODE.lstrip('\n') + src[mi:]

# ---------- 4. 主循环挂钩 ----------
old_call = """            if MM_ON:
                try:
                    _mm_cycle(state)
                except Exception as exc:
                    _log('v18.4 做市异常（已隔离，不影响 A/B 段）：{}'.format(exc))
"""
new_call = old_call + """            if SR_ON:
                try:
                    _sr_cycle(state)
                except Exception as exc:
                    _log('v18.6 异动反转异常（已隔离）：{}'.format(exc))
"""
assert src.count(old_call) == 1, 'MM 调用点定位失败'
src = src.replace(old_call, new_call, 1)

# 快速轮询条件：SR 在观察模式下也要维持 0.3 秒，否则抓不到 3 秒异动
old_sleep = "        if MM_ON and MM_START <= _hm() < MM_END and not state.get('halt'):"
new_sleep = "        if (MM_ON or SR_ON) and MM_START <= _hm() < MM_END and not state.get('halt'):"
assert src.count(old_sleep) == 1, '轮询条件定位失败'
src = src.replace(old_sleep, new_sleep, 1)

# 早退条件：SR 开着就守到收盘，不因为空仓提前退场
old_quit = "        if (not grid_live and not MM_ON and not _positions()"
new_quit = "        if (not grid_live and not MM_ON and not SR_ON and not _positions()"
assert src.count(old_quit) == 1, '早退条件定位失败'
src = src.replace(old_quit, new_quit, 1)

# ---------- 5. 版本号 ----------
src = src.replace("TAG = '***ST-v18.5'", "TAG = '***ST-v18.6'", 1)

ast.parse(src)
with io.open(P, 'w', encoding='utf-8') as fh:
    fh.write(src)

print('已写入 %s' % P)
print('字符数 %d → %d' % (len(orig), len(src)))
print('TAG v18.6：%s' % ("TAG = '***ST-v18.6'" in src))
print('MM_ON=False：%s' % ('MM_ON = False' in src))
print('SR 函数：%s' % ('def _sr_cycle' in src))
