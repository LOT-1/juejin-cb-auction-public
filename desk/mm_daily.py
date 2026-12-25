# coding=utf-8
r"""收市后读做市账本，按"时段 / 价差 / 出场原因 / 市场"分层，给出次日该动哪里。

用法：python desk\mm_daily.py [日期 2026-12-14]
只看当天（默认全部），输出的是"哪一类轮次在赚钱、哪一类在亏"，不是情绪判断。
"""
from __future__ import print_function

import io
import json
import os
import sys

BOOK = r'C:\Users\user\掘金\logs\mm_rounds.jsonl'


def load(day):
    rows = []
    with io.open(BOOK, encoding='utf-8') as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = json.loads(ln)
            except Exception:
                continue
            if day and r.get('date') != day:
                continue
            rows.append(r)
    return rows


def stat(x, name):
    n = len(x)
    if not n:
        print(u'%-22s 空' % name)
        return
    m = sum(r['bp'] for r in x) / n
    rmb = sum(r['rmb'] for r in x)
    win = sum(1 for r in x if r['rmb'] > 0) * 100.0 / n
    hold = sum(r['min'] for r in x) / n
    print(u'%-22s n=%3d  单轮 %+7.2fbp  合计 %+9.2f元  胜率 %5.1f%%  均持 %4.1f分'
          % (name, n, m, rmb, win, hold))


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else None
    rows = load(day)
    print(u'日期 %s  总轮数 %d  合计 %+.2f 元' % (day or u'全部', len(rows), sum(r['rmb'] for r in rows)))
    print(u'\n【按小时】')
    for h in sorted(set(r['t'][:2] for r in rows)):
        stat([r for r in rows if r['t'].startswith(h)], h + u' 点段')
    print(u'\n【按价差带】')
    for lo, hi in ((0, 8), (8, 10), (10, 12), (12, 15), (15, 18), (18, 40), (40, 999)):
        stat([r for r in rows if lo <= r['sp_bp'] < hi], u'价差 %d-%dbp' % (lo, hi))
    print(u'\n【按出场原因】')
    for k in (u'挂卖成交', u'超时', u'止损', u'收盘'):
        stat([r for r in rows if r['why'] == k], k)
    print(u'\n【按市场】')
    stat([r for r in rows if r['sym'].startswith('SHSE')], u'沪市')
    stat([r for r in rows if r['sym'].startswith('SZSE')], u'深市')
    print(u'\n【按持仓时长】')
    for lo, hi in ((0, 1), (1, 3), (3, 5), (5, 8), (8, 999)):
        stat([r for r in rows if lo <= r['min'] < hi], u'持 %d-%d 分' % (lo, hi))
    print(u'\n判读：正的一侧放大、负的一侧砍掉。价差带为正就放宽上限，为负就收紧；'
          u'"超时"占比高说明卖腿挂太死（缩 SELL_TTL）或券本身没人接（收紧价差上限）。')


if __name__ == '__main__':
    main()
