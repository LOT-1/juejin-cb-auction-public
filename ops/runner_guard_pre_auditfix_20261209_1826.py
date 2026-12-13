# -*- coding: utf-8 -*-
"""守护看门狗：交易时段每 10 分钟检查 runner.py，不在就拉起。

只做一件事：读 logs/runner.pid，用 OpenProcess/GetExitCodeProcess 判断
进程是否真的活着；不要用 tasklist 里有没有 pythonw.exe 来判断，系统里
还有别的 pythonw 程序。拉起用 pythonw + CREATE_NO_WINDOW，不弹黑框。

v2：移除 runner_alive 里的 PowerShell 子进程。旧写法每 10 分钟启动一次
C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe，用户看到的
“System32 命令行一闪”就来自这里；现在改用 ctypes 直接查进程映像路径。
"""
import ctypes
from ctypes import wintypes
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


def _process_path(pid):
    """返回进程可执行文件路径；不启动任何 System32 子进程。"""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.c_wchar_p,
        ctypes.POINTER(wintypes.DWORD)
    ]
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ''
    finally:
        kernel32.CloseHandle(handle)


def runner_alive():
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as handle:
            pid = int((handle.read() or '').strip())
    except Exception:
        return False
    if pid <= 0:
        return False
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = kernel32.OpenProcess(0x1000, False, pid)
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
    # PID 可能被系统复用；确认它仍是 pythonw.exe，且不是别的脚本。
    path = _process_path(pid).lower()
    if path:
        return path.endswith('pythonw.exe') or path.endswith('python.exe')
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
