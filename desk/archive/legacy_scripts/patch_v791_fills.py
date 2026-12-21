# -*- coding: utf-8 -*-
"""v79.1：把成交回报的“整户读空”守卫改为“逐标的确认”。

根因：_poll_fills 用 _POS_EMPTY['n']（整个账户连续空读次数）当放行条件。
账户里只要还有别的票，计数永远是 0，任何一笔卖出成交都记不上账。
12-11 SZSE.002339 卖 19200 股 @6.62 已 Filled（柜台 09:41:30 回报），
日志里却有 4 条"不记交易"，持仓至今留在状态文件里。
"""
import ast
import io
import shutil

P = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"
BAK = P + ".bak_20261212_v79pre_v791"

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


# 1) 逐标的确认计数器
rep(
    "_POS_EMPTY = {'n': 0, 'since': 0.0, 'last_ok': 0.0}",
    "_POS_EMPTY = {'n': 0, 'since': 0.0, 'last_ok': 0.0}\n"
    "_MISS = {}   # v79.1：逐标的清仓确认计数（替代'整户读空'守卫）",
    "新增 _MISS",
)

# 2) 去掉整户守卫，改成逐标的累加
rep(
    """    pos = _positions()
    if _API_POS_FAIL:
        return
    if _POS_EMPTY['n'] < 2:
        # 单次空读不作数：回报在、持仓却"读没了"，多半是接口抖。
        # 等下一轮再确认，避免把还在的仓记成已卖。
        return""",
    """    pos = _positions()
    if _API_POS_FAIL:
        return
    # v79.1：原守卫是"整个账户连续两次读空"，等于账户里只要还有别的票，
    # 任何一笔卖出成交都永远记不上账（12-11 SZSE.002339 就是这么丢的）。
    # 改成逐标的确认：同一标的连续两次读不到，才认为它真的清仓了。
    for _s in agg:
        if _s in pos:
            _MISS[_s] = 0
        else:
            _MISS[_s] = _MISS.get(_s, 0) + 1""",
    "逐标的确认",
)

# 3) 单标的连续两次读不到才落账
rep(
    """    for sym, a in agg.items():
        if sym in pos:
            continue          # 还没卖完，等下一轮把剩余成交并进来""",
    """    for sym, a in agg.items():
        if sym in pos:
            continue          # 还没卖完，等下一轮把剩余成交并进来
        if _MISS.get(sym, 0) < 2:
            continue          # 单次空读不作数，同一标的要连续两次读不到""",
    "逐标的二次确认",
)

# 4) 落账后清掉计数
rep(
    """        _record_trade(state, sym, entry, px, reason)
        entries.pop(sym, None)
        state.setdefault('pending_sell', {}).pop(sym, None)""",
    """        _record_trade(state, sym, entry, px, reason)
        entries.pop(sym, None)
        state.setdefault('pending_sell', {}).pop(sym, None)
        _MISS.pop(sym, None)""",
    "清计数",
)

# 5) 版本号
rep("TAG = '**ST-v79'", "TAG = '**ST-v79.1'", "TAG v79.1")

ast.parse(src)
io.open(P, "w", encoding="utf-8", newline="\n").write(src)
print("\nAST 通过，长度 %d -> %d" % (len(orig), len(src)))
