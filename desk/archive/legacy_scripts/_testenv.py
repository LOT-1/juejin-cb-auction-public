# coding=utf-8
"""测试公共环境：把 02 的日志/状态/审计/缓存统一指向临时目录。

为什么必须在 import main.py 之前做：main.py 的 LOG_DIR / STATE_PATH /
CACHE_PATH / LOG_PATH / AUDIT_PATH 都是模块级常量，import 那一刻就定死了。

事故记录（2026-12-10）：
1. test_cb_v12_cache.py 用 mod._save 打桩，但缓存实际走 _write_json，
   合成夹具被写进生产缓存 logs/cb2_daily_v9.json，缓存只剩一只虚构标的。
2. 竞价相关测试把 SHSE.110001/110002 的假成交写进了生产日志
   cb2_v14.log（60 行脏记录），污染了事后复盘依据。
3. 幸好 cb_auction_audit.jsonl 未被写入，实盘审计链仍然干净。

用法：在 import main.py 之前 `import _testenv`。
"""
import os
import tempfile

_DIR = tempfile.mkdtemp(prefix='cb2_test_')
os.environ.setdefault('CB2_LOG_DIR', _DIR)
os.environ.setdefault('BF01_LOG_DIR', _DIR)
