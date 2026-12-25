# -*- coding: utf-8 -*-
"""验证"过热兑现"这段真能触发、真会下单调仓。

做法：把阈值临时压到 -50%（任何持仓都算过热），并伪造一个卫星持仓，
走一遍 14:45 巡检，看它是否打印、是否调用 _place。
"""
from env_paths import GM_HOME, EMGM3_HOME
import importlib.util
import os
from datetime import datetime

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

PATH = EMGM3_HOME + r'\projects\00000024-0000-4000-8000-000000000024\main.py'
spec = importlib.util.spec_from_file_location('th', PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

m.STATE_PATH = os.path.join(GM_HOME + r'\logs',
                            '_test_heat.json')
if os.path.exists(m.STATE_PATH):
    os.remove(m.STATE_PATH)

m.HEAT_THR = -0.50          # 任何持仓都算过热
m._is_trading_day = lambda dt: True
m._in_session = lambda dt: True
FAKE = {'SHSE.515030': 0.24, 'SHSE.511260': 0.36}
m._current_weights = lambda: (dict(FAKE), 1.0)
# 不破线、风控也没归零：确保只有"过热兑现"这一段会动
m._trend_broken = lambda s, ma_len=None: (False, 1.0, 1.0)
m._risk_state = lambda: (1.0, 4.08, 4.60, False)


class Ctx(object):
    def __init__(self, now):
        self.now = now


ctx = Ctx(datetime(2026, 12, 7, 14, 45))
print('--- 触发前（伪造持仓 515030 24%）---')
m.risk_check(ctx)
print('\n--- 结果 ---')
import json
try:
    with open(m.STATE_PATH, encoding='utf-8') as f:
        print(json.load(f))
except Exception as e:
    print('无状态文件: %s' % e)
