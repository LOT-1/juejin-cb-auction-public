# coding=utf-8
"""给新开的两个 100 万仿真盘各生成一份策略目录。

源文件取 00000004（带黄金闸、过热兑现、两道安全闸的那一版），
只改五个身份常量：账户、名字、状态文件、核心占比、目标波动。
"""
import os
import re
import shutil
import py_compile

SRC = r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py'
ROOT = r'C:\Users\user\.emgm3\projects'
LOGS = r'C:\Users\user\掘金\logs'

PLAN = [
    dict(sid='00000002-0000-4000-8000-000000000002', tag='**ST',
         acct='00000008-0000-4000-8000-000000000008',
         core=0.20, vol=0.30, state='reb_state_01.json'),
    dict(sid='00000001-0000-4000-8000-000000000001', tag='***ST',
         acct='00000005-0000-4000-8000-000000000005',
         core=0.60, vol=0.22, state='reb_state_02.json'),
]

for p in PLAN:
    dst_dir = os.path.join(ROOT, p['sid'])
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, 'main.py')
    with open(SRC, encoding='utf-8') as f:
        text = f.read()

    text = re.sub(r"^ACCOUNT_ID = '.*'$",
                  lambda m, v=p['acct']: "ACCOUNT_ID = '{}'".format(v), text, flags=re.M)
    text = re.sub(r"^TAG = '.*'$",
                  lambda m: "TAG = '{}'".format(p['tag']), text, flags=re.M)
    text = re.sub(r"^STATE_PATH = r'.*'$",
                  lambda m: "STATE_PATH = r'{}'".format(os.path.join(LOGS, p['state'])),
                  text, flags=re.M)
    text = re.sub(r"^CORE_W = [0-9.]+",
                  "CORE_W = {:.2f}".format(p['core']), text, flags=re.M)
    text = re.sub(r"^TARGET_VOL = [0-9.]+",
                  "TARGET_VOL = {:.2f}".format(p['vol']), text, flags=re.M)

    with open(dst, 'w', encoding='utf-8') as f:
        f.write(text)

    py_compile.compile(dst, doraise=True)
    for key in ('ACCOUNT_ID', 'TAG', 'STATE_PATH', 'CORE_W', 'TARGET_VOL'):
        m = re.search(r'^{} = .*$'.format(key), text, flags=re.M)
        print(p['tag'], m.group(0))
    print('  ->', dst_dir)
