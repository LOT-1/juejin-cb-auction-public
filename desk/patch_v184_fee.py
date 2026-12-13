# -*- coding: utf-8 -*-
"""v18.4：做市门槛按市场各自的真实费率算，不再用统一的 1bp 假设。

起因：用户给的那张公示表，单位是 ‰ 不是 %。
  沪市可转债 0.2‰（万2/边，最低 1 元）
  深市可转债 1‰（万10/边，无最低）—— 默认档，未单独申请就是这一档
深市是沪市的 5 倍，也是股票费率的 10 倍。

做市一轮要付两边佣金，所以：
  沪市 门槛 = 两腿逆向选择 4.0bp + 2×2bp = 8bp   → 和原来一致
  深市 门槛 = 4.0bp + 2×10bp = 24bp             → 实测只有 3.6% 的券合格，等于关掉
这不是把深市判死，是把"未确认的费率"当成"最贵的费率"来处理。
用户在券商把深市谈到万0.5 之后，把 SZ 从 10.0 改成 0.5 即可自动放开。

反向也留了口子：费率为 0 的平台（部分仿真柜台不收费）也不用这段逻辑限制，
因为 MM_FEE_BP 是显式配置，不是从成交反推。
"""
import ast
import io
import os
import shutil

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
s = io.open(P, encoding='utf-8').read()
bak = P + '.bak_20261211_v184fee'
if not os.path.exists(bak):
    shutil.copy2(P, bak)
    print('备份 ->', bak)

# ---- 常量 ----
old = "MM_BOOK = os.path.join(LOG_DIR, 'mm_rounds.jsonl')   # 每轮明细，判定做市去留的唯一依据"
new = """MM_BOOK = os.path.join(LOG_DIR, 'mm_rounds.jsonl')   # 每轮明细，判定做市去留的唯一依据
# 每边佣金（bp）。沪 0.2‰=2bp 有 1 元最低；深 1‰=10bp 是默认档，谈到万0.5 就改成 0.5。
MM_FEE_BP = {'SH': 2.0, 'SZ': 10.0}
MM_ADVERSE_BP = 4.0         # 两腿逆向选择实测（买 -1.75~-1.95，卖 -2.38）"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 门槛按市场算 ----
old = """    picks = []
    for sym in cands:
        bid, ask = _book(q.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        # 分母用买一价：做市赚的是"买进来再卖出去"的收益率，成本基数就是买入价。
        # 用中价当分母会把 8.00bp 算成 7.997bp，刚好把边界漏掉。
        sp = (ask - bid) / bid
        if sp >= MM_MIN_SPREAD - 1e-9:      # 100.08-100.00 浮点算出来是 0.000799999999999983
            picks.append((sym, bid, sp))
    if not picks:
        return"""
new = """    picks = []
    skipped_fee = 0
    for sym in cands:
        bid, ask = _book(q.get(sym) or {})
        bid, ask = _quote_num(bid), _quote_num(ask)
        if bid <= 0 or ask <= bid:
            continue
        # 分母用买一价：做市赚的是"买进来再卖出去"的收益率，成本基数就是买入价。
        # 用中价当分母会把 8.00bp 算成 7.997bp，刚好把边界漏掉。
        sp = (ask - bid) / bid
        # 这一只所在市场的真实成本门槛。深市按公示默认 1‰ 算就是 24bp，
        # 达不到就不挂——挂着也只是替券商赚佣金。
        fee_bp = MM_FEE_BP.get('SZ' if 'SZSE' in sym else 'SH', 10.0)
        need_bp = max(MM_MIN_SPREAD * 1e4, MM_ADVERSE_BP + 2.0 * fee_bp)
        if sp * 1e4 >= need_bp - 1e-6:
            picks.append((sym, bid, sp, need_bp))
        else:
            skipped_fee += 1
    if skipped_fee and not picks:
        _log('v18.4 做市：{} 只价差够但不够覆盖本市场费率，本轮不挂'.format(skipped_fee))
    if not picks:
        return"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 排序与下单解包 ----
old = """    picks.sort(key=lambda x: -x[2])
    nav = _nav()
    for sym, bid, sp in picks[:slots]:"""
new = """    picks.sort(key=lambda x: -x[2])
    nav = _nav()
    for sym, bid, sp, need_bp in picks[:slots]:"""
assert s.count(old) == 1
s = s.replace(old, new)

old = """            _log('v18.4 做市挂买 {} {}张 @{:.3f} 价差{:.1f}bp'.format(sym, vol, bid, sp * 1e4))"""
new = """            _log('v18.4 做市挂买 {} {}张 @{:.3f} 价差{:.1f}bp 门槛{:.1f}bp'.format(
                sym, vol, bid, sp * 1e4, need_bp))"""
assert s.count(old) == 1
s = s.replace(old, new)

# ---- 校准升档时门槛也要跟着费率抬，不能把 MM_MIN_SPREAD 当成绝对门槛 ----
old = """    _log('v18.4 做市校准：实测中位 {:+.2f}bp/{}轮 → 单只{:.1f}%、{}只、门槛{:.0f}bp'
         .format(med, len(rows), MM_W * 100, MM_MAX, MM_MIN_SPREAD * 1e4))"""
new = """    _log('v18.4 做市校准：实测中位 {:+.2f}bp/{}轮 → 单只{:.1f}%、{}只、基准门槛{:.0f}bp'
         '（实际门槛 = max(基准, 4.0 + 2×本市场佣金)，深市按 {:.1f}bp 计）'
         .format(med, len(rows), MM_W * 100, MM_MAX, MM_MIN_SPREAD * 1e4,
                 MM_FEE_BP['SZ']))"""
assert s.count(old) == 1
s = s.replace(old, new)

ast.parse(s)
io.open(P, 'w', encoding='utf-8', newline='\n').write(s)
print('写入 %d 字符' % len(s))
for k in ('MM_FEE_BP', 'MM_ADVERSE_BP', 'skipped_fee', 'need_bp'):
    print('  %-16s %s' % (k, '✓' if k in s else '✗'))
