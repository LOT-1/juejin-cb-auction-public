# coding=utf-8
"""由 **ST 的策略文件派生出 ***ST 的版本（三标的、20% 波动预算），保证两份逻辑完全一致。"""
import io
import os

SRC = r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py'
DST = r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py'

with io.open(SRC, 'r', encoding='utf-8') as f:
    text = f.read()

pairs = [
    ("ACCOUNT_ID = '00000006-0000-4000-8000-000000000006'",
     "ACCOUNT_ID = '00000007-0000-4000-8000-000000000007'"),
    ("TAG = '**ST'", "TAG = '***ST'"),
    ("HOLD_NUM = 2", "HOLD_NUM = 3"),
    ("TARGET_VOL = 0.22", "TARGET_VOL = 0.20"),
    ("取前 2 名", "取前 3 名"),
    ("组合年化波动超 22%", "组合年化波动超 20%"),
    ("年化 14.0%，最大回撤 -19.4%", "年化 11.6%，最大回撤 -17.9%"),
    ("2024 年后样本外年化 10.7%、回撤 -16.6%", "2024 年后样本外年化 6.6%、回撤 -17.9%"),
]

for a, b in pairs:
    if a not in text:
        print('MISS:', a)
    text = text.replace(a, b)

with io.open(DST, 'w', encoding='utf-8') as f:
    f.write(text)
print('WROTE', DST, len(text))
