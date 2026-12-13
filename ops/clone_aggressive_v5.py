# -*- coding: utf-8 -*-
"""把 ***ST 的 v5（三腿核心 + 卫星）移植成 **ST 的版本，只改身份与核心占比。

**ST 的角色是"进攻腿"：核心只留 20%（红利12/国债5/金3），卫星 80%。
"""
import io
import os
import shutil
import sys

SRC = r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py'
DST = r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py'
BAK = r'C:\Users\user\掘金\desk\main_v11_backup.py'

REPL = [
    ("CORE_W = 0.60            # 核心仓位占比\n",
     "CORE_W = 0.20            # 核心仓位占比（进攻盘只留 20% 打底）\n"),
    ("ACCOUNT_ID = '00000007-0000-4000-8000-000000000007'\nTAG = '***ST'\n",
     "ACCOUNT_ID = '00000006-0000-4000-8000-000000000006'\nTAG = '**ST'\n"),
    ("STATE_PATH = r'C:\\Users\\27939\\掘金\\logs\\reb_state_starstarstarST.json'\n",
     "STATE_PATH = r'C:\\Users\\27939\\掘金\\logs\\reb_state_starstarST.json'\n"),
]


def main():
    if not os.path.exists(BAK):
        shutil.copy2(DST, BAK)
        print('已备份 v11 → %s' % BAK)
    with io.open(SRC, encoding='utf-8') as f:
        text = f.read()
    for old, new in REPL:
        if text.count(old) != 1:
            print('片段异常（%d 次），停止：%s' % (text.count(old), old[:80]))
            sys.exit(1)
        text = text.replace(old, new)
    # 顶部说明改成进攻盘口径
    text = text.replace('核心 60% + 卫星 40%', '核心 20% + 卫星 80%')
    with io.open(DST, 'w', encoding='utf-8') as f:
        f.write(text)
    print('已写入 %s（%d 行）' % (DST, text.count('\n')))


if __name__ == '__main__':
    main()
