# -*- coding: utf-8 -*-
"""把三处时刻断言改成按 AUC_MODE 分支，而不是写死 09:30:05。"""
import ast
import io
import os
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


# 1) test_v180_sizing
p = os.path.join(BASE, "test_v180_sizing.py")
s = load(p)
s = s.replace(
    "check('09:30:05 连续竞价进场', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)",
    "if getattr(mod, 'AUC_MODE', False):\n"
    "    check('09:24:52 集合竞价进场', mod.SEND_AT == 9 * 3600 + 24 * 60 + 52, mod.SEND_AT)\n"
    "else:\n"
    "    check('09:30:05 连续竞价进场', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)")
s = s.replace(
    "check('09:33:00 撤残余', mod.CANCEL_AT == 9 * 3600 + 33 * 60, mod.CANCEL_AT)",
    "if getattr(mod, 'AUC_MODE', False):\n"
    "    check('09:29:55 撤未成交', mod.CANCEL_AT == 9 * 3600 + 29 * 60 + 55, mod.CANCEL_AT)\n"
    "else:\n"
    "    check('09:33:00 撤残余', mod.CANCEL_AT == 9 * 3600 + 33 * 60, mod.CANCEL_AT)")
bak(p)
save(p, s)
print("1 test_v180_sizing 已分支")

# 2) test_v190_exit：竞价口径下撤单必须在开市之前，不在发单截止之后
p = os.path.join(BASE, "test_v190_exit.py")
s = load(p)
s = s.replace(
    "check('CANCEL_AT 晚于 SEND_LAST', mod.CANCEL_AT > mod.SEND_LAST)",
    "if getattr(mod, 'AUC_MODE', False):\n"
    "    # 竞价口径：撤单要赶在 09:30 连续竞价之前，否则未成交的单会以市价成交\n"
    "    check('CANCEL_AT 在 09:30 之前', mod.CANCEL_AT < 9 * 3600 + 30 * 60, mod.CANCEL_AT)\n"
    "    check('CANCEL_AT 晚于 SEND_AT', mod.CANCEL_AT > mod.SEND_AT, mod.CANCEL_AT)\n"
    "else:\n"
    "    check('CANCEL_AT 晚于 SEND_LAST', mod.CANCEL_AT > mod.SEND_LAST)")
bak(p)
save(p, s)
print("2 test_v190_exit 已分支")

# 3) audit_all
p = os.path.join(BASE, "audit_all.py")
s = load(p)
s = s.replace('    "SEND_AT": 9 * 3600 + 30 * 60 + 5,',
              '    "SEND_AT": 9 * 3600 + 24 * 60 + 52,')
s = s.replace('    "CANCEL_AT": 9 * 3600 + 33 * 60,',
              '    "CANCEL_AT": 9 * 3600 + 29 * 60 + 55,')
s = s.replace('    "EXIT_HM": 10 * 60 + 30,',
              '    "EXIT_HM": 9 * 60 + 31,')
bak(p)
save(p, s)
print("3 audit_all 时刻常量已改")
