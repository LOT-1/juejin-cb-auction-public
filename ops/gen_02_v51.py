# coding=utf-8
"""第五十一版：由 01 母本派生出 02 稳健盘，两份逻辑完全一致，只换身份与三组数。"""
import os
import py_compile
import re

SRC = r'C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py'
DST = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
LOGS = r'C:\Users\user\掘金\logs'

PAIRS = [
    ("ACCOUNT_ID = '00000008-0000-4000-8000-000000000008'",
     "ACCOUNT_ID = '00000005-0000-4000-8000-000000000005'"),
    ("TAG = '01进攻-ST'", "TAG = '02稳健-ST'"),
    (r"STATE_PATH = r'%s\reb_state_01.json'" % LOGS,
     r"STATE_PATH = r'%s\reb_state_02.json'" % LOGS),
    ("CORE_W = 0.30            # 核心仓位占比（进攻盘 30% 打底：证实卫星池挑不出可复现的 80%）",
     "CORE_W = 0.60            # 核心仓位占比（稳健盘六成打底）"),
    ("CORE_PARTS = (0.60, 0.15, 0.25)   # 核心内部：红利 / 国债 / 黄金",
     "CORE_PARTS = (0.80, 0.00, 0.20)   # 核心内部：红利 / 国债 / 黄金（稳健盘不要国债腿）"),
    ("RISK_GATE_MA = 0          # 核心红利腿的趋势闸：跌破 N 日线让给国债。0=不设闸",
     "RISK_GATE_MA = 0          # 核心红利腿的趋势闸：跌破 N 日线让给国债"),
    ("TARGET_VOL = 0.30         # 赚钱档：卫星波动预算放到 30%（实测 0.38 以上不再生效）",
     "TARGET_VOL = 0.28         # 稳健档：波动预算 28%（诚实口径 0.22→0.28 单调改善，卡玛 1.58→1.68）"),
    ('"""核心 30%：红利 18% / 国债 4.5% / 黄金 7.5%，卫星 70% 按 v52 口径配。"""',
     '"""核心 60%：红利 48% / 黄金 12%（黄金带 60 日闸，红利不设闸），卫星 40% 按 v52 口径配。"""'),
]

with open(SRC, encoding='utf-8') as f:
    text = f.read()

for old, new in PAIRS:
    if old not in text:
        raise SystemExit('没找到待替换的原文：' + old[:60])
    text = text.replace(old, new, 1)

with open(DST, 'w', encoding='utf-8') as f:
    f.write(text)

py_compile.compile(DST, doraise=True)
for key in ('ACCOUNT_ID', 'TAG', 'STATE_PATH', 'CORE_W', 'CORE_PARTS',
            'RISK_GATE_MA', 'TARGET_VOL', 'ENTRY_UP'):
    m = re.search(r'^{} = .*$'.format(key), text, flags=re.M)
    print(m.group(0))
print('行数', len(text.splitlines()))

