# -*- coding: utf-8 -*-
"""守护看门狗：交易时段每 10 分钟检查 runner.py，不在就拉起。

只做一件事：读 logs/runner.pid，用 OpenProcess/GetExitCodeProcess 判断
进程是否真的活着；不要用 tasklist 里有没有 pythonw.exe 来判断，系统里
还有别的 pythonw 程序。拉起用 pythonw + CREATE_NO_WINDOW，不弹黑框。
"""
import ctypes
import os
import subprocess
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
PYW = r'C:\Users\user\AppData\Local\Programs\Python\Python39\pythonw.exe'
RUNNER = os.path.join(BASE, 'runner.py')
PID_FILE = os.path.join(BASE, 'logs', 'runner.pid')
LOG = os.path.join(BASE, 'logs', 'runner_guard.log')

try:
    from trading_calendar import is_trading_day
except Exception:
    def is_trading_day(day=None):
        return (day or datetime.now()).weekday() < 5


def log(message):
    line = '{} {}'.format(datetime.now().strftime('%Y-%m-%d %H:%M:%S'), message)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as handle:
            handle.write(line + '\n')
    except Exception:
        pass


def runner_alive():
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as handle:
            pid = int((handle.read() or '').strip())
    except Exception:
        return False
    if pid <= 0:
        return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        if code.value != 259:  # STILL_ACTIVE
            return False
    finally:
        kernel32.CloseHandle(handle)
    # pid 可能被系统复用；再确认命令行里确实是 runner.py。
    try:
        query = ("Get-CimInstance Win32_Process -Filter \"ProcessId={}\" | "
                 "Select-Object -ExpandProperty CommandLine").format(pid)
        out = subprocess.run(
            ['powershell', '-NoProfile', '-Command', query],
            capture_output=True, text=True, timeout=12,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        text = (out.stdout or '').strip()
        if text:
            return 'runner.py' in text
    except Exception:
        pass
    return True


def main():
    now = datetime.now()
    if not is_trading_day(now):
        return
    if not ((9, 25) <= (now.hour, now.minute) <= (15, 20)):
        return
    if runner_alive():
        return
    log('runner 不在，拉起')
    try:
        subprocess.Popen([PYW, RUNNER], cwd=BASE,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception as exc:
        log('拉起失败：{}'.format(exc))


if __name__ == '__main__':
    main()
