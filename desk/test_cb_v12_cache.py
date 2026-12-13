# coding=utf-8
"""已废弃的 v12 缓存测试 —— 现在只是转发器。

背景（2026-12-10 事故）：本文件原先把 main.py 加载为 cb_main_v12，
用 mod._save 打桩以为拦住了落盘；但 v14 的缓存实际走 _write_json，
打桩失效，合成夹具（SHSE.110000、pre_close 101.5）被写进了生产缓存
logs/cb2_daily_v9.json，缓存里只剩这一只虚构标的。

现在它不再触碰任何文件，只转发到 test_cb_v13_cache.py（该文件把
CACHE_PATH 指向临时目录）。保留文件名是为了不破坏既有调用习惯。
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
runpy.run_path(os.path.join(HERE, 'test_cb_v13_cache.py'), run_name='__main__')
