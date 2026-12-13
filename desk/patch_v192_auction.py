# -*- coding: utf-8 -*-
"""把 02 转债盘改成 v19.2：集合竞价进场。

四处改动，全部按行前缀定位，改完 AST 校验再落盘。
"""
import ast
import io
import os
import shutil

P = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
BAK = P + ".bak_20261213_v191pre_v192"

if not os.path.exists(BAK):
    shutil.copy2(P, BAK)
    print("已备份 ->", os.path.basename(BAK))

src = io.open(P, encoding="utf-8").read()
lines = src.split("\n")
orig = list(lines)


def find(prefix, start=0):
    for i in range(start, len(lines)):
        if lines[i].startswith(prefix):
            return i
    raise RuntimeError("找不到: " + prefix)


# ---- 1. 常量 ----
i = find("SEND_AT = ")
lines[i:i + 3] = [
    "AUC_MODE = True                      # v19.2：回到集合竞价进场。09:30:05 那条路结构性买不到"
    "跳空券（限价=竞价价+30bp，卖一在+48bp）",
    "AUC_AT = 9 * 3600 + 24 * 60 + 52     # 09:24:52 报单。盘口中价对最终竞价价的相关性："
    "09:23:30 0.526 / 09:24:30 0.766 / 09:24:50 0.851",
    "AUC_SOFT = -0.002                    # 预测跳空低于 -0.2% 才进候选；真正的 -0.4% 闸门由限价完成",
    "SEND_AT = AUC_AT if AUC_MODE else (9 * 3600 + 30 * 60 + 5)",
    "SEND_LAST = 9 * 3600 + 31 * 60 + 30   # 发单截止 09:31:30",
    "CANCEL_AT = (9 * 3600 + 29 * 60 + 55) if AUC_MODE else (9 * 3600 + 33 * 60)",
]
print("1 常量已替换")

# ---- 2. 跳过「等开盘价落地」 ----
i = find("        ready = 0")
j = find("        while _sec() < SEND_LAST - 15:", i)
lines[j:j + 1] = [
    "        if AUC_MODE:",
    "            # v19.2：竞价模式不等开盘价——09:25 才有的东西，等它就赶不上 09:25 的撮合。",
    "            # 盘口中价在 09:24:50 已能解释最终跳空的 85%（corr 0.851）。",
    "            ready = 1",
    "        while (not AUC_MODE) and _sec() < SEND_LAST - 15:",
]
print("2 开盘价等待已跳过")

# ---- 3. _plan 用盘口中价 ----
i = find("            ind[sym] = px / pc - 1.0")
lines[i:i + 2] = [
    "            _b, _a = _book(q)",
    "            _mid = (_b + _a) / 2.0 if (_b > 0 and _a > 0) else 0.0",
    "            _ref = _mid if (AUC_MODE and _mid > 0) else px",
    "            ind[sym] = _ref / pc - 1.0",
    "            pxs[sym] = _ref",
]
print("3 跳空改用盘口中价")

# ---- 4. 选券门槛与限价 ----
i = find("    rows = [(sym, g) for sym, g in ind.items()")
lines[i:i + 3] = [
    "    _hi = AUC_SOFT if AUC_MODE else GAP_HI",
    "    rows = [(sym, g) for sym, g in ind.items()",
    "            if GAP_LO - 1e-9 <= g <= _hi + 1e-9",
    "            and float((uni.get(sym) or {}).get('ret1') or 0.0) >= RET1_FLOOR - 1e-9]",
]
i = find("        lim = pxs[sym] * (1.0 + BUY_BUFFER)")
lines[i:i + 5] = [
    "        if AUC_MODE:",
    "            # 限价 = 昨收 x (1+GAP_HI) = 昨收 x 0.996。",
    "            # 竞价按单一价撮合：只要出清价 <= 我们的限价就成交，且成交价就是出清价。",
    "            # 所以这条限价同时完成了「只买跳空券」的筛选，不需要预测准每一只。",
    "            lim = float((uni.get(sym) or {}).get('pre_close') or 0.0) * (1.0 + GAP_HI)",
    "        else:",
    "            lim = pxs[sym] * (1.0 + BUY_BUFFER)",
    "            _o = opens.get(sym, 0.0)",
    "            if _o > 0:",
    "                lim = min(lim, _o * (1.0 + OPEN_CAP))",
]
print("4 限价改成昨收锚")

# ---- 5. 出场 09:31 ----
i = find("EXIT_HM = ")
lines[i] = ("EXIT_HM = 9 * 60 + 31          # v19.2：10:30 -> 09:31。同一批券 09:31 出场 +34.4bp(t=7.77)、"
            "回撤 -1.4%；10:30 出场 +36.4bp(t=2.90)、回撤 -5.2%。收益在首分钟已兑现，之后是在还钱。")
print("5 出场改 09:31")

# ---- 6. TAG ----
i = find("TAG = ")
old_tag = lines[i]
lines[i] = "TAG = '***ST-v19.2'"
print("6 TAG:", old_tag.strip(), "->", lines[i])

new = "\n".join(lines)
try:
    ast.parse(new)
except SyntaxError as e:
    raise SystemExit("AST 校验失败，未写入: {}".format(e))

io.open(P, "w", encoding="utf-8", newline="\n").write(new)
print("已写入，行数 {} -> {}".format(len(orig), len(lines)))
