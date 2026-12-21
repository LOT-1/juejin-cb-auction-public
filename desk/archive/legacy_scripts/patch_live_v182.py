# -*- coding: utf-8 -*-
"""把 02 盘的 tag / 描述同步到 v18.2（万0.5 口径）。"""
import io
import os
import shutil

P = r'C:\Users\user\掘金\live_accounts.py'
src = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v182'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

desc = ('高频转债 v18.2（万0.5 费率版，09:22 一个进程管到 14:40，全天不空转）。'
        'A 段：09:25 读竞价开盘价 → 09:30 买入 → 09:31 全平。选券：开盘价相对昨收低开 -6%~-0.6%，'
        '按跳空深度排序封顶 30 只；仓位 90%/n 自适应等权（100 万本金单笔约 5.8 万）、单票≤35%；'
        '限价=开盘价×1.005；09:30:20 撤残余；读不到开盘价当日 A 段不做，绝不兜底。'
        'B 段：09:35-14:40 全天挂触价网，沪深全扫（v18.1 只做沪市是因为深市 1‰ 费率把利润吃干，万0.5 后深市每笔仍 +26bp），'
        '现价跌破昨收 -5.5% 就接，单笔 20% 仓位、持 10 分钟、-6% 止损、日内最多 3 笔、同券最多试 2 次，14:40 全部强平。'
        '两段共用 -2.5% 日亏熔断；B 段整段 try/except 隔离。'
        '回测（109 日、310 只、万0.5 往返 1bp + 10bp 滑点）：A 段日均 13.7 笔、日均 +0.2941%、年化 +104.1%、t=5.52、回撤 -1.91%；'
        'B 段日均 2.0 笔、单笔净 +26.4bp、年化 +29.7%、t=2.15、回撤 -3.02%；'
        '合计日均 15.7 笔、年化 +164.6%、t=5.36、回撤 -3.41%，逐月全正（+14.83 / +9.88 / +6.47 / +5.01 / +5.61 / +1.10）。'
        '对比 v18.1（旧费率、6 只）：5.2 笔/日、年化 +152.7%。费率降下来以后，频率几乎免费，只数 6→30 而年化不降反升。')

cyc = ('09:22 起进程待命 → 09:25:05 轮询竞价开盘价 → 09:29:5x 报单（最多 30 单）→ 09:30:00 成交 → 09:31 全平（A 段收工）'
       '→ 09:35 起转全天触价网，每 15 秒扫一遍沪深转债，跌破昨收 -5.5% 即挂单，持 10 分钟 → 14:40 强平收网 → 14:45 风控巡检')

reps = [
 ("tag='***ST-v18.1',", "tag='***ST-v18.2',"),
]
for a, b in reps:
    if src.count(a) != 1:
        raise SystemExit('匹配失败(%d): %s' % (src.count(a), a))
    src = src.replace(a, b)

# 替换 strategy= 与 cycle= 两条整行
out = []
done = 0
for ln in src.split('\n'):
    st = ln.strip()
    if st.startswith("strategy='高频转债 v18.1"):
        indent = ln[:len(ln) - len(ln.lstrip())]
        out.append(indent + 'strategy=' + repr(desc).replace("'", "'", 1) + ',')
        done += 1
        continue
    if st.startswith("cycle='09:22 起进程待命"):
        indent = ln[:len(ln) - len(ln.lstrip())]
        out.append(indent + 'cycle=' + repr(cyc) + ',')
        done += 1
        continue
    out.append(ln)

if done != 2:
    raise SystemExit('只替换了 %d 行' % done)
src = '\n'.join(out)

import ast
ast.parse(src)
io.open(P, 'w', encoding='utf-8', newline='\n').write(src)
print('写入成功，AST 通过')

import importlib.util
spec = importlib.util.spec_from_file_location('la', P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
a2 = [a for a in mod.ACCOUNTS if a['key'] == '02'][0]
print('tag =', a2['tag'])
print('timetable =', a2['timetable'])
print('描述长度 =', len(a2['strategy']))
