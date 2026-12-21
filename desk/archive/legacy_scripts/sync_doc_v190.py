# -*- coding: utf-8 -*-
"""收尾：DONE_HM 注释对齐 v19.0；说明文档同步。"""
import ast
import io

M = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
s = io.open(M, encoding="utf-8").read()
old = "DONE_HM = 11 * 60 + 29       # v18.3：11:29 平完仓，下午交给触价网"
new = ("DONE_HM = 11 * 60 + 29       # v19.0：卖出强制截止线，也是当日完成判定线"
       "（出场时点已提前到 10:30）")
assert s.count(old) == 1
s = s.replace(old, new, 1)
ast.parse(s)
io.open(M, "w", encoding="utf-8", newline="\n").write(s)
print("main.py 注释已对齐")

D = r"C:\Users\user\掘金\说明.md"
d = io.open(D, encoding="utf-8").read()
old2 = "| \\*\\*\\*ST（高频转债） | 02 | 100 万 | \\*\\*\\*ST-v18.9 |"
new2 = "| \\*\\*\\*ST（高频转债） | 02 | 100 万 | \\*\\*\\*ST-v19.0 |"
assert d.count(old2) == 1, "账户表命中异常"
d = d.replace(old2, new2, 1)

anchor = "| 01 成交回报 |"
i = d.index(anchor)
row = ("| 02 出场时点 | **v19.0**：11:24 → **10:30**。真实价差复核（140 万条五档快照）："
       "进场 09:30 溢价 11.6bp、出场 11:24 价差 5.1bp，往返 17.7bp。出场曲线是平台"
       "（09:45~10:30 全在 +29~38bp、t 2.15~2.69，10:45 起断崖到 +25bp 以下），"
       "原 11:24 只有 +16.9bp、t=1.24、前半段为负 |\n"
       "| 02 选券口径 | **v19.0**：上沿 -0.6% → **-0.4%**、只数 30 → **10**（每只 9%）。"
       "集中度单调：10 只 +44.7bp(t=2.87) > 15 只 +34.6bp > 30 只 +30.5bp；"
       "扣真实价差后年化约 +188%、回撤 -7.0%、前后半段均为正 |\n"
       "| 02 SR 模块 | **v19.0 关停**：原设计 11:20 前卖高、30 分钟后买回，与 10:30 清仓冲突；"
       "SR_LIVE 从未打开、观察账本无正期望 |\n")
d = d[:i] + row + d[i:]
io.open(D, "w", encoding="utf-8", newline="\n").write(d)
print("说明.md 已同步 v19.0")
