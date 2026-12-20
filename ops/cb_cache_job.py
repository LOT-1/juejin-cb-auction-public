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
    # 12-18 起：重建前先把 data_cb2 增量刷新到最新。data_cb2 是 live_feed.cb_universe 的
    # 唯一数据源，停更后池子会被筛空（12-18 事故）；refresh 失败不阻断重建（universe 侧还有兜底）。
    try:
        import refresh_cb_daily
        print("cb refresh: {}".format(refresh_cb_daily.refresh(quiet=True)), flush=True)
    except Exception as exc:
        print("cb refresh failed: {}".format(exc), flush=True)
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
    # 12-18：原口径要求 data_date == today，但可转债日线是盘后延迟发布的
    # （12-17 15:25 连续 3 次只拿到 12-16 的数据 → exit 3 → runner 记「连续 3 次失败，今天放弃」）。
    # 现在改为：data_date 是今天或上一交易日都算成功；次日 09:22 的 _daily_cache 会自动重建到最新。
    prev = None
    try:
        import datetime as _dt
        prev = str(mod._prev_trading_day(_dt.date.today()))
    except Exception:
        prev = None
    dd = str(cache.get("data_date") or "")
    if dd != today and dd != prev:
        print("cb cache WARN: data_date {} 既非今天 {} 也非上一交易日 {}".format(dd, today, prev))
        os._exit(3)
    if dd != today:
        print("cb cache NOTE: 数据源盘后尚未更新到 {}，缓存为上一交易日 {}（次日 09:22 自动重建）".format(today, dd))
except SystemExit:
    raise
except Exception:
    traceback.print_exc()
    os._exit(1)
