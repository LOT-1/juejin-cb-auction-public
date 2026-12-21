# -*- coding: utf-8 -*-
"""把 live_accounts.py 里 02 的 tag/描述/时刻表同步到 v18.0。"""
import io
import re

P = r'C:\Users\user\掘金\live_accounts.py'
src = io.open(P, encoding='utf-8').read()

STRAT = ('高频转债 v18.0（09:25 看竞价开盘价 → 09:30 买入 → 09:31 卖出；'
         '6 只 × 15%，总敞口 90%，单票硬顶 35%；'
         '选券：开盘价相对昨收低开 -6%~-0.8%，按低开深度从低到高取前 6 只；'
         '限价 = 开盘参考价 × 1.005，只为保证成交、成交价仍由市场决定；'
         '09:30:20 撤掉残余未成交单；-6% 灾难闸 · 日亏 2.5% 熔断；'
         '池子 340 只、价格 90-250、昨日振幅≤20%、20 日均额≥2000 万；'
         '读不到开盘价（09:29:45 前不足 20 只跳出）当日不做，绝不兜底买最活跃券。'
         '回测（109 日、317 只、真实费率、滑点 10bp）：日均 +0.2775%、年化 +96.6%、'
         't=4.65、回撤 -2.32%、日均 4.6 笔；深市谈到万0.5 后同参数年化 +160.6%、t=6.57。'
         '为什么换：v17.x 在 09:23:30 读指示价，实测 price 字段 249/249 恒等于昨收，'
         '跳空恒为 0，永远掉进兜底；12-11 实盘 8 单 0 成交、净值三天未动，'
         '其中 3 单限价高于开盘价仍未成交，证明竞价前挂单这条路在仿真柜台走不通）')

CYCLE = ('每交易日 09:22 起进程待命，09:25:05 轮询竞价开盘价，09:29:5x 报单，'
         '09:30:00 成交，09:31 全平，09:30:20 撤残余；当日不再有可交易时点')

assert "'" not in STRAT and "'" not in CYCLE, '描述里不能有单引号'

m = re.search(r"(name='\*\*\*ST'.*?tag=)'([^']*)'", src, re.S)
assert m, 'tag 没找到'
src = src[:m.start(2)] + '***ST-v18.0' + src[m.end(2):]

m = re.search(r"(name='\*\*\*ST'.*?strategy=)'([^']*)'", src, re.S)
assert m, 'strategy 没找到'
src = src[:m.start(2)] + STRAT + src[m.end(2):]

m = re.search(r"(name='\*\*\*ST'.*?cycle=)'([^']*)'", src, re.S)
assert m, 'cycle 没找到'
src = src[:m.start(2)] + CYCLE + src[m.end(2):]

old_tt = "[(9, 22, 'auction'), (9, 35, 'algo'), (13, 5, 'algo'), (14, 45, 'risk')]"
if old_tt in src:
    src = src.replace(old_tt, "[(9, 22, 'auction'), (9, 35, 'algo'), (14, 45, 'risk')]")
    print('时刻表已去掉 13:05 空转档')

io.open(P, 'w', encoding='utf-8').write(src)
print('已写入')
