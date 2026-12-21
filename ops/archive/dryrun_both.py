# coding=utf-8
"""离线试算两个账户的目标权重（只读行情，不下单）"""
import importlib.util
import sys

import gm.api as gm

gm.set_token('REDACTED_EMGM_TOKEN')

for tag, path in [
    ('**ST', r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py'),
    ('***ST', r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py'),
]:
    spec = importlib.util.spec_from_file_location('mod_' + tag.replace('*', 's'), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class Ctx(object):
        hold_num = mod.HOLD_NUM

    print('=' * 20, tag, '=' * 20)
    targets, off = mod._targets(Ctx())
    print('停手:', off, ' 目标:', [(s, round(w, 3)) for s, w in targets])
