# -*- coding: utf-8 -*-
"""在终端二进制/JS 里找 AccountFom 的定义上下文，推断建号表单字段名。"""
import os
import re

ROOTS = [r'C:\eastmoney\dfcf_high\EastMoneyGoldminer\goldminer3\resources\app\gmterm-serv.exe',
         r'C:\eastmoney\dfcf_high\EastMoneyGoldminer\goldminer3\resources\app\out']

TOK = b'AccountFom'


def scan_file(path, max_hits=6, span=600):
    hits = 0
    try:
        data = open(path, 'rb').read()
    except Exception:
        return
    for m in re.finditer(TOK, data):
        s = data[max(0, m.start() - span): m.start() + span]
        txt = ''.join(chr(b) if 32 <= b < 127 else '.' for b in s)
        print('== %s @%d' % (os.path.basename(path), m.start()))
        print(txt)
        hits += 1
        if hits >= max_hits:
            return


scan_file(ROOTS[0], 3)
for dirpath, _, files in os.walk(ROOTS[1]):
    for f in files:
        if f.endswith('.js') and 'standalone' not in f:
            scan_file(os.path.join(dirpath, f), 2)
