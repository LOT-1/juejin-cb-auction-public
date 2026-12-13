# -*- coding: utf-8 -*-
"""v19.0：按真实成交口径重定 A 段出场时点与集中度。

证据（1,399,847 条五档快照 + 7,284,074 根分钟 bar，107 个交易日、316 只）：
  1. 09:30 限价买 现价x1.005：A 段口径成交率 100%，成交价=卖一，溢价中位 11.6bp。
  2. 出场侧价差 11:24 只有 5.1bp，往返真实成本 17.7bp（不是旧口径的 11bp）。
  3. 出场时间曲线是平台而非尖峰：09:45~10:30 全在 +29~38bp、t 2.15~2.69，
     10:45 起掉到 +25bp 以下。原来 11:24 出场只有 +16.9bp、t=1.24、前半段为负。
  4. 集中度单调：10 只 +44.7bp(t=2.87)、15 只 +34.6bp、30 只 +30.5bp。
  5. 成本敏感性：往返放宽到 27bp 仍 t=2.27。
"""
import ast
import io
import shutil

P = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
BAK = P + ".bak_20261212_v189pre_v190"

src = io.open(P, encoding="utf-8").read()
orig = src
shutil.copy2(P, BAK)
print("已备份 ->", BAK)


def rep(old, new, tag):
    global src
    n = src.count(old)
    assert n == 1, "[%s] 命中 %d 次，应为 1" % (tag, n)
    src = src.replace(old, new, 1)
    print("  改好", tag)


rep("TAG = '***ST-v18.9'", "TAG = '***ST-v19.0'", "TAG")

rep(
    "GAP_HI = -0.006            # v18.2：上沿 -0.8%→-0.6%。费率降万0.5后，笔数从 4.6 升到 13.7。",
    "GAP_HI = -0.004            # v19.0：上沿 -0.6%→-0.4%。含浅跳空后日均笔数多一档，"
    "扣真实价差仍 t=2.87。",
    "GAP_HI",
)

rep(
    "ORDERS = 30                  # v18.2 单层 30 只（万0.5 后频率几乎免费）",
    "ORDERS = 10                  # v19.0：30→10。集中度单调，10 只 +44.7bp(t=2.87) "
    "优于 30 只 +30.5bp；单票约 9%，仍受 MAX_W_SINGLE 0.35 约束。",
    "ORDERS",
)

rep(
    "EXIT_HM = 11 * 60 + 24    # v18.3：09:31 → 11:24。反转在上午走完，午后还钱。",
    "EXIT_HM = 10 * 60 + 30    # v19.0：11:24 → 10:30。出场曲线 09:45~10:30 是平台，"
    "10:45 后断崖；扣真实价差后 10:30 出 +38.5bp、t=2.35，11:24 只有 +23.9bp、t=1.58。",
    "EXIT_HM",
)

rep(
    "SR_ON = True                # 观察模式：只记录信号，不下单（SR_LIVE 才发单）",
    "SR_ON = False               # v19.0 关停：SR 原为 11:20 前卖高、30 分钟后买回，"
    "与 10:30 清仓冲突；且 SR_LIVE 一直是 False，观察账本从未产生正期望。",
    "SR_ON",
)

ast.parse(src)
io.open(P, "w", encoding="utf-8", newline="\n").write(src)
print("\nAST 通过，长度 %d -> %d" % (len(orig), len(src)))
