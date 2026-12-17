# coding=utf-8
"""15:25 收盘后重建 02 转债日线缓存。

v13.1 的缓存函数是 `_daily_cache()`，不再提供旧的
`_build_daily_cache(force=True)`；这里按当前接口重建，并在任何异常时
强制返回非 0，runner 才能如实记“生成失败”，而不是“生成完成”。

2026-12-16：15:25 那次连续 3 次失败（日志只有"v14 日线指标为空"）的根因是
掘金终端 15:10 已经退出，history_n 全部抛 GmError(1000 错误或无效的token)，
被 `_daily_cache` 的 except 静默吞掉。这里补齐两件事：
  ① 重建前先确认 emgm3.exe 在跑，不在就用 runner 同款无窗口方式拉起并等它就绪；
  ② 重建后校验 data_date 必须是今天（收盘后），不是就把原因打出来、返回非 0。
"""
import importlib.util
import os
import subprocess
import sys
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECT = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001"
TERMINAL = r"C:\eastmoney\dfcf_high\EastMoneyGoldminer\goldminer3\emgm3.exe"
sys.path.insert(0, BASE)
sys.path.insert(0, PROJECT)


def _terminal_running():
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            encoding="gbk", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "emgm3.exe" in out
    except Exception:
        return True


def _ensure_terminal():
    """收盘任务不依赖守护进程的 ensure_terminal（那条只在交易时段拉起）。"""
    if _terminal_running():
        return True
    if not os.path.exists(TERMINAL):
        print("cb cache: 终端程序不存在 {}".format(TERMINAL))
        return False
    print("cb cache: 掘金终端未运行，自动拉起")
    try:
        subprocess.Popen(
            [TERMINAL], close_fds=True,
            creationflags=(getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                           | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)),
        )
    except Exception as exc:
        print("cb cache: 拉起终端失败 {}".format(exc))
        return False
    for _ in range(18):
        time.sleep(5)
        if _terminal_running():
            time.sleep(20)   # gmserv 初始化
            print("cb cache: 终端已就绪")
            return True
    print("cb cache: 终端拉起超时")
    return False


# 策略里的 BASE 指向迁移前的旧工作区（仅用于 sys.path），LOG_DIR 默认会落到
# 那里。手动跑本任务时必须显式指定生产日志目录，否则缓存写错地方，
# 生产缓存永远停在 T-1，次日 09:22 还要重建。
os.environ.setdefault("CB2_LOG_DIR", r"C:\Users\user\掘金\logs")

from gm.api import set_token

import reset_capital as rc

set_token(rc.TOKEN)

try:
    _ensure_terminal()
    spec = importlib.util.spec_from_file_location(
        "cb_main_cache", os.path.join(PROJECT, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = mod._daily_cache(force=True) or {}
    if not rows:
        print("cb cache FAILED: empty rows")
        os._exit(2)
    cache = mod._load(mod.CACHE_PATH)
    print("cb cache {} rows={} data_date={} after_close={}".format(
        cache.get("date"), len(rows), cache.get("data_date"), cache.get("after_close")))
    today = time.strftime("%Y-%m-%d")
    if str(cache.get("data_date") or "") != today:
        # 收盘后重建拿到的最后一根 K 线必须是今天；不是说明数据源还没更新/拉错了
        print("cb cache WARN: data_date {} != today {}".format(
            cache.get("data_date"), today))
        os._exit(3)
except SystemExit:
    raise
except Exception:
    traceback.print_exc()
    os._exit(1)
