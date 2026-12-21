# -*- coding: utf-8 -*-
"""v19.1 加固：开盘价锚必须与现价同量级，防止行情返回上一日 open 或脏值时静默压错限价。"""
import ast
import io

M = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
s = io.open(M, encoding="utf-8").read()

old = ("        o_px = _quote_num(q.get('open'))\n"
       "        if o_px > 0:\n"
       "            opens[sym] = o_px\n")
new = ("        o_px = _quote_num(q.get('open'))\n"
       "        # 开盘价必须与现价同量级：行情偶发返回上一日 open 或脏值，\n"
       "        # 拿错锚会把限价压到市价之下（永不成交）或抬到天上（等于没上锚）。\n"
       "        # 2026-12-11 审计日志 249/249 有 open，但 09:23 已有临时值，故加量级校验。\n"
       "        if o_px > 0 and px > 0 and 0.5 * px <= o_px <= 2.0 * px:\n"
       "            opens[sym] = o_px\n")
assert s.count(old) == 1
s = s.replace(old, new, 1)
ast.parse(s)
io.open(M, "w", encoding="utf-8", newline="\n").write(s)
print("main.py 开盘价锚已加量级校验")
