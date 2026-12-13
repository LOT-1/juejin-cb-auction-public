# -*- coding: utf-8 -*-
"""v18.7：把 SR 的触发从"3 秒急拉 120bp"换成"日内累计涨幅 400bp，只做沪市"。

依据（109 日、317 只、7,284,074 根分钟 bar）：
    沪市持仓券日内涨幅（相对当日首个价位）≥400bp 时先卖、30 分钟后买回：
    n=1215 事件、日均 11.4 笔、单笔净 +13.28bp、t=+2.02、胜率 55.3%，
    按单券 4.5% 仓位折算，对组合年化贡献 +18.5%。
    深市同一规则毛 +17.35bp，扣 20bp 往返后为 −2.65bp，故只做沪市，等费率降到万0.5 再放开。
    3 秒急拉 120bp 的老触发样本只有 31 次，弃用。
"""
import ast
import io

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()
orig = src

old_const = """SR_SPIKE_BP = 120.0         # 单次 3 秒涨幅门槛（bp）。100 只有 +10.9bp，120 才到 +67.8bp
SR_WINDOW = 3.0             # 涨幅观测窗口（秒），对齐交易所 3 秒快照网格
SR_BUYBACK = 0.010          # 卖价下方 1% 挂回；60 秒不回就按市价认账
SR_TIMEOUT = 60.0
SR_START = 9 * 60 + 31
SR_END = 14 * 60 + 50"""
new_const = """SR_GAIN_BP = 400.0          # v18.7：日内累计涨幅门槛（相对持仓成本）。109 日实测：
#                             沪市 ≥400bp 有 1215 次，净 +13.28bp、t=+2.02、日均 11.4 笔。
#                             ≥300bp 笔数翻倍到 19.6 但单笔只有 +8.23bp（t=1.87）。
SR_ONLY_SH = True           # 只做沪市：深市同一规则毛 +17.35bp，扣 20bp 往返后 −2.65bp。
#                             券商把深市谈到万0.5 后改成 False 即可放开。
SR_BUYBACK = 0.010          # 卖价下方 1% 提前买回
SR_TIMEOUT = 1800.0         # 30 分钟没跌到 -1% 就按市价买回（这是回测口径）
SR_START = 9 * 60 + 31
SR_END = 11 * 60 + 20       # 11:20 前必须收回，否则和 A 段 11:24 清仓撞车"""
assert src.count(old_const) == 1, 'SR 常量块定位失败'
src = src.replace(old_const, new_const, 1)

# ---- 替换 _sr_cycle 的触发段 ----
old_loop = """    syms = list(pos.keys())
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
            continue"""
new_loop = """    syms = list(pos.keys())
    snap = _snapshot(syms)
    for sym in syms:
        q = snap.get(sym) or {}
        bp, ap = _book(q)
        px = _quote_num(q.get('price')) or _quote_num(bp)
        if px <= 0 or sym in _SR_PEND:
            continue
        if SR_ONLY_SH and 'SZSE' in sym:
            continue
        # 持仓成本：柜台 vwap 优先，退到本地记录
        ref = _quote_num(pos.get('vwap')) or _quote_num(pos.get('price'))
        if ref <= 0:
            meta = (state.get('entry_meta') or {}).get(sym) or {}
            ref = _quote_num(meta.get('entry'))
        if ref <= 0:
            continue
        chg = (px / ref - 1.0) * 1e4
        if chg < SR_GAIN_BP:
            continue"""
assert src.count(old_loop) == 1, '起涨段定位失败'
src = src.replace(old_loop, new_loop, 1)

# 循环变量 pos 需要是单个持仓，不是整张表
src = src.replace("""    if not pos:
        return

    syms = list(pos.keys())
    snap = _snapshot(syms)
    for sym in syms:
        q = snap.get(sym) or {}""",
"""    if not pos:
        return

    syms = list(pos.keys())
    snap = _snapshot(syms)
    for sym in syms:
        pos_one = pos[sym]
        q = snap.get(sym) or {}""", 1)
src = src.replace("ref = _quote_num(pos.get('vwap')) or _quote_num(pos.get('price'))",
                  "ref = _quote_num(pos_one.get('vwap')) or _quote_num(pos_one.get('price'))", 1)

src = src.replace("avail = _quote_num(pos[sym].get('volume'))",
                  "avail = _quote_num(pos_one.get('volume'))", 1)

# ---- 日志字段与文案 ----
src = src.replace("""        _SR_PEND[sym] = {'t': now, 'sell': sell_px, 'spike': chg}
        _sr_log({'kind': 'spike', 'sym': sym, 't': _now().strftime('%H:%M:%S'),
                 'spike_bp': round(chg, 1), 'ref': ref, 'sell': sell_px,
                 'qty': avail, 'live': bool(SR_LIVE)})
        _log('SR {} 3秒 +{:.0f}bp，{}卖 {} 张'.format(
            sym, chg, '' if SR_LIVE else '(观察)不', int(avail)))""",
"""        _SR_PEND[sym] = {'t': now, 'sell': sell_px, 'spike': chg}
        _sr_log({'kind': 'spike', 'sym': sym, 't': _now().strftime('%H:%M:%S'),
                 'gain_bp': round(chg, 1), 'cost': ref, 'sell': sell_px,
                 'qty': avail, 'live': bool(SR_LIVE)})
        _log('SR {} 日内 +{:.0f}bp，{}卖 {} 张'.format(
            sym, chg, '' if SR_LIVE else '(观察)不', int(avail)))""", 1)

# 结算记录里的字段名同步
src = src.replace("'spike_bp': round(rec['spike'], 1)", "'gain_bp': round(rec['spike'], 1)", 1)

# _SR_HIST 不再需要
src = src.replace("_SR_HIST = {}      # sym -> [(ts, price)]，只留 SR_WINDOW+1 秒\n", "", 1)

# 版本号
src = src.replace("TAG = '***ST-v18.6'", "TAG = '***ST-v18.7'", 1)

ast.parse(src)
io.open(P, 'w', encoding='utf-8', newline='').write(src)
print('写入完成 %d -> %d' % (len(orig), len(src)))
for k in ('SR_GAIN_BP', 'SR_ONLY_SH', 'pos_one', "TAG = '***ST-v18.7'"):
    print('  %-14s %s' % (k, k in src))
