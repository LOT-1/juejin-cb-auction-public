# -*- coding: utf-8 -*-
"""v19.2 配套：把版本闸、体检数值闸、测试期望值同步到竞价口径。"""
import ast
import glob
import io
import os
import re
import shutil

BASE = r"C:\Users\user\掘金"
PY = r"C:\Users\user\AppData\Local\Programs\Python\Python39\python.exe"


def load(p):
    return io.open(p, encoding="utf-8").read()


def save(p, s, must_ast=False):
    if must_ast:
        ast.parse(s)
    io.open(p, "w", encoding="utf-8", newline="\n").write(s)


def bak(p):
    b = p + ".bak_20261213_v192"
    if not os.path.exists(b):
        shutil.copy2(p, b)


# ---------- 1. preflight 数值闸 ----------
p = os.path.join(BASE, "preflight.py")
s = load(p)
old = '''        _bad = []
        if "SEND_AT" not in _c2:
            _bad.append("SEND_AT 未找到")
        elif _c2["SEND_AT"] < 9 * 3600 + 30 * 60:
            _bad.append("SEND_AT=%d 落在集合竞价内，会被柜台撤单" % _c2["SEND_AT"])
        if _c2.get("EXIT_HM") != 630:
            _bad.append("EXIT_HM 不是 10:30")
        if _c2.get("ORDERS") != 10:
            _bad.append("ORDERS 不是 10")
        if abs(float(_c2.get("OPEN_CAP", -1)) - 0.003) > 1e-9:
            _bad.append("OPEN_CAP 不是 0.003（限价失去开盘锚）")
        if _bad:
            say("WARN", "v19.1 数值闸", "；".join(_bad))
        else:
            say("OK", "v19.1 数值闸", "发送 09:30:05 / 出场 10:30 / 10 只 / 开盘锚 0.3% 全部在位")'''
new = '''        _bad = []
        if "SEND_AT" not in _c2:
            _bad.append("SEND_AT 未找到")
        # v19.2：两种进场口径都合法，按 SEND_AT 判断当前是哪一种。
        # 竞价口径下「SEND_AT 落在竞价内」不再是错误，而是设计要求。
        _auc = _c2.get("SEND_AT") == 9 * 3600 + 24 * 60 + 52
        if _auc:
            if _c2.get("EXIT_HM") != 9 * 60 + 31:
                _bad.append("EXIT_HM 不是 09:31")
            if abs(float(_c2.get("AUC_SOFT", 0)) + 0.002) > 1e-9:
                _bad.append("AUC_SOFT 不是 -0.002")
        else:
            if _c2["SEND_AT"] < 9 * 3600 + 30 * 60:
                _bad.append("SEND_AT=%d 落在集合竞价内，会被柜台撤单" % _c2["SEND_AT"])
            if _c2.get("EXIT_HM") != 630:
                _bad.append("EXIT_HM 不是 10:30")
        if _c2.get("ORDERS") != 10:
            _bad.append("ORDERS 不是 10")
        if not _auc and abs(float(_c2.get("OPEN_CAP", -1)) - 0.003) > 1e-9:
            _bad.append("OPEN_CAP 不是 0.003（限价失去开盘锚）")
        if _bad:
            say("WARN", "v19.2 数值闸", "；".join(_bad))
        else:
            say("OK", "v19.2 数值闸",
                "竞价进场 09:24:52 / 限价昨收x0.996 / 撤单 09:29:55 / 出场 09:31 / 10 只 全部在位"
                if _auc else
                "发送 09:30:05 / 出场 10:30 / 10 只 / 开盘锚 0.3% 全部在位")'''
assert old in s, "preflight 锚点未命中"
bak(p)
s = s.replace(old, new).replace('"v19.1 数值闸", "读不到', '"v19.2 数值闸", "读不到')
save(p, s, must_ast=True)
print("1 preflight 数值闸 -> v19.2")

# ---------- 2. live_accounts 版本闸 ----------
p = os.path.join(BASE, "live_accounts.py")
s = load(p)
assert "tag='***ST-v19.1'" in s
bak(p)
s = s.replace("tag='***ST-v19.1'", "tag='***ST-v19.2'")
save(p, s, must_ast=True)
print("2 live_accounts -> ***ST-v19.2")

# ---------- 3. 全部测试里的 TAG ----------
n = 0
for p in glob.glob(os.path.join(BASE, "desk", "test_*.py")):
    s = load(p)
    if "***ST-v19.1" in s or "v19.1'" in s:
        s2 = s.replace("***ST-v19.1", "***ST-v19.2").replace("版本号 v19.1", "版本号 v19.2")
        if s2 != s:
            save(p, s2)
            n += 1
print("3 测试 TAG 更新 {} 个文件".format(n))

# ---------- 4. test_v190_exit 的常量闸 ----------
p = os.path.join(BASE, "desk", "test_v190_exit.py")
s = load(p)
s = s.replace("check('EXIT_HM = 10:30', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)",
              "check('EXIT_HM = 09:31', mod.EXIT_HM == 9 * 60 + 31, mod.EXIT_HM)")
s = s.replace("check('SEND_AT = 09:30:05', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)",
              "check('SEND_AT = 09:24:52', mod.SEND_AT == 9 * 3600 + 24 * 60 + 52, mod.SEND_AT)")
save(p, s, must_ast=True)
print("4 test_v190_exit 常量闸已改")

# ---------- 5. audit_all 版本 ----------
p = os.path.join(BASE, "desk", "audit_all.py")
s = load(p)
bak(p)
s = s.replace('"***ST-v19.1"', '"***ST-v19.2"')
save(p, s, must_ast=True)
print("5 audit_all -> v19.2")
