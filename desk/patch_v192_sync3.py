# -*- coding: utf-8 -*-
"""v2：用正则保留原缩进，再改时刻断言。"""
import ast
import io
import os
import re
import shutil

BASE = r"C:\Users\user\掘金\desk"


def load(p):
    return io.open(p, encoding="utf-8").read()


def save(p, s):
    ast.parse(s)
    io.open(p, "w", encoding="utf-8", newline="\n").write(s)


def bak(p):
    b = p + ".bak_20261213_v192"
    if not os.path.exists(b):
        shutil.copy2(p, b)


def sub_one_line(s, pattern, build, tag):
    m = re.search(pattern, s, re.M)
    if not m:
        raise RuntimeError("未命中: " + tag)
    ind = m.group(1)
    block = build(ind)
    return s[:m.start()] + block + s[m.end():]


# 1) test_v180_sizing
p = os.path.join(BASE, "test_v180_sizing.py")
s = load(p)
s = sub_one_line(
    s, r"^(\s*)check\('09:30:05 连续竞价进场'.*$",
    lambda i: (
        "{i}if getattr(mod, 'AUC_MODE', False):\n"
        "{i}    check('09:24:52 集合竞价进场', mod.SEND_AT == 9 * 3600 + 24 * 60 + 52, mod.SEND_AT)\n"
        "{i}else:\n"
        "{i}    check('09:30:05 连续竞价进场', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)"
    ).format(i=i), "v180 SEND_AT")
s = sub_one_line(
    s, r"^(\s*)check\('09:33:00 撤残余'.*$",
    lambda i: (
        "{i}if getattr(mod, 'AUC_MODE', False):\n"
        "{i}    check('09:29:55 撤未成交', mod.CANCEL_AT == 9 * 3600 + 29 * 60 + 55, mod.CANCEL_AT)\n"
        "{i}else:\n"
        "{i}    check('09:33:00 撤残余', mod.CANCEL_AT == 9 * 3600 + 33 * 60, mod.CANCEL_AT)"
    ).format(i=i), "v180 CANCEL_AT")
bak(p)
save(p, s)
print("1 test_v180_sizing ok")

# 2) test_v190_exit
p = os.path.join(BASE, "test_v190_exit.py")
s = load(p)
s = sub_one_line(
    s, r"^(\s*)check\('CANCEL_AT 晚于 SEND_LAST'.*$",
    lambda i: (
        "{i}if getattr(mod, 'AUC_MODE', False):\n"
        "{i}    check('CANCEL_AT 在 09:30 之前', mod.CANCEL_AT < 9 * 3600 + 30 * 60, mod.CANCEL_AT)\n"
        "{i}    check('CANCEL_AT 晚于 SEND_AT', mod.CANCEL_AT > mod.SEND_AT, mod.CANCEL_AT)\n"
        "{i}else:\n"
        "{i}    check('CANCEL_AT 晚于 SEND_LAST', mod.CANCEL_AT > mod.SEND_LAST)"
    ).format(i=i), "v190 CANCEL")
bak(p)
save(p, s)
print("2 test_v190_exit ok")

# 3) audit_all
p = os.path.join(BASE, "audit_all.py")
s = load(p)
s = s.replace('"SEND_AT": 9 * 3600 + 30 * 60 + 5,', '"SEND_AT": 9 * 3600 + 24 * 60 + 52,')
s = s.replace('"CANCEL_AT": 9 * 3600 + 33 * 60,', '"CANCEL_AT": 9 * 3600 + 29 * 60 + 55,')
s = s.replace('"EXIT_HM": 10 * 60 + 30,', '"EXIT_HM": 9 * 60 + 31,')
bak(p)
save(p, s)
print("3 audit_all ok")
