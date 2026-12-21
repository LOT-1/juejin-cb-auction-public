# -*- coding: utf-8 -*-
"""v18.3：把持有期从 1 分钟拉长到上午收盘，并剔除"昨日大跌"的接飞刀。

三项改动，全部有 109 日分钟样本支撑：
  1. 加 RET1 过滤：今日低开但昨日跌超 5% 的券不接（单笔 -41bp、t=-3.37），
     剔除后 A 段年化 104.1% → 119.2%，回撤 -1.91% → -1.44%，笔数只少 0.7 只/日。
  2. 持有期 09:31 → 11:24，卖出窗口 11:24-11:29 跑完。
     持有期曲线：1 分钟 +21.9bp、10 分钟 +35.8bp、60 分钟 +63.3bp、120 分钟 +77.9bp，
     到 13:00 掉回 +58.4bp、收盘 +54.4bp——反转在上午走完，午后还钱。
     时点平台：110/115/120/125 分钟 = 235.0/253.5/254.9/220.7%，不是孤立尖峰。
  3. 触价网从 09:35 挪到 13:05，避免和 A 段 90% 的仓位抢资金；
     午后段 1.3 笔/日、单笔 +5.24bp、年化 +3.3%，聊胜于无但为正。
"""
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()
orig = src
bak = P + '.bak_20261211_v183pre'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

reps = [
 ("TAG = '***ST-v18.2'", "TAG = '***ST-v18.3'"),

 ("EXIT_HM = 9 * 60 + 31     # v17.0：09:45 → 09:31。这是本轮的第二个修正。",
  "EXIT_HM = 11 * 60 + 24    # v18.3：09:31 → 11:24。反转在上午走完，午后还钱。"),

 ("DONE_HM = 9 * 60 + 31       # v18.1：09:31 平完仓即收工，后续交给全天触价网",
  "DONE_HM = 11 * 60 + 29       # v18.3：11:29 平完仓，下午交给触价网"),

 ("GRID_START = 9 * 60 + 35", "GRID_START = 13 * 60 + 5     # v18.3：09:35 → 13:05，避开 A 段占用"),

 # 缓存加 ret1，版本 14 → 15
 ("            and int(cache.get('version') or 0) >= 14):",
  "            and int(cache.get('version') or 0) >= 15):"),
 ("            'mom5': float(c[-1] / c[-6] - 1.0) if len(c) >= 6 and c[-6] > 0 else 0.0,",
  "            'mom5': float(c[-1] / c[-6] - 1.0) if len(c) >= 6 and c[-6] > 0 else 0.0,\n"
  "            'ret1': float(c[-1] / c[-2] - 1.0) if len(c) >= 2 and c[-2] > 0 else 0.0,"),
 ("            'date': _today(), 'version': 14, 'rows': rows,",
  "            'date': _today(), 'version': 15, 'rows': rows,"),

 # 池子带上 ret1
 ("""            uni[sym] = {'pre_close': pc, 'amt20': float(r.get('amt20') or 0),
                        'mom5': float(r.get('mom5') or 0.0)}""",
  """            uni[sym] = {'pre_close': pc, 'amt20': float(r.get('amt20') or 0),
                        'mom5': float(r.get('mom5') or 0.0),
                        'ret1': float(r.get('ret1') or 0.0)}"""),

 # 闸门加 ret1
 ("""    rows = [(sym, g) for sym, g in ind.items()
            if GAP_LO - 1e-9 <= g <= GAP_HI + 1e-9]""",
  """    # v18.3：今日低开但昨日暴跌的券不接。昨日跌>5% 那档单笔 -41.37bp（t=-3.37、
    # 胜率 37.4%），是"接飞刀"而非"洗盘"；剔除后年化 104.1%→119.2%、回撤减三成，
    # 只少 0.7 只/日。昨日收红的反而最猛（+28.82bp），但只做收红会把笔数砍到 4.9 只，
    # 与频率诉求冲突，所以只做减法不做加法。
    rows = [(sym, g) for sym, g in ind.items()
            if GAP_LO - 1e-9 <= g <= GAP_HI + 1e-9
            and float((uni.get(sym) or {}).get('ret1') or 0.0) > RET1_FLOOR]"""),

 ("GAP_HI = -0.006            # v18.2：上沿 -0.8%→-0.6%。费率降万0.5后，笔数从 4.6 升到 13.7。",
  "GAP_HI = -0.006            # v18.2：上沿 -0.8%→-0.6%。费率降万0.5后，笔数从 4.6 升到 13.7。\n"
  "RET1_FLOOR = -0.05         # v18.3：昨日涨跌低于 -5% 一律不接（接飞刀档，单笔 -41bp）"),
]

for a, b in reps:
    if src.count(a) != 1:
        raise SystemExit('匹配失败(%d 次): %s' % (src.count(a), a[:70]))
    src = src.replace(a, b)

io.open(P, 'w', encoding='utf-8', newline='\n').write(src)
print('写入 %d 字符（原 %d）' % (len(src), len(orig)))

import ast
ast.parse(src)
print('AST 通过')
for k in ('***ST-v18.3', 'RET1_FLOOR', "EXIT_HM = 11 * 60 + 24", "'ret1'", 'GRID_START = 13 * 60 + 5'):
    print('  %-24s %s' % (k, '✓' if k in src else '✗'))
