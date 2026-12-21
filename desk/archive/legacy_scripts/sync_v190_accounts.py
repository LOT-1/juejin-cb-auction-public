# -*- coding: utf-8 -*-
"""live_accounts.py 升到 ***ST-v19.0，并把 02 的说明改到与代码一致。"""
import ast
import io
import shutil

P = r"C:\Users\user\掘金\live_accounts.py"
shutil.copy2(P, P + ".bak_20261212_v190")
s = io.open(P, encoding="utf-8").read()
orig = len(s)

assert s.count("tag='***ST-v18.9'") == 1, "02 tag 命中异常"
s = s.replace("tag='***ST-v18.9'", "tag='***ST-v19.0'", 1)

old_a = "A 段：09:25 读竞价开盘价 → 09:30 买入 → 11:24-11:29 卖出。"
new_a = ("A 段：09:30:05 连续竞价读实时价 → 按现价x1.005 报单 → 10:30 卖出清仓"
         "（卖出截止 11:29）。")
assert s.count(old_a) == 1, "A段描述命中异常"
s = s.replace(old_a, new_a, 1)

i0 = s.index("        cycle='09:22 起进程待命")
i1 = s.index("',\n", i0) + 3
new_cycle = ("        cycle='09:22 起进程待命 → 09:30:05 连续竞价按现价x1.005 报单（最多 10 单）"
             "→ 成交后持有 → 10:30 全部卖出清仓（截止 11:29）→ 11:30-13:00 空转 "
             "→ 13:05 起触价网，每 15 秒扫一遍沪深转债，跌破昨收 -5.5% 即挂单，持 10 分钟 "
             "→ 14:40 强平收网 → 14:55 退出',\n")
s = s[:i0] + new_cycle + s[i1:]

anchor = "不再在 14:52 提前砍掉跑到 14:55 的进程。"
assert s.count(anchor) == 1, "策略文本锚点异常"
note = (
    "【v19.0 出场提前到 10:30】按真实成交口径复核（1,399,847 条五档快照 + 728 万根分钟 bar，"
    "107 个交易日、316 只）：09:30 限价买 现价x1.005 在 A 段口径成交率 100%，成交价就是卖一，"
    "溢价中位 11.6bp；出场侧 11:24 价差 5.1bp，往返真实成本 17.7bp。出场时间曲线是平台不是尖峰——"
    "09:45 至 10:30 全在 +29 至 38bp、t 2.15 至 2.69，10:45 起断崖到 +25bp 以下；原来的 11:24 只有 "
    "+16.9bp、t=1.24、前半段还是负的。同时把选券上沿从 -0.6% 放宽到 -0.4%、只数 30 降到 10"
    "（集中度单调：10 只 +44.7bp t=2.87，15 只 +34.6bp，30 只 +30.5bp），扣真实价差后年化约 +188%、"
    "回撤 -7.0%、前后半段均为正、正收益 4/6 个月。成本放宽到往返 27bp 仍 t=2.27。"
    "SR_ON 随之关闭：原设计是 11:20 前卖高、30 分钟后买回，与 10:30 清仓直接冲突，"
    "且 SR_LIVE 一直为 False、观察账本从未攒出正期望。"
)
s = s.replace(anchor, anchor + note, 1)

ast.parse(s)
io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("live_accounts 已升到 v19.0，AST 通过：%d -> %d" % (orig, len(s)))
