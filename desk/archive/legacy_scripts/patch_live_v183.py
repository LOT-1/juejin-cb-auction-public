# -*- coding: utf-8 -*-
"""02 盘配置 → v18.3（持有到 11:24、剔除飞刀、午后触价网、加两个接管窗口）。"""
import io
import os
import shutil

P = r'C:\Users\user\掘金\live_accounts.py'
src = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v183'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

desc = ('高频转债 v18.3（万0.5 费率版，09:22 一个进程管到 14:55）。'
        'A 段：09:25 读竞价开盘价 → 09:30 买入 → 11:24-11:29 卖出。'
        '选券：开盘价相对昨收低开 -6%~-0.6%，且昨日涨跌不低于 -5%（接飞刀档单笔 -41bp、t=-3.37，一律不碰）；'
        '按跳空深度排序封顶 30 只；仓位 90%/n 自适应等权（100 万本金单笔约 6.6 万）、单票≤35%；'
        '限价=开盘价×1.005；09:30:20 撤残余；读不到开盘价当日 A 段不做，绝不兜底。'
        '持有期不是拍脑袋：109 日样本上 1 分钟 +21.9bp、10 分钟 +35.8bp、60 分钟 +63.3bp、120 分钟 +77.9bp，'
        '到 13:00 掉回 +58.4bp、收盘 +54.4bp——反转在上午走完，午后还钱；11:20/11:25/11:30 三个出场点是 235.0/253.5/254.9% 的平台，不是尖峰。'
        'B 段：13:05-14:40 挂触价网，沪深全扫，现价跌破昨收 -5.5% 就接，单笔 20%、持 10 分钟、-6% 止损、日内最多 3 笔、同券最多试 2 次，14:40 强平。'
        '两段共用 -2.5% 日亏熔断；B 段整段 try/except 隔离。'
        '回测（109 日、310 只、万0.5 往返 1bp + 10bp 滑点）：A 段日均 12.2 笔、日均 +0.3773%、年化 +176.6%、t=6.30、回撤 -2.33%；'
        'B 段日均 1.3 笔、年化 +3.3%；合计日均 13.5 笔、年化 +187.8%、t=6.00、回撤 -2.39%。'
        '对照 v18.2（09:31 平仓、不筛昨日）：13.1 笔、年化 +164.6%、回撤 -3.41%。')

cyc = ('09:22 起进程待命 → 09:25:05 轮询竞价开盘价 → 09:29:5x 报单（最多 30 单）→ 09:30:00 成交 → 持有 → 11:24 起卖出、11:29 前清空'
       '→ 11:30-13:00 空转 → 13:05 起触价网，每 15 秒扫一遍沪深转债，跌破昨收 -5.5% 即挂单，持 10 分钟 → 14:40 强平收网 → 14:55 退出')

reps = [
 ("tag='***ST-v18.2',", "tag='***ST-v18.3',"),
 ("timetable=[(9, 22, 'auction'), (9, 35, 'algo'), (14, 45, 'risk')],",
  "timetable=[(9, 22, 'auction'), (9, 35, 'algo'), (10, 30, 'algo'),\n"
  "                   (13, 10, 'algo'), (14, 45, 'risk')],"),
]
for a, b in reps:
    if src.count(a) != 1:
        raise SystemExit('匹配失败(%d): %s' % (src.count(a), a))
    src = src.replace(a, b)

out, done = [], []
for ln in src.split('\n'):
    st = ln.strip()
    indent = ln[:len(ln) - len(ln.lstrip())]
    if st.startswith("strategy='高频转债 v18.2"):
        out.append(indent + 'strategy=' + repr(desc) + ',')
        done.append('strategy')
        continue
    if st.startswith("cycle='09:22 起进程待命"):
        out.append(indent + 'cycle=' + repr(cyc) + ',')
        done.append('cycle')
        continue
    out.append(ln)

if len(done) != 2:
    raise SystemExit('只替换了 %s' % done)
src = '\n'.join(out)

import ast
ast.parse(src)
io.open(P, 'w', encoding='utf-8', newline='\n').write(src)
print('写入成功，AST 通过')

import re
import importlib.util
spec = importlib.util.spec_from_file_location('la', P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
a2 = [a for a in mod.ACCOUNTS if a['key'] == '02'][0]
mp = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
tag = re.search(r"^TAG\s*=\s*'([^']+)'", io.open(mp, encoding='utf-8').read(), re.M).group(1)
print('文件 TAG :', tag)
print('配置 tag :', a2['tag'])
print('一致性   :', 'OK' if tag == a2['tag'] else 'MISMATCH')
print('时刻表   :', a2['timetable'])
print('描述长度 :', len(a2['strategy']))
