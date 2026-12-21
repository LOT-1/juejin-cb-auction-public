# coding=utf-8
"""15:25 收盘后重建 02 转债日线缓存。

盘中构建的缓存会丢掉当天未收盘的日线，不能给下一交易日直接用。
这个任务在收盘后跑，保留当天收盘线，并把 after_close/data_date 写进
cb2_daily.json；次日 09:35 就能直接复用，不用再等 120 只 history_n。
"""
import importlib.util
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECT = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001"
sys.path.insert(0, BASE)
sys.path.insert(0, PROJECT)

from gm.api import set_token

import reset_capital as rc

set_token(rc.TOKEN)

spec = importlib.util.spec_from_file_location(
    "cb_main_cache", os.path.join(PROJECT, "main.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
rows, cache = mod._build_daily_cache(force=True)
print("cb cache {} rows={} data_date={} after_close={}".format(
    cache.get("date"), len(rows), cache.get("data_date"), cache.get("after_close")))
