# -*- coding: utf-8 -*-
"""把 v17.3 改成 v18.0：09:25 看开盘价 → 09:30 买入 → 09:31 卖出。

改动四处：
  1) 时间常量：SEND_AT 09:23:30 → 09:25:05（轮询开盘价）；CANCEL_AT 09:25:03 → 09:30:20（撤残余）
  2) _sizing：核心4+卫星10 → 单层 6 只等权 15%
  3) _plan：不再用 09:23:30 的伪指示价，改用 09:25 真实开盘价，按低开深度排序
  4) _auction_phase：插入"等开盘价落地"的轮询，读不到就当日不做
"""
import io
import re
import sys

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()
orig_len = len(src)

# ---------- 1. 时间常量 ----------
old_const = """SEND_AT = 9 * 3600 + 23 * 60 + 30
SEND_LAST = 9 * 3600 + 24 * 60 + 45
CANCEL_AT = 9 * 3600 + 25 * 60 + 3
CANCEL_LAST = 9 * 3600 + 29 * 60 + 50"""
new_const = """# v18.0 时点：09:25:05 起等竞价开盘价落地 → 09:29:5x 报单 → 09:30:00 成交 → 09:31 卖
SEND_AT = 9 * 3600 + 25 * 60 + 5
SEND_LAST = 9 * 3600 + 30 * 60
CANCEL_AT = 9 * 3600 + 30 * 60 + 20
CANCEL_LAST = 9 * 3600 + 30 * 60 + 50
OPEN_READY_MIN = 20          # 至少 20 只出现非零跳空，才认开盘价已落地
BUY_BUFFER = 0.005           # 限价 = 开盘参考价 × 1.005（保证成交，成交价仍由市场定）
ORDERS = 6                   # v18.0 单层 6 只
ORDER_W = 0.15               # 每只 15%，合计 90%"""
assert old_const in src, '常量块没找到'
src = src.replace(old_const, new_const, 1)

# ---------- 2. TAG ----------
src = src.replace("TAG = '***ST-v17.3'", "TAG = '***ST-v18.0'", 1)

# ---------- 3. _sizing ----------
i0 = src.index('def _sizing(nav):')
i1 = src.index('def _rank_cands(rows, uni):')
new_sizing = '''def _sizing(nav):
    """v18.0：单层 6 只、等权 15%、总敞口 90%。

    依据（109 日、317 只、09:30 开盘价买入、09:31 卖出、真实费率、滑点 10bp/笔）：
      N=6  日均 +0.2775%、年化 +96.6%、t=4.65、回撤 -2.32%、日均 4.6 笔
      N=8  年化 +86.3%    N=14 年化 +69.6%
    只做沪市对照：N=4 +86.2%、N=6 +76.3%（深市在 1‰ 费率下拖后腿，谈成万0.5 后
    沪深 N=6 可到 +160.6%/t=6.57，届时无需改代码，费率降了自然享受）。

    为什么不再是核心+卫星：v18.0 的入选条件（当日低开 ≤-0.8%）本身就是强筛选，
    命中数日均只有 5~6 只，没有"第 5 名之后"的稀释问题，分成两层反而摊薄。
    """
    if nav <= 0:
        return ORDERS, ORDER_W, MAX_EXPOSURE
    if nav * ORDER_W >= SMALL_ORDER:
        return ORDERS, ORDER_W, MAX_EXPOSURE
    return 3, 0.20, 0.60


'''
src = src[:i0] + new_sizing + src[i1:]

# ---------- 4. _plan ----------
i0 = src.index('def _plan(uni, quotes, max_orders=None, weight=None):')
i1 = src.index('def _side_of(row):')
new_plan = '''def _plan(uni, quotes, max_orders=None, weight=None):
    """v18.0：不再预测低开，直接读 09:25 集合竞价定出的开盘价。

    为什么必须换（2026-12-11 实盘证据）：
      09:23:30 时行情里的 price 字段 249/249 全部等于昨收，不是竞价参考价；
      拿它算跳空恒等于 0，于是每只都进不了 [-6%, -0.8%] 的闸门，
      策略永远掉进兜底分支。用 bid/ask 中价救也救不了：
      与 09:25 真实开盘跳空的相关性只有 -0.007（MAE 0.33%）。

    09:25:00 竞价结束，开盘价即为事实。选券、09:30:00 下单，成交价与竞价价一致
    （109 日实测位移 0.000bp）。这不是猜测，是看已经发生的事。

    选券：gap = 现价/昨收 - 1 落在 [GAP_LO, GAP_HI]，按 gap 从低到高（跌最深优先）
    限价：参考价 × (1+BUY_BUFFER)，只为保证成交；成交价由市场决定，不会按限价成交
    """
    max_orders = ORDERS if max_orders is None else int(max_orders)
    ind, pxs = {}, {}
    for sym, u in uni.items():
        q = quotes.get(sym) or {}
        px = _quote_num(q.get('price'))
        pc = _quote_num(u.get('pre_close'))
        if px > 0 and pc > 0:
            ind[sym] = px / pc - 1.0
            pxs[sym] = px
    rows = [(sym, g) for sym, g in ind.items() if GAP_LO <= g <= GAP_HI]
    rows.sort(key=lambda kv: kv[1])          # 跌最深优先
    picks = rows[:max_orders]
    if not picks:
        return 'empty', [], ind
    w = min(MAX_EXPOSURE / len(picks), MAX_W_SINGLE)
    plan = [(sym, _floor_px(pxs[sym] * (1.0 + BUY_BUFFER)), w) for sym, _g in picks]
    return 'open0930', plan, ind


'''
src = src[:i0] + new_plan + src[i1:]

# ---------- 5. 轮询开盘价 ----------
old_wait = """        while _sec() < SEND_AT:
            _fast_beat()
            time.sleep(0.2)
        nav0 = _nav()"""
new_wait = """        while _sec() < SEND_AT:
            _fast_beat()
            time.sleep(0.2)
        # v18.0：等竞价开盘价落地。09:25:00 定盘，行情推送有延迟，轮询到
        # 至少 OPEN_READY_MIN 只出现非零跳空再动手；到 09:29:45 还没落地，当日不做。
        ready = 0
        while _sec() < SEND_LAST - 15:
            _fast_beat()
            probe = _snapshot(list(uni.keys())) if uni else {}
            moved = 0
            for _s, _q in (probe or {}).items():
                _p = _quote_num((_q or {}).get('price'))
                _pc = _quote_num((uni.get(_s) or {}).get('pre_close'))
                if _p > 0 and _pc > 0 and abs(_p / _pc - 1.0) > 0.001:
                    moved += 1
            if moved >= OPEN_READY_MIN:
                ready = moved
                break
            time.sleep(1.0)
        if ready <= 0:
            state['auction'] = {'date': today, 'done': True, 'skipped': 'noopen'}
            _save(state)
            _log('v18 开盘价一直没落地（09:29:45 前不足 {} 只跳空），今日不挂单'.format(
                OPEN_READY_MIN))
            return
        _log('v18 开盘价已落地 {} 只，开始选券'.format(ready))
        nav0 = _nav()"""
assert old_wait in src, '等待块没找到'
src = src.replace(old_wait, new_wait, 1)

io.open(P, 'w', encoding='utf-8').write(src)
print('改写完成：%d → %d 字符（%+d）' % (orig_len, len(src), len(src) - orig_len))
print('TAG:', re.search(r"^TAG = '([^']+)'", src, re.M).group(1))
print('ORDERS:', re.search(r'^ORDERS = (\d+)', src, re.M).group(1))
