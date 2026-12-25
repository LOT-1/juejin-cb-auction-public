# -*- coding: utf-8 -*-
"""验证两道安全闸：能正确放行、也能正确拦截。"""
from env_paths import GM_HOME, EMGM3_HOME
import importlib.util
import os

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

PATH = EMGM3_HOME + r'\projects\00000024-0000-4000-8000-000000000024\main.py'
spec = importlib.util.spec_from_file_location('m4', PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def main():
    print('== 行情新鲜度 ==')
    ok, why = m._data_fresh()
    print('  实际结果: %s  %s' % ('通过' if ok else '拦截', why))

    print('\n== 账户熔断 ==')
    real_load = m._load_state
    real_nav = m._nav
    nav = real_nav()
    print('  当前净值 %.2f' % nav)

    m._load_state = lambda: {}
    print('  无历史记录: %s' % ('放行' if m._nav_guard()[0] else '拦截'))

    m._load_state = lambda: {'nav_ref': nav * 1.01}
    print('  较上次涨 1%%: %s' % ('放行' if m._nav_guard()[0] else '拦截'))

    m._load_state = lambda: {'nav_ref': nav * 1.03}
    print('  较上次跌 3%%: %s' % ('放行' if m._nav_guard()[0] else '拦截'))

    m._load_state = lambda: {'nav_ref': nav * 1.08}
    ok, why = m._nav_guard()
    print('  较上次跌 7%%: %s  %s' % ('放行' if ok else '拦截', why))

    m._load_state = real_load
    print('\n== 状态里是否已记录 nav_ref ==')
    st = real_load()
    print('  %s' % ('nav_ref=%s' % st.get('nav_ref') if st.get('nav_ref') else '未记录（首次运行会写入）'))


if __name__ == '__main__':
    main()
