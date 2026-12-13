# coding=utf-8
"""15:25 收盘后重建 02 转债日线缓存。

v13.1 的缓存函数是 `_daily_cache()`，不再提供旧的
`_build_daily_cache(force=True)`；这里按当前接口重建，并在任何异常时
强制返回非 0，runner 才能如实记“生成失败”，而不是“生成完成”。
"""
import importlib.util
import os
import sys
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECT = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001"
sys.path.insert(0, BASE)
sys.path.insert(0, PROJECT)

# 策略里的 BASE 指向迁移前的旧工作区（仅用于 sys.path），LOG_DIR 默认会落到
# 那里。手动跑本任务时必须显式指定生产日志目录，否则缓存写错地方，
# 生产缓存永远停在 T-1，次日 09:22 还要重建。
os.environ.setdefault("CB2_LOG_DIR", r"C:\Users\user\掘金\logs")

from gm.api import set_token

import reset_capital as rc

set_token(rc.TOKEN)

try:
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
except Exception:
    traceback.print_exc()
    os._exit(1)
