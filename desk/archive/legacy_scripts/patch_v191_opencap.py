# -*- coding: utf-8 -*-
"""v19.1：限价双锚（现价 + 开盘价上限），修正"现价已远离开盘时仍按现价上浮"的缺口。"""
import ast
import io

M = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
s = io.open(M, encoding="utf-8").read()

reps = [
    ("TAG = '***ST-v19.0'", "TAG = '***ST-v19.1'"),
    ("BUY_BUFFER = 0.005           # 限价 = 开盘参考价 × 1.005（保证成交，成交价仍由市场定）",
     "BUY_BUFFER = 0.005           # 限价 = 开盘参考价 × 1.005（保证成交，成交价仍由市场定）\n"
     "OPEN_CAP = 0.003             # v19.1：再以开盘价为锚，最多比开盘高 0.3%。回测按开盘价成交，\n"
     "                             #   实盘若已冲高 1%+ 仍追，等于买入回测从未验证过的价格"),
    ("    ind, pxs = {}, {}\n"
     "    for sym, u in uni.items():\n"
     "        q = quotes.get(sym) or {}\n"
     "        px = _quote_num(q.get('price'))\n"
     "        pc = _quote_num(u.get('pre_close'))\n"
     "        if px > 0 and pc > 0:",
     "    ind, pxs, opens = {}, {}, {}\n"
     "    for sym, u in uni.items():\n"
     "        q = quotes.get(sym) or {}\n"
     "        px = _quote_num(q.get('price'))\n"
     "        pc = _quote_num(u.get('pre_close'))\n"
     "        o_px = _quote_num(q.get('open'))\n"
     "        if o_px > 0:\n"
     "            opens[sym] = o_px\n"
     "        if px > 0 and pc > 0:"),
    ("    plan = [(sym, _floor_px(pxs[sym] * (1.0 + BUY_BUFFER)), w) for sym, _g in picks]",
     "    plan = []\n"
     "    for sym, _g in picks:\n"
     "        lim = pxs[sym] * (1.0 + BUY_BUFFER)\n"
     "        _o = opens.get(sym, 0.0)\n"
     "        if _o > 0:\n"
     "            lim = min(lim, _o * (1.0 + OPEN_CAP))\n"
     "        plan.append((sym, _floor_px(lim), w))"),
    ("    限价：参考价 × (1+BUY_BUFFER)，只为保证成交；成交价由市场决定，不会按限价成交",
     "    限价：min(现价 × (1+BUY_BUFFER), 开盘价 × (1+OPEN_CAP))。\n"
     "    v19.1 实测：09:30:05 的现价相对开盘价，p10 -56bp / p90 +74bp / 最大 +200bp。\n"
     "    若只锚现价，冲高 1.4% 的券会被按开盘价×1.019 买入，完全在回测样本之外；\n"
     "    以开盘价为上锚后，最多只付开盘价+30bp，成交口径与回测一致。"),
]
miss = []
for a, b in reps:
    if s.count(a) == 1:
        s = s.replace(a, b, 1)
    else:
        miss.append(a[:40])
if miss:
    raise SystemExit("main.py 未命中：%r" % miss)
ast.parse(s)
io.open(M, "w", encoding="utf-8", newline="\n").write(s)
print("main.py → v19.1")

L = r"C:\Users\user\掘金\live_accounts.py"
t = io.open(L, encoding="utf-8").read()
assert t.count("***ST-v19.0") >= 1
t = t.replace("***ST-v19.0", "***ST-v19.1")
ast.parse(t)
io.open(L, "w", encoding="utf-8", newline="\n").write(t)
print("live_accounts.py → v19.1")

A = r"C:\Users\user\掘金\desk\audit_all.py"
u = io.open(A, encoding="utf-8").read()
u = u.replace('"***ST-v19.0"', '"***ST-v19.1"')
ast.parse(u)
io.open(A, "w", encoding="utf-8", newline="\n").write(u)
print("audit_all.py 期望值已更新")
