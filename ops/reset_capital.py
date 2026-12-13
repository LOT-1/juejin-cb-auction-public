# -*- coding: utf-8 -*-
"""09:30 一次性重置：把 01/02 清仓并出金到各 100 万。

由 Windows 计划任务在 2026-12-09 09:30 拉起一次。必须在 09:35 策略启动前完成；
每账户最多 6 轮、每轮 18 秒；卖出价改用买一价，避免 0.90 倍跌破跌停被废单。
"""
import json
import os
import subprocess
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
PY = r'C:\Users\user\AppData\Local\Programs\Python\Python39\python.exe'
TOKEN = 'REDACTED_EMGM_TOKEN'
RESET_PROJECT = r'C:\Users\user\.emgm3\projects\reset_tmp'
LOG = os.path.join(BASE, 'logs', 'reset_capital_launcher.log')

ACCOUNTS = [
    ('01进攻-ST', '00000008-0000-4000-8000-000000000008',
     '00000002-0000-4000-8000-000000000002'),
    ('02稳健-ST', '00000005-0000-4000-8000-000000000005',
     '00000001-0000-4000-8000-000000000001'),
]


def log(msg):
    line = '{} {}'.format(datetime.now().strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    try:
        with open(LOG, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass


def run_one(name, account, sid):
    code = (
        "import os,sys\n"
        "sys.path.insert(0,r'{project}')\n"
        "os.chdir(r'{project}')\n"
        "from gm.api import run, MODE_LIVE\n"
        "run(strategy_id='{sid}', filename='main.py', mode=MODE_LIVE, token='{token}')\n"
    ).format(project=RESET_PROJECT, sid=sid, token=TOKEN)
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1',
               LIQ_ACCOUNT=account, LIQ_TARGET='1000000')
    log('重置 {} 开始'.format(name))
    try:
        p = subprocess.run([PY, '-c', code], env=env, cwd=RESET_PROJECT,
                           capture_output=True, text=True, timeout=240,
                           encoding='utf-8', errors='replace')
        tail = (p.stdout or '')[-3000:]
        log('重置 {} 结束 code={}\n{}'.format(name, p.returncode, tail))
        return p.returncode == 0
    except Exception as exc:
        log('重置 {} 异常 {}'.format(name, exc))
        return False


def update_live_accounts_init():
    """重置成功后，把报表口径里的本金从 150 万改回 100 万。"""
    path = os.path.join(BASE, 'live_accounts.py')
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            text = fh.read()
        if 'init=1500000.0' in text:
            text = text.replace('init=1500000.0', 'init=1000000.0')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(text)
            log('live_accounts.py 本金口径已改为 100 万')
    except Exception as exc:
        log('更新 live_accounts.py 失败: {}'.format(exc))


def main():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    log('重置本金启动')
    ok_all = True
    for name, account, sid in ACCOUNTS:
        if not run_one(name, account, sid):
            ok_all = False
    if ok_all:
        update_live_accounts_init()
    log('重置本金结束 ok={}'.format(ok_all))


if __name__ == '__main__':
    main()
