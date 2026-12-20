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
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
PYW = r'C:\Users\user\AppData\Local\Programs\Python\Python39\pythonw.exe'
RUNNER = os.path.join(BASE, 'runner.py')
PID_FILE = os.path.join(BASE, 'logs', 'runner.pid')
BEAT_FILE = os.path.join(BASE, 'logs', 'runner_beat.txt')
LOG = os.path.join(BASE, 'logs', 'runner_guard.log')
MAX_BEAT_AGE = 180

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


def read_pid():
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as handle:
            pid = int((handle.read() or '').strip())
        return pid if pid > 0 else 0
    except Exception:
        return 0


def runner_beat_age():
    """主循环心跳文件多久没更新；文件缺失按“严重超时”处理。"""
    try:
        return time.time() - os.path.getmtime(BEAT_FILE)
    except Exception:
        return 999999


def kill_pid(pid):
    """只杀 runner.pid 指向的这个进程，不用 taskkill，避免黑框。"""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = kernel32.OpenProcess(0x0001, False, int(pid))  # PROCESS_TERMINATE
        if not handle:
            return False
        try:
            return bool(kernel32.TerminateProcess(handle, 1))
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def runner_alive():
    try:
        pid = read_pid()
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


def check_auction():
    """09:30 后跑一次各 cb2 账户的竞价自检，把"今天到底发没发出去"写进日志。

    竞价挂单是唯一没法本地验证的一步，柜台拒单时策略只在日志里留一行 ERR。
    这里每天按账户落一行状态，失败记 WARN，收盘看日志就能追上。
    v21.6：不再写死 02，按 live_accounts 里 engine='cb2' 的账户逐个检查（含 01 克隆机）。
    """
    now = datetime.now()
    if not ((9, 30) <= (now.hour, now.minute) <= (9, 59)):
        return
    try:
        import auction_check
        for acct in auction_check.accounts():
            key = acct.get('key') or acct.get('name') or 'cb2'
            if not auction_check.once_per_day(key=key):
                continue
            name = acct.get('name') or key
            result = auction_check.check(
                acct.get('state') or auction_check.STATE,
                acct.get('audit') or auction_check.AUDIT,
                account=name)
            result['account_key'] = key
            auction_check.record(result)
            if not result.get('ok'):
                log('{} 竞价自检 {}：{}'.format(
                    name, result.get('status'), result.get('note')))
    except Exception as exc:
        log('竞价自检失败：{}'.format(exc))


def main():
    now = datetime.now()
    if not is_trading_day(now):
        return
    if not ((9, 25) <= (now.hour, now.minute) <= (15, 20)):
        return
    check_auction()
    pid = read_pid()
    if runner_alive():
        age = runner_beat_age()
        if age <= MAX_BEAT_AGE:
            return
        log('runner pid={} 主循环心跳 {:.0f} 秒未更新，判定卡死，强制重启'.format(
            pid, age))
        if not kill_pid(pid):
            log('强制结束 pid={} 失败，下一轮再试'.format(pid))
            return
        time.sleep(2)
    log('runner 不在，拉起')
    try:
        subprocess.Popen([PYW, RUNNER], cwd=BASE,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception as exc:
        log('拉起失败：{}'.format(exc))


if __name__ == '__main__':
    main()
