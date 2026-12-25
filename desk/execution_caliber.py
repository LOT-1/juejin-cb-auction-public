# coding=utf-8
"""三套执行口径对照的共享模块（把 29 号报告的结论固化为可调用入口）。

来源：docs/29回测证据报告与执行时点审计_20261224.md
下面是该报告记录的快照值，不是本模块重新计算的结果；若策略参数或数据更新，
必须重新回测并替换这组常数，不得直接沿用。

口径定义：
  close_next  : t 日收盘可见信号，t+1 收盘成交，t+2 收盘估值（理论上限）
  next_open   : t+1 开盘限价成交，t+1 收盘估值
  next_close  : t+1 收盘成交，t+2 收盘估值（最保守）
"""
from __future__ import print_function

import json

REFERENCE_ANNUAL_PCT = {
    'full': {'close_next': 25.34, 'next_open': 23.41, 'next_close': 21.72},
    'since_2023': {'close_next': 18.78, 'next_open': 15.97, 'next_close': 13.18},
}


def wedge_report(values=None):
    """返回三套口径两两之间的年化百分点楔子。values 形如 {'close_next': ..., ...}。"""
    out = {}
    for period, src in (values or REFERENCE_ANNUAL_PCT).items():
        cn = float(src['close_next'])
        op = float(src['next_open'])
        cc = float(src['next_close'])
        out[period] = {
            'annual_pct': {'close_next': cn, 'next_open': op, 'next_close': cc},
            'open_wedge_pp': round(cn - op, 4),
            'close_wedge_pp': round(op - cc, 4),
            'total_execution_wedge_pp': round(cn - cc, 4),
        }
    return out


def check_ordering(values=None):
    """校验三套口径单调递减；若不然说明执行假设写反或数据口径变了。"""
    for period, w in wedge_report(values).items():
        a = w['annual_pct']
        if not (a['close_next'] >= a['next_open'] >= a['next_close']):
            raise ValueError('执行口径单调性被破坏: ' + period)
    return True


if __name__ == '__main__':
    check_ordering()
    print(json.dumps(wedge_report(), ensure_ascii=False, indent=2))
