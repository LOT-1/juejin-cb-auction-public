# -*- coding: utf-8 -*-
"""让 v180/v191 两个旧口径测试按 AUC_MODE 分支，旧路径保留给回滚验证。"""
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
    b = p + ".bak_20261213_v192b"
    if not os.path.exists(b):
        shutil.copy2(p, b)


def sub(s, pattern, build, tag):
    m = re.search(pattern, s, re.M)
    if not m:
        raise RuntimeError("未命中: " + tag)
    return s[:m.start()] + build(m.group(1)) + s[m.end():]


p = os.path.join(BASE, "test_v180_sizing.py")
s = load(p)

s = sub(s, r"^(\s*)check\('-0\.39% 被挡（浅于上沿）'.*$",
        lambda i: (
            "{i}if getattr(mod, 'AUC_MODE', False):\n"
            "{i}    # v19.2 竞价口径：-0.2% 以深都进候选，真正挡它的是限价（昨收x0.996=99.6 < 99.61）\n"
            "{i}    _lim = dict((q[0], q[1]) for q in plan)\n"
            "{i}    check('-0.39% 进候选但被限价挡住',\n"
            "{i}          'SHSE.110003' in picked and abs(_lim['SHSE.110003'] - 99.6) < 0.002, _lim)\n"
            "{i}else:\n"
            "{i}    check('-0.39% 被挡（浅于上沿）', 'SHSE.110003' not in picked, picked)"
        ).format(i=i), "v180 -0.39")

s = sub(s, r"^(\s*)check\('恰好 4 只'.*$",
        lambda i: (
            "{i}if getattr(mod, 'AUC_MODE', False):\n"
            "{i}    check('恰好 5 只（软闸门放宽到 -0.2%）', len(picked) == 5, picked)\n"
            "{i}else:\n"
            "{i}    check('恰好 4 只', len(picked) == 4, picked)"
        ).format(i=i), "v180 count")

s = sub(s, r"^(\s*)check\('限价 = 现价×1\.005 取整'.*$",
        lambda i: (
            "{i}if getattr(mod, 'AUC_MODE', False):\n"
            "{i}    _ok2 = all(abs(p[1] - 99.6) < 0.002 for p in plan)\n"
            "{i}    check('限价 = 昨收×0.996（竞价单一价撮合）', _ok2, [(x[0], x[1]) for x in plan])\n"
            "{i}else:\n"
            "{i}    check('限价 = 现价×1.005 取整', ok_px)"
        ).format(i=i), "v180 limit")

s = sub(s, r"^(\s*)check\('10:30 开始卖'.*$",
        lambda i: (
            "{i}if getattr(mod, 'AUC_MODE', False):\n"
            "{i}    check('09:31 开始卖', mod.EXIT_HM == 9 * 60 + 31, mod.EXIT_HM)\n"
            "{i}else:\n"
            "{i}    check('10:30 开始卖', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)"
        ).format(i=i), "v180 exit")

bak(p)
save(p, s)
print("1 test_v180_sizing 已分支")

# v191：竞价口径下限价锚已由单一价撮合取代，整份测试跳过（等价逻辑见 test_v192_auction.py）
p = os.path.join(BASE, "test_v191_opencap.py")
s = load(p)
anchor = "def main():\n    mod = load()\n"
if anchor in s and "AUC_MODE，限价双锚" not in s:
    s = s.replace(anchor,
                  "def main():\n    mod = load()\n"
                  "    if getattr(mod, 'AUC_MODE', False):\n"
                  "        print('AUC_MODE=True，限价双锚（09:30:05 口径）已被竞价单一价撮合取代，跳过本份')\n"
                  "        print('对应逻辑见 test_v192_auction.py')\n"
                  "        return\n")
    bak(p)
    save(p, s)
    print("2 test_v191_opencap 竞价口径下跳过")
else:
    print("2 test_v191_opencap 无需改动")
