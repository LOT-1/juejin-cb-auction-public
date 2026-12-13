# -*- coding: utf-8 -*-
import io

P = r'C:\Users\user\掘金\live_accounts.py'
s = io.open(P, encoding='utf-8').read()
s = s.replace("tag='***ST-v18.6'", "tag='***ST-v18.7'")

NOTE = (
    '【v18.7 日内T0增厚换触发】把 SR 的触发从「3 秒急拉 120bp」换成「日内累计涨幅 400bp，只做沪市」。'
    '依据是 109 日、317 只、7,284,074 根分钟 bar 的去重回测：'
    '沪市持仓券日内涨幅（相对成本）≥400bp 时先卖、30 分钟后买回，n=1215 次、日均 11.4 笔、'
    '单笔净 +13.28bp、t=+2.02、胜率 55.3%，按单券 4.5% 仓位折算对组合年化贡献 +18.5%；'
    '门槛降到 300bp 笔数翻到 19.6 笔但单笔只剩 +8.23bp（t=1.87）。'
    '深市同一规则毛 +17.35bp，扣 20bp 往返后 −2.65bp，所以 SR_ONLY_SH=True，等费率谈到万0.5 再放开。'
    '老触发（3 秒急拉）样本只有 31 次、12-10 单日均 −17.1bp，已弃用。'
    'SR_TIMEOUT=1800 固定 30 分钟买回，SR_END=11:20 保证收回后再走 A 段 11:24 清仓。'
    'SR_LIVE 仍为 False：周一先跑一天真账本，和回测对得上再打开实盘。'
)
assert '【费率门槛，按市场分别算】' in s
s = s.replace('【费率门槛，按市场分别算】', NOTE + '【费率门槛，按市场分别算】', 1)
io.open(P, 'w', encoding='utf-8', newline='').write(s)
print('tag:', "tag='***ST-v18.7'" in s, '| note:', 'v18.7 日内T0增厚换触发' in s)
