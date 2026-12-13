# -*- coding: utf-8 -*-
"""v18.2 补丁：费率降到万0.5后，把频率提上去。

改动（main.py）：
  1. TAG v18.1 → v18.2
  2. GAP_HI -0.008 → -0.006（门槛放宽 2bp，日笔数 4.6→13.7）
  3. ORDERS 6 → 30，ORDER_W 0.15 → 0.03（单笔名义 5.8 万，佣金 2.9 元，远高于 1 元最低）
  4. _sizing 改成按"单笔能不能过 2 万"动态定只数，不再是"1 万以下直接砍到 3 只"
  5. 网格去掉沪市限制——万0.5 下深市触价段也正期望（+26.4bp/笔，年化 +29.7%）
"""
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'

src = io.open(P, encoding='utf-8').read()
orig = src
bak = P + '.bak_20261211_v182pre'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

reps = []

# 1 TAG
reps.append(("TAG = '***ST-v18.1'", "TAG = '***ST-v18.2'"))

# 2 GAP_HI
reps.append((
    "GAP_HI = -0.008            # v17.0：上沿 -0.3%→-0.8%。这是本轮最重要的参数修正。",
    "GAP_HI = -0.006            # v18.2：上沿 -0.8%→-0.6%。费率降万0.5后，笔数从 4.6 升到 13.7。"))

# 3 只数与权重
reps.append((
    "MAX_EXPOSURE = 0.90        # 总敞口硬上限（6 只×15%，v15.0：0.60→0.90）",
    "MAX_EXPOSURE = 0.90        # 总敞口硬上限（v18.2：30 只×3%）"))
reps.append(("ORDERS = 6                   # v18.0 单层 6 只",
             "ORDERS = 30                  # v18.2 单层 30 只（万0.5 后频率几乎免费）"))
reps.append(("ORDER_W = 0.15               # 每只 15%，合计 90%",
             "ORDER_W = 0.03               # 每只 3%，合计 90%"))

# 4 _sizing 全文替换
old_sizing = '''def _sizing(nav):
    """v18.0：单层 6 只、等权 15%、总敞口 90%。

    依据（109 日、317 只、09:30 开盘价买入、09:31 卖出、真实费率、滑点 10bp/笔）：
      N=6  日均 +0.2775%、年化 +96.6%、t=4.65、回撤 -2.32%、日均 4.6 笔
      N=8  年化 +86.3%    N=14 年化 +69.6%
    只做沪市对照：N=4 +86.2%、N=6 +76.3%（深市在 1‰ 费率下拖后腿，谈成万0.5 后
    沪深 N=6 可到 +160.6%/t=6.57，届时无需改代码，费率降了自然享受）。

    为什么不再是核心+卫星：v18.0 的入选条件（当日低开 ≤-0.8%）本身就是强筛选，
    命中数日均只有 5~6 只，没有"第 5 名之后"的稀释问题，分成两层反而摊薄。
    """
    if nav <= 0:
        return ORDERS, ORDER_W, MAX_EXPOSURE
    if nav * ORDER_W >= SMALL_ORDER:
        return ORDERS, ORDER_W, MAX_EXPOSURE
    return 3, 0.20, 0.60'''

new_sizing = '''def _sizing(nav):
    """v18.2：单层 30 只、等权 3%、总敞口 90%。

    费率从"沪 2bp / 深 10bp"谈到万0.5（往返 1bp）后重算，109 日、317 只、
    09:30 开盘价买入、09:31 卖出、滑点 10bp/笔：

      门槛 -0.8% / 封顶 30   10.6 笔/日  年化 +111.7%  t=5.34  回撤 -2.22%
      门槛 -0.6% / 封顶 30   13.7 笔/日  年化 +104.1%  t=5.52  回撤 -1.91%  ← 采用
      门槛 -0.5% / 封顶 30   15.4 笔/日  年化  +93.5%  t=5.60  回撤 -1.95%
      门槛 -0.4% / 封顶 50   22.2 笔/日  年化  +79.5%  t=5.31  回撤 -1.78%
      门槛 -0.2% / 封顶 50   32.8 笔/日  年化  +40.9%  t=3.61  回撤 -2.14%

    旧费率（往返 6~11bp）下同一信号只有 4.6 笔/日、年化 152%（v18.1 的 6 只）。
    费率一降，只数加到 30 而年化不降反升：A+B 合计 5.2 笔/152.7% → 15.7 笔/164.6%。
    这笔账的分母是佣金：单笔 5.8 万 × 万0.5 = 2.9 元，最低收费 1 元不再是约束。

    单笔低于 2 万时 5 元最低佣金会把实际费率推到万2.5 以上，所以小资金自动降只数。
    """
    if nav <= 0:
        return ORDERS, ORDER_W, MAX_EXPOSURE
    n = int(nav * MAX_EXPOSURE // SMALL_ORDER)
    if n < 3:
        return 3, 0.20, 0.60          # 太小：3 只、20%、总敞口 60%
    n = min(n, ORDERS)
    return n, MAX_EXPOSURE / n, MAX_EXPOSURE'''

reps.append((old_sizing, new_sizing))

# 5 网格去掉沪市限制
reps.append((
    """    # --- 入场：只扫沪市，跌破阈值就挂限价买 ---
    cands = []
    for sym, info in uni.items():
        if not sym.startswith(('SHSE.110', 'SHSE.111', 'SHSE.113')):
            continue""",
    """    # --- 入场：沪深全扫，跌破阈值就挂限价买 ---
    # v18.2：v18.1 只做沪市是因为深市 1‰ 费率吃光利润（每笔只剩 +1.06bp）。
    # 万0.5 后深市每笔 +26.4bp、贡献年化 +29.7%，与沪市同一量级，没有理由排除。
    cands = []
    for sym, info in uni.items():
        if not str(sym).startswith(('SHSE.110', 'SHSE.111', 'SHSE.113',
                                    'SZSE.123', 'SZSE.127', 'SZSE.128')):
            continue"""))

for a, b in reps:
    if src.count(a) != 1:
        raise SystemExit('匹配失败(%d 次): %s' % (src.count(a), a[:60]))
    src = src.replace(a, b)

io.open(P, 'w', encoding='utf-8', newline='\n').write(src)
print('写入 %d 字符（原 %d）' % (len(src), len(orig)))

import ast
ast.parse(src)
print('AST 通过')
for k in ('***ST-v18.2', 'GAP_HI = -0.006', 'ORDERS = 30', 'ORDER_W = 0.03',
          "SZSE.123"):
    print('  %-18s %s' % (k, '✓' if k in src else '✗'))
