# -*- coding: utf-8 -*-
"""全链路演练（临时状态文件，不污染真实状态）：把交易日强制为真，
走一遍 algo → risk_check，确认两道安全闸插进去之后主流程还能跑通。"""
import importlib.util
import os
from datetime import datetime

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

BASE = r'C:\Users\user\掘金\logs'
CASES = [("01进攻-ST", r'C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py'),
         ("02稳健-ST", r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py')]


class Ctx(object):
    def __init__(self, now):
        self.now = now


def run(tag, path):
    tmp_state = os.path.join(BASE, '_test_%s.json' % tag)
    for f in (tmp_state,):
        if os.path.exists(f):
            os.remove(f)
    spec = importlib.util.spec_from_file_location('t_' + tag, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.STATE_PATH = tmp_state
    m.FILL_PATH = os.path.join(BASE, '_test_fills.json')
    m._is_trading_day = lambda dt: True
    m._in_session = lambda dt: True

    print('\n' + '=' * 20 + ' %s ' % tag + '=' * 20)
    ctx = Ctx(datetime(2026, 12, 7, 9, 35))
    m.algo(ctx)
    print('\n--- 14:45 巡检 ---')
    ctx2 = Ctx(datetime(2026, 12, 7, 14, 45))
    m.risk_check(ctx2)
    import json
    with open(tmp_state, encoding='utf-8') as f:
        st = json.load(f)
    print('\n状态: date=%s algo=%s week=%s nav_ref=%s' % (
        st.get('date'), st.get('algo'), st.get('week'), st.get('nav_ref')))


if __name__ == '__main__':
    for tag, path in CASES:
        run(tag, path)
